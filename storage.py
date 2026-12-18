"""인재관 9to10 v2 저장소 — Supabase(실서버) / 로컬 SQLite(개발·시험) 같은 인터페이스.

기존 학습NAVI와 같은 패턴이지만 **테이블을 새로 만들고 이름 앞에 `study_`를 붙인다**
(학습NAVI 수파베이스 프로젝트를 그대로 쓰면서 데이터가 섞이지 않게).

테이블
  study_students(id, name, school, grade, class_no, phone4, schedule, active, note, created_at)
  study_week_plans(id, student_id, week_start, plan, updated_at)      -- 시간표·30분 플랜(plan JSON)
  study_bottles(id, student_id, subject, textbook, unit, total, created_at, archived, paused_until,
                completed_at)                                        -- 완독일(잔량 0이 된 날 → 트로피 선반)
  study_bottle_logs(id, student_id, bottle_id, date, amount, memo, created_at)
  study_day_sessions(id, student_id, date, started_at, ... close_pct, close_memo) -- 하루 시작/마감·지각·1줄 메모
  study_settings(student_id, settings, updated_at)                    -- 기준 시작/마감 시각

차감 기록(bottle_logs)은 지우지 않고 쌓는다. 병의 남은 양은 `총량 - 차감 합계`로 계산한다.

명부는 엑셀 일괄 업로드(upsert_students)와 수기 등록(add_student) 두 가지로 들어오고,
학생 한 명은 `delete_student`로 지운다. 지울 때는 **자식 표를 먼저** 지운다(SQLite에는
외래키가 없고, 수파베이스는 on delete cascade가 걸려 있어도 자식부터 지우면 어느 쪽이든
안전하다). 남은 자식 행이 하나도 없는지 마지막에 확인한다.
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any, Iterable, Mapping

import bottles as bt
import calendar_kr
import clock
import plan_service as ps
import planner
import roster_service as rs
import seminar as sm
from phone_utils import normalize_last4, normalize_name, only_last4

PREFIX = "study_"
# 학생을 지울 때 함께 지워야 하는 표 — 자식(기록)부터, 부모(명부)를 마지막에.
STUDENT_CHILD_TABLES = ("bottle_logs", "bottles", "week_plans", "day_sessions",
                        "fixed_schedules", "settings")
STUDENT_TABLE = "students"
RELATED_LABELS = {
    "bottle_logs": "차감 기록", "bottles": "교재 병", "week_plans": "주간 30분 플랜",
    "day_sessions": "시작·마감 기록", "fixed_schedules": "📌 고정 일정", "settings": "기준 시각 설정",
}
# v1에서만 쓰던 표 — 있으면 학생 기록도 같이 지운다(없는 프로젝트도 있어 조용히 넘어간다).
LEGACY_CHILD_TABLES = ("day_logs",)
BOTTLE_FIELDS = ("subject", "textbook", "unit", "total", "paused_until", "archived", "completed_at")
SESSION_FIELDS = ("started_at", "start_deadline", "start_late", "start_late_min",
                  "closed_at", "close_deadline", "close_late", "close_late_min", "close_pct",
                  "close_memo")


def _now() -> str:
    # 만들어진·고친 시각 — 서버(UTC) 시각이 아니라 한국 시각(naive ISO)으로 남긴다.
    return clock.now().isoformat(timespec="seconds")


def _json(value: Any) -> str:
    return json.dumps(value if value is not None else {}, ensure_ascii=False)


def _loads(value: Any, default: Any = None) -> Any:
    if value is None:
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _range_edges(start: Any, end: Any) -> tuple[str, str]:
    """날짜 범위의 양 끝 — 비어 있으면 ""(조건을 걸지 않는다).

    수파베이스 `date` 열에 '0000-00-00'·'9999-99-99' 같은 더미 값을 보내면 PostgreSQL이
    `date/time field value out of range`로 거절한다. 그래서 비어 있는 쪽은 **조건 자체를 걸지 않고**,
    아래 `_filter_range`가 있는 쪽만 gte/lte를 붙인다.
    """
    return ps.date_key(start), ps.date_key(end)


def _filter_range(query, column: str, start_iso: str, end_iso: str):
    """수파베이스 질의에 날짜 범위를 건다(값이 있는 쪽만)."""
    if start_iso:
        query = query.gte(column, start_iso)
    if end_iso:
        query = query.lte(column, end_iso)
    return query


def _sql_range(sql: str, params: list, column: str, start_iso: str, end_iso: str) -> tuple[str, list]:
    """SQLite WHERE 절에 날짜 범위를 덧붙인다(값이 있는 쪽만)."""
    if start_iso:
        sql += f" AND {column}>=?"
        params.append(start_iso)
    if end_iso:
        sql += f" AND {column}<=?"
        params.append(end_iso)
    return sql, params


def _chunks(values: list, size: int) -> Iterable[list]:
    """긴 목록을 size개씩 — `.in_()`·SQL IN 목록이 지나치게 길어지지 않게 나눈다."""
    for start in range(0, len(values), size):
        yield values[start:start + size]


def _by_student(rows: Iterable[Mapping]) -> dict[str, list[dict]]:
    """여러 학생의 행을 student_id별로 나눈다(조회 순서는 그대로 둔다)."""
    out: dict[str, list[dict]] = {}
    for row in rows or []:
        out.setdefault(str(row.get("student_id") or ""), []).append(dict(row))
    return out


def _within(iso: str, start: str, end: str) -> bool:
    """날짜가 범위 안인가 — 비어 있는 쪽은 조건을 걸지 않는다(조회 규칙과 같다)."""
    return (not start or iso >= start) and (not end or iso <= end)


class Store:
    def __init__(self, url: str = "", key: str = "", data_dir: str = "data"):
        self.url = (url or "").strip()
        self.key = (key or "").strip()
        self.root = os.path.abspath(data_dir)
        os.makedirs(self.root, exist_ok=True)
        self.mode = "Supabase" if self.url and self.key else "로컬 SQLite"
        self.last_warning = ""
        if self.mode == "Supabase":
            from supabase import create_client  # 실서버에서만 필요
            self.sb = create_client(self.url, self.key)
            self.db = None
        else:
            self.db = os.path.join(self.root, "injae_study.db")
            self._init()

    # ── SQLite 초기화 ────────────────────────────────────────────────
    def _init(self) -> None:
        with sqlite3.connect(self.db) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS study_students("
                "id TEXT PRIMARY KEY, name TEXT NOT NULL, school TEXT, grade TEXT, class_no TEXT,"
                "phone4 TEXT, schedule TEXT, active INTEGER DEFAULT 1, note TEXT, created_at TEXT)")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS study_week_plans("
                "id TEXT PRIMARY KEY, student_id TEXT, week_start TEXT, plan TEXT, updated_at TEXT,"
                "UNIQUE(student_id, week_start))")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS study_bottles("
                "id TEXT PRIMARY KEY, student_id TEXT, subject TEXT, textbook TEXT, unit TEXT,"
                "total INTEGER, created_at TEXT, archived INTEGER DEFAULT 0, paused_until TEXT,"
                "completed_at TEXT)")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS study_bottle_logs("
                "id TEXT PRIMARY KEY, student_id TEXT, bottle_id TEXT, date TEXT, amount INTEGER,"
                "memo TEXT, created_at TEXT)")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS study_day_sessions("
                "id TEXT PRIMARY KEY, student_id TEXT, date TEXT, started_at TEXT,"
                "start_deadline TEXT, start_late INTEGER DEFAULT 0, start_late_min INTEGER DEFAULT 0,"
                "closed_at TEXT, close_deadline TEXT, close_late INTEGER DEFAULT 0,"
                "close_late_min INTEGER DEFAULT 0, close_pct INTEGER, close_memo TEXT,"
                " UNIQUE(student_id, date))")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS study_settings("
                "student_id TEXT PRIMARY KEY, settings TEXT, updated_at TEXT)")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS study_fixed_schedules("
                "student_id TEXT PRIMARY KEY, fixed TEXT, updated_at TEXT)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_study_bottles_student "
                         "ON study_bottles(student_id, archived)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_study_bottle_logs_student "
                         "ON study_bottle_logs(student_id, date)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_study_sessions_student "
                         "ON study_day_sessions(student_id, date)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_study_plans_student "
                         "ON study_week_plans(student_id, week_start)")
            # 예전 DB에 새 칸(완독일·마감 1줄 메모)이 없으면 그 자리에서 채운다.
            self._ensure_column(conn, "study_bottles", "completed_at", "TEXT")
            self._ensure_column(conn, "study_day_sessions", "close_memo", "TEXT")

    @staticmethod
    def _ensure_column(conn, table: str, column: str, ddl: str) -> None:
        """이미 있는 표에 새 칸을 더한다(SQLite는 ADD COLUMN IF NOT EXISTS가 없다)."""
        columns = {str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})")}
        if column not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")

    # ── 학생 명부 ────────────────────────────────────────────────────
    @staticmethod
    def _student_out(row: Mapping) -> dict:
        out = dict(row)
        out["id"] = str(out.get("id") or "")
        out["name"] = str(out.get("name") or "").strip()
        out["school"] = str(out.get("school") or "").strip()
        out["grade"] = str(out.get("grade") or "").strip()
        out["class_no"] = str(out.get("class_no") or "").strip()
        out["phone4"] = only_last4(out.get("phone4"))
        out["schedule"] = _loads(out.get("schedule"), {})
        out["note"] = str(out.get("note") or "").strip()
        try:
            out["active"] = bool(int(out.get("active", 1)))
        except (TypeError, ValueError):
            out["active"] = bool(out.get("active", True))
        return out

    def list_students(self, active_only: bool = True) -> list[dict]:
        if self.mode == "Supabase":
            query = self.sb.table(PREFIX + "students").select("*")
            if active_only:
                query = query.eq("active", True)
            rows = query.order("grade").order("name").execute().data or []
        else:
            sql = "SELECT * FROM study_students"
            if active_only:
                sql += " WHERE active=1"
            sql += " ORDER BY grade, name"
            with sqlite3.connect(self.db) as conn:
                conn.row_factory = sqlite3.Row
                rows = [dict(r) for r in conn.execute(sql)]
        # 설명회 신청 행(id=seminar_… / class_no=__seminar_202612__, active=False)은 9 to 10 명부가 아니다.
        return sorted((self._student_out(r) for r in rows if not sm.is_seminar_row(r)),
                      key=lambda s: (s["grade"], s["class_no"], s["name"]))

    def get_student(self, student_id: Any) -> dict | None:
        sid = str(student_id or "")
        if not sid or sm.is_seminar_id(sid):
            return None
        if self.mode == "Supabase":
            rows = self.sb.table(PREFIX + "students").select("*").eq("id", sid).limit(1).execute().data
            if not rows or sm.is_seminar_row(rows[0]):
                return None
            return self._student_out(rows[0])
        with sqlite3.connect(self.db) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM study_students WHERE id=?", (sid,)).fetchone()
        if row is None or sm.is_seminar_row(dict(row)):
            return None
        return self._student_out(dict(row))

    def find_student_candidates(self, name: Any, last4: Any) -> list[dict]:
        """이름 + 뒤 4자리로 찾는다. 같은 이름·같은 4자리는 후보가 여럿일 수 있다."""
        target_name = normalize_name(name)
        target_key = normalize_last4(last4)
        if not target_name or len(target_key) != 4:
            return []
        return [s for s in self.list_students(active_only=False)
                if normalize_name(s["name"]) == target_name and s["phone4"] == target_key]

    def find_student(self, name: Any, last4: Any) -> dict | None:
        """유일하게 확인될 때만 학생을 돌려준다(동명이인·4자리 중복이면 None)."""
        found = self.find_student_candidates(name, last4)
        return found[0] if len(found) == 1 else None

    def _save_student(self, data: Mapping, update_existing: bool = True) -> tuple[str, bool]:
        """있으면 갱신, 없으면 추가. (id, 새로 추가였는지)

        update_existing=False면 있는 학생을 덮어쓰지 않고 (기존 id, False)만 돌려준다(수기 등록용).
        """
        row = dict(data)
        existing = self.list_students(active_only=False)
        key = (normalize_name(row.get("name")), str(row.get("school") or "").strip())
        match = None
        for student in existing:
            if (normalize_name(student["name"]), student["school"]) == key:
                match = student
                break
        sid = match["id"] if match else uuid.uuid4().hex
        if match and not update_existing:
            return sid, False
        record = {
            "id": sid,
            "name": str(row.get("name") or "").strip(),
            "school": str(row.get("school") or "").strip(),
            "grade": str(row.get("grade") or "").strip(),
            "class_no": str(row.get("class_no") or "").strip(),
            "phone4": only_last4(row.get("phone4") or row.get("phone")),
            "active": 1 if row.get("active", True) else 0,
            "note": str(row.get("note") or "").strip(),
            "created_at": (match or {}).get("created_at") or _now(),
        }
        schedule = row.get("schedule")
        record["schedule"] = ((match or {}).get("schedule") or {}) if schedule is None else schedule
        if self.mode == "Supabase":
            payload = dict(record)
            payload["active"] = bool(record["active"])
            self.sb.table(PREFIX + "students").upsert(payload).execute()
        else:
            with sqlite3.connect(self.db) as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO study_students"
                    "(id,name,school,grade,class_no,phone4,schedule,active,note,created_at)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (record["id"], record["name"], record["school"], record["grade"],
                     record["class_no"], record["phone4"], _json(record["schedule"]),
                     1 if record["active"] else 0, record["note"], record["created_at"]))
        return sid, match is None

    def upsert_students(self, rows: Iterable[Mapping]) -> dict:
        """엑셀 명부 일괄 저장. 결과 요약(added/updated/skipped/errors)을 돌려준다."""
        added = updated = skipped = 0
        errors: list[str] = []
        seen: set[tuple[str, str]] = set()
        for index, row in enumerate(rows or [], start=1):
            name = str(row.get("name") or "").strip()
            school = str(row.get("school") or "").strip()
            if not name:
                skipped += 1
                errors.append(f"{index}번째 줄: 이름이 비어 있어 건너뛰었습니다.")
                continue
            if not only_last4(row.get("phone4") or row.get("phone")):
                skipped += 1
                errors.append(f"{index}번째 줄({name}): 휴대폰 뒤 4자리가 없어 건너뛰었습니다.")
                continue
            key = (normalize_name(name), school)
            if key in seen:
                skipped += 1
                errors.append(f"{index}번째 줄({name}): 같은 이름·학교가 명부 안에 두 번 있어 뒤엣것을 건너뛰었습니다.")
                continue
            seen.add(key)
            try:
                _, is_new = self._save_student(row)
            except Exception as exc:  # noqa: BLE001 - 한 줄 실패가 전체를 막지 않게
                skipped += 1
                errors.append(f"{index}번째 줄({name}): 저장 실패 - {exc}")
                continue
            added += 1 if is_new else 0
            updated += 0 if is_new else 1
        return {"added": added, "updated": updated, "skipped": skipped, "errors": errors}

    def add_student(self, data: Mapping) -> dict:
        """학생 한 명 수기 등록. 검증·중복이면 ValueError(그대로 보여 줄 안내문)."""
        cleaned = rs.clean_input(data)
        message = rs.duplicate_message(self.list_students(active_only=False), cleaned)
        if message:
            raise ValueError(message)
        sid, is_new = self._save_student(cleaned, update_existing=False)
        saved = self.get_student(sid)
        if not is_new:
            raise ValueError(f"이미 명부에 있는 학생입니다: {cleaned['name']} (같은 이름·학교)")
        if not saved:
            raise RuntimeError("학생을 저장한 뒤 명부에서 다시 읽지 못했습니다. 잠시 뒤 명부를 확인해 주세요.")
        return saved

    def related_counts(self, student_id: Any) -> dict[str, int]:
        """그 학생이 가진 연관 기록의 표별 건수(삭제 전 확인 안내에 쓴다)."""
        sid = str(student_id or "").strip()
        if not sid:
            return {table: 0 for table in STUDENT_CHILD_TABLES}
        if self.mode == "Supabase":
            counts = {}
            for table in STUDENT_CHILD_TABLES:
                rows = (self.sb.table(PREFIX + table).select("student_id")
                        .eq("student_id", sid).execute().data or [])
                counts[table] = len(rows)
            return counts
        with sqlite3.connect(self.db) as conn:
            return {table: _int(conn.execute(
                f"SELECT COUNT(*) FROM study_{table} WHERE student_id=?", (sid,)).fetchone()[0])
                for table in STUDENT_CHILD_TABLES}

    def _delete_legacy_rows(self, student_id: str, conn=None) -> None:
        """v1 표가 남아 있는 프로젝트에서만 지운다(없으면 그냥 넘어간다)."""
        for table in LEGACY_CHILD_TABLES:
            if self.mode == "Supabase":
                try:
                    self.sb.table(PREFIX + table).delete().eq("student_id", student_id).execute()
                except Exception:  # noqa: BLE001 - v1 표가 없는 프로젝트
                    continue
                continue
            if conn is None:
                continue
            exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                                  (PREFIX + table,)).fetchone()
            if exists:
                conn.execute(f"DELETE FROM study_{table} WHERE student_id=?", (student_id,))

    def delete_student(self, student_id: Any) -> dict:
        """학생 한 명과 그 학생의 기록을 함께 지운다(되돌릴 수 없다).

        돌려주는 값: {"student": 학생, "counts": {표: 건수}, "total": 합계}
        """
        sid = str(student_id or "").strip()
        if not sid:
            raise ValueError("지울 학생을 골라 주세요.")
        student = self.get_student(sid)
        if not student:
            raise ValueError("명부에서 그 학생을 찾지 못했습니다(이미 지워졌을 수 있습니다).")
        counts = self.related_counts(sid)

        if self.mode == "Supabase":
            self._delete_legacy_rows(sid)
            for table in STUDENT_CHILD_TABLES:
                self.sb.table(PREFIX + table).delete().eq("student_id", sid).execute()
            self.sb.table(PREFIX + STUDENT_TABLE).delete().eq("id", sid).execute()
            if self.get_student(sid):
                raise RuntimeError("학생 정보가 지워지지 않았습니다. 잠시 뒤 명부를 다시 확인해 주세요.")
        else:
            # 한 트랜잭션: 자식 표를 먼저 지우고 명부 행을 마지막에 지운다(중간에 실패하면 모두 되돌린다).
            with sqlite3.connect(self.db) as conn:
                self._delete_legacy_rows(sid, conn=conn)
                for table in STUDENT_CHILD_TABLES:
                    conn.execute(f"DELETE FROM study_{table} WHERE student_id=?", (sid,))
                conn.execute("DELETE FROM study_students WHERE id=?", (sid,))
                left = conn.execute("SELECT COUNT(*) FROM study_students WHERE id=?",
                                    (sid,)).fetchone()[0]
                if left:
                    raise RuntimeError("학생 정보가 지워지지 않았습니다. 잠시 뒤 명부를 다시 확인해 주세요.")

        return {"student": student, "counts": counts, "total": sum(counts.values())}

    def deactivate_missing(self, keep: Iterable[str]) -> int:
        """이번 명부에 없는 학생을 목록에서 숨긴다(삭제하지 않는다)."""
        keep_ids = {str(x) for x in keep or []}
        hidden = 0
        for student in self.list_students(active_only=False):
            if student["id"] in keep_ids or not student["active"]:
                continue
            self._set_active(student["id"], False)
            hidden += 1
        return hidden

    def _set_active(self, student_id: str, active: bool) -> None:
        if self.mode == "Supabase":
            self.sb.table(PREFIX + "students").update({"active": bool(active)}).eq("id", student_id).execute()
        else:
            with sqlite3.connect(self.db) as conn:
                conn.execute("UPDATE study_students SET active=? WHERE id=?",
                             (1 if active else 0, student_id))

    def save_default_schedule(self, student_id: Any, schedule: Mapping) -> None:
        sid = str(student_id or "")
        student = self.get_student(sid)
        if not student:
            return
        student["schedule"] = dict(schedule or {})
        self._save_student(student)

    # ── 주간 계획(plan JSON) ─────────────────────────────────────────
    def get_plan(self, student_id: Any, week: Any) -> dict | None:
        sid, ws = str(student_id or ""), ps.week_start_key(week)
        if not sid or not ws:
            return None
        if self.mode == "Supabase":
            rows = (self.sb.table(PREFIX + "week_plans").select("*")
                    .eq("student_id", sid).eq("week_start", ws).limit(1).execute().data)
            return ps.normalize_plan(_loads(rows[0].get("plan"), {})) if rows else None
        with sqlite3.connect(self.db) as conn:
            row = conn.execute("SELECT plan FROM study_week_plans WHERE student_id=? AND week_start=?",
                               (sid, ws)).fetchone()
        return ps.normalize_plan(_loads(row[0], {})) if row else None

    def save_plan(self, student_id: Any, week: Any, plan: Mapping) -> None:
        sid, ws = str(student_id or ""), ps.week_start_key(week)
        if not sid or not ws:
            raise ValueError("학생과 주(월요일)가 필요합니다.")
        clean = ps.normalize_plan(plan)
        if self.mode == "Supabase":
            self.sb.table(PREFIX + "week_plans").upsert(
                {"student_id": sid, "week_start": ws, "plan": clean, "updated_at": _now()},
                on_conflict="student_id,week_start").execute()
            return
        with sqlite3.connect(self.db) as conn:
            conn.execute(
                "INSERT INTO study_week_plans(id,student_id,week_start,plan,updated_at) VALUES(?,?,?,?,?)"
                " ON CONFLICT(student_id,week_start) DO UPDATE SET plan=excluded.plan,"
                " updated_at=excluded.updated_at",
                (uuid.uuid4().hex, sid, ws, _json(clean), _now()))

    def save_plans(self, entries: Iterable[tuple[Any, Any, Mapping]]) -> int:
        """여러 학생·여러 주 plan을 한 번에 저장한다 — 여러 학생 학습플랜 일괄 업로드 적용용.

        entries: [(student_id, week, plan), ...]. 수파베이스는 upsert 한 번, SQLite는 같은 연결에서
        차례로 upsert한다(규칙은 save_plan과 같다).
        """
        rows: list[dict] = []
        for student_id, week, plan in entries or []:
            sid, ws = str(student_id or ""), ps.week_start_key(week)
            if not sid or not ws:
                raise ValueError("학생과 주(월요일)가 필요합니다.")
            rows.append({"student_id": sid, "week_start": ws,
                         "plan": ps.normalize_plan(plan), "updated_at": _now()})
        if not rows:
            return 0
        if self.mode == "Supabase":
            self.sb.table(PREFIX + "week_plans").upsert(rows, on_conflict="student_id,week_start").execute()
            return len(rows)
        with sqlite3.connect(self.db) as conn:
            for row in rows:
                conn.execute(
                    "INSERT INTO study_week_plans(id,student_id,week_start,plan,updated_at) VALUES(?,?,?,?,?)"
                    " ON CONFLICT(student_id,week_start) DO UPDATE SET plan=excluded.plan,"
                    " updated_at=excluded.updated_at",
                    (uuid.uuid4().hex, row["student_id"], row["week_start"], _json(row["plan"]),
                     row["updated_at"]))
        return len(rows)

    def shared_fixed(self, student_id: Any) -> dict | None:
        """📌 고정 일정 — 어느 주에 저장했든 학생의 가장 최근 고정을 찾는다.

        고정은 '고정한 주'의 plan에 저장되지만, 다른 주 화면에서도 적용되어야 하므로
        저장된 주들을 훑어 고정이 있는 plan을 돌려준다.
        """
        sid = str(student_id or "")
        if not sid:
            return None
        if self.mode == "Supabase":
            rows = (self.sb.table(PREFIX + "week_plans").select("plan")
                    .eq("student_id", sid).order("week_start", desc=True).execute().data or [])
        else:
            with sqlite3.connect(self.db) as conn:
                rows = [{"plan": r[0]} for r in conn.execute(
                    "SELECT plan FROM study_week_plans WHERE student_id=? ORDER BY week_start DESC",
                    (sid,))]
        for row in rows:
            plan = _loads(row.get("plan"), {}) or {}
            fixed = (plan.get("timetable") or {}).get("fixed") if isinstance(plan, Mapping) else None
            clean = ps.normalize_fixed(fixed)
            if clean:
                return clean
        return None

    def get_fixed_schedule(self, student_id: Any) -> tuple[bool, dict | None]:
        """학생의 📌 고정 일정 — (기록이 있는지, 고정 또는 None).

        고정을 풀면 None을 기록해 두어, 다른 주 plan에 남아 있는 옛 고정이 되살아나지 않게 한다.
        """
        sid = str(student_id or "")
        if not sid:
            return False, None
        if self.mode == "Supabase":
            rows = (self.sb.table(PREFIX + "fixed_schedules").select("*").eq("student_id", sid)
                    .limit(1).execute().data)
            if not rows:
                return False, None
            return True, ps.normalize_fixed(_loads(rows[0].get("fixed"), None))
        with sqlite3.connect(self.db) as conn:
            row = conn.execute("SELECT fixed FROM study_fixed_schedules WHERE student_id=?",
                               (sid,)).fetchone()
        if row is None:
            return False, None
        return True, ps.normalize_fixed(_loads(row[0], None))

    def save_fixed_schedule(self, student_id: Any, fixed: Mapping | None) -> None:
        """고정 저장/해제. None이면 '고정 없음'을 기록한다(해제 전파)."""
        sid = str(student_id or "")
        if not sid:
            raise ValueError("학생이 필요합니다.")
        clean = ps.normalize_fixed(fixed) if fixed else None
        if self.mode == "Supabase":
            self.sb.table(PREFIX + "fixed_schedules").upsert(
                {"student_id": sid, "fixed": clean, "updated_at": _now()},
                on_conflict="student_id").execute()
            return
        with sqlite3.connect(self.db) as conn:
            conn.execute(
                "INSERT INTO study_fixed_schedules(student_id,fixed,updated_at) VALUES(?,?,?)"
                " ON CONFLICT(student_id) DO UPDATE SET fixed=excluded.fixed,"
                " updated_at=excluded.updated_at",
                (sid, _json(clean) if clean else "null", _now()))

    def get_plan_full(self, student_id: Any, week: Any) -> dict:
        """그 주 plan + (없으면) 학생의 📌 고정 일정을 붙여 돌려준다."""
        plan = self.get_plan(student_id, week) or ps.default_plan()
        return self.attach_fixed(student_id, plan)

    def attach_fixed(self, student_id: Any, plan: Mapping) -> dict:
        """plan에 학생의 📌 고정을 붙인다. 고정 해제 기록(None)이 있으면 옛 고정을 쓰지 않는다."""
        plan = ps.normalize_plan(plan)
        known, fixed = self.get_fixed_schedule(student_id)
        if known:
            plan["timetable"]["fixed"] = fixed
            return plan
        if not plan["timetable"].get("fixed"):
            plan["timetable"]["fixed"] = self.shared_fixed(student_id)
        return plan

    def get_plans_full(self, student_id: Any, weeks: Iterable[Any]) -> dict[str, dict]:
        plans = self.get_plans(student_id, weeks)
        fixed = self.shared_fixed(student_id)
        for key, plan in plans.items():
            if fixed and not plan["timetable"].get("fixed"):
                plan["timetable"]["fixed"] = fixed
        return plans

    def get_plans(self, student_id: Any, weeks: Iterable[Any]) -> dict[str, dict]:
        """{week_start: plan} — 저장된 주만 담는다(없는 주는 화면에서 기본값)."""
        sid = str(student_id or "")
        keys = [ps.week_start_key(w) for w in weeks or []]
        keys = [k for k in keys if k]
        out: dict[str, dict] = {}
        if not sid or not keys:
            return out
        if self.mode == "Supabase":
            rows = (self.sb.table(PREFIX + "week_plans").select("*")
                    .eq("student_id", sid).in_("week_start", keys).execute().data)
        else:
            marks = ",".join("?" for _ in keys)
            with sqlite3.connect(self.db) as conn:
                rows = [{"week_start": r[0], "plan": r[1]} for r in conn.execute(
                    f"SELECT week_start, plan FROM study_week_plans WHERE student_id=? "
                    f"AND week_start IN ({marks})", (sid, *keys))]
        for row in rows:
            out[str(row["week_start"])] = ps.normalize_plan(_loads(row.get("plan"), {}))
        return out

    def plans_bulk(self, student_ids: Iterable[Any], weeks: Iterable[Any]) -> dict[tuple[str, str], dict]:
        """여러 학생 × 여러 주의 plan을 한 번에 읽는다 — 일괄 업로드 미리보기·적용용.

        돌려주는 값: {(학생 id, 주 시작 iso): plan} — 값은 get_plan_full과 같은 모양(📌 고정 붙임).
        읽기는 표 2개(fixed_schedules·week_plans)뿐이다(수파베이스는 병렬).
        """
        ids: list[str] = []
        for value in student_ids or []:
            sid = str(value or "")
            if sid and sid not in ids:
                ids.append(sid)
        keys: list[str] = []
        for value in weeks or []:
            key = ps.week_start_key(value)
            if key and key not in keys:
                keys.append(key)
        if not ids or not keys:
            return {}
        fixed_rows, plan_rows = self._gather([
            lambda: self._batch_rows("fixed_schedules", "student_id,fixed", ids, ("student_id",)),
            lambda: self._batch_rows("week_plans", "student_id,week_start,plan", ids,
                                     ("week_start", "student_id")),
        ])
        fixed_by = {str(r.get("student_id") or ""): ps.normalize_fixed(_loads(r.get("fixed"), None))
                    for r in fixed_rows}
        plans_by: dict[str, dict[str, dict]] = {}
        for row in plan_rows:
            sid = str(row.get("student_id") or "")
            key = ps.date_key(row.get("week_start"))
            if sid and key:
                plans_by.setdefault(sid, {})[key] = _loads(row.get("plan"), {})
        out: dict[tuple[str, str], dict] = {}
        for sid in ids:
            raw = plans_by.get(sid) or {}
            known = sid in fixed_by
            fixed = fixed_by.get(sid)
            for key in keys:
                out[(sid, key)] = self._plan_with_fixed(raw, key, known=known, fixed=fixed)
        return out

    # ── 교재 병 ─────────────────────────────────────────────────────
    def add_bottle(self, student_id: Any, subject: str, textbook: str, unit: str, total: Any) -> dict:
        sid = str(student_id or "")
        if not sid:
            raise ValueError("학생이 필요합니다.")
        if subject not in ps.SUBJECT_IDS:
            raise ValueError("과목을 골라 주세요.")
        name = str(textbook or "").strip()
        if not name:
            raise ValueError("교재 이름을 적어 주세요.")
        try:
            amount = int(total)
        except (TypeError, ValueError):
            raise ValueError("총 목표 분량은 숫자여야 합니다.")
        if amount <= 0:
            raise ValueError("총 목표 분량은 1 이상이어야 합니다(가득 찬 병).")
        row = {"id": uuid.uuid4().hex, "student_id": sid, "subject": subject,
               "textbook": name[:60], "unit": unit if unit in ps.UNITS else ps.DEFAULT_UNIT,
               "total": amount, "created_at": _now(), "archived": 0, "paused_until": "",
               "completed_at": ""}
        if self.mode == "Supabase":
            payload = dict(row, archived=False)
            payload["completed_at"] = None      # date 열에는 빈 글자가 아니라 null
            payload["paused_until"] = None      # date 열: 보류 없음은 빈 글자가 아니라 null
            self.sb.table(PREFIX + "bottles").insert(payload).execute()
        else:
            with sqlite3.connect(self.db) as conn:
                conn.execute("INSERT INTO study_bottles"
                             "(id,student_id,subject,textbook,unit,total,created_at,archived,paused_until,"
                             "completed_at)"
                             " VALUES(:id,:student_id,:subject,:textbook,:unit,:total,"
                             ":created_at,:archived,:paused_until,:completed_at)", row)
        saved = self.get_bottle(row["id"]) or row
        saved.update({"deducted": 0, "remaining": saved["total"], "over": 0,
                      "last_deduct": "", "log_count": 0})
        return saved

    def get_bottle(self, bottle_id: Any) -> dict | None:
        bid = str(bottle_id or "")
        if not bid:
            return None
        if self.mode == "Supabase":
            rows = self.sb.table(PREFIX + "bottles").select("*").eq("id", bid).limit(1).execute().data
            return self._bottle_out(rows[0]) if rows else None
        with sqlite3.connect(self.db) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM study_bottles WHERE id=?", (bid,)).fetchone()
        return self._bottle_out(dict(row)) if row else None

    @staticmethod
    def _bottle_out(row: Mapping) -> dict:
        out = dict(row)
        out["id"] = str(out.get("id") or "")
        out["student_id"] = str(out.get("student_id") or "")
        out["subject"] = str(out.get("subject") or "")
        out["textbook"] = str(out.get("textbook") or "")
        out["unit"] = str(out.get("unit") or ps.DEFAULT_UNIT)
        out["total"] = _int(out.get("total"))
        out["paused_until"] = str(out.get("paused_until") or "")
        out["created_at"] = str(out.get("created_at") or "")
        out["completed_at"] = ps.date_key(out.get("completed_at"))
        out["archived"] = bool(out.get("archived"))
        return out

    def list_bottles(self, student_id: Any, include_archived: bool = False) -> list[dict]:
        """병 목록 + 차감 합계·남은 양·마지막 차감일(차감 기록에서 계산)."""
        sid = str(student_id or "")
        if not sid:
            return []
        if self.mode == "Supabase":
            query = self.sb.table(PREFIX + "bottles").select("*").eq("student_id", sid)
            if not include_archived:
                query = query.eq("archived", False)
            rows = query.order("created_at").execute().data or []
        else:
            sql = "SELECT * FROM study_bottles WHERE student_id=?"
            if not include_archived:
                sql += " AND archived=0"
            sql += " ORDER BY created_at"
            with sqlite3.connect(self.db) as conn:
                conn.row_factory = sqlite3.Row
                rows = [dict(r) for r in conn.execute(sql, (sid,))]
        return self._bottles_from_rows(rows, self.list_bottle_logs(sid), include_archived)

    @staticmethod
    def _bottles_from_rows(rows: Iterable[Mapping], logs: Iterable[Mapping],
                           include_archived: bool = False) -> list[dict]:
        """병 행 + 차감 기록 → 차감 합계·잔량·마지막 차감일이 붙은 병 목록.

        `list_bottles`(학생 1명)와 `overview_bundle`(학생 전원)이 **같은 계산**을 쓰도록
        한 곳에 모았다. 병은 만든 순서(created_at)대로, 보관(archived)된 병은 빼고 돌려준다.
        """
        kept = [dict(r) for r in rows or [] if include_archived or not r.get("archived")]
        kept.sort(key=lambda r: (str(r.get("created_at") or ""), str(r.get("id") or "")))
        by_bottle: dict[str, list[dict]] = {}
        for log in logs or []:
            by_bottle.setdefault(str(log.get("bottle_id") or ""), []).append(log)
        out = []
        for row in kept:
            bottle = Store._bottle_out(row)
            own = by_bottle.get(bottle["id"], [])
            deducted = sum(max(0, _int(x.get("amount"))) for x in own)
            bottle["deducted"] = deducted
            bottle["remaining"] = max(0, bottle["total"] - deducted)
            bottle["over"] = max(0, deducted - bottle["total"])
            bottle["last_deduct"] = max((ps.date_key(x.get("date")) for x in own), default="")
            bottle["log_count"] = len(own)
            out.append(bottle)
        return out

    def _write_bottle_fields(self, bottle_id: str, patch: Mapping) -> None:
        """병 칸을 그대로 쓴다(허용한 칸만)."""
        payload = {k: v for k, v in patch.items() if k in BOTTLE_FIELDS}
        if not payload:
            return
        if "archived" in payload:
            payload["archived"] = bool(payload["archived"])
        if "completed_at" in payload:
            payload["completed_at"] = payload["completed_at"] or None   # date 열: 빈 값은 null
        if "paused_until" in payload:
            payload["paused_until"] = ps.date_key(payload["paused_until"]) or None   # date 열: 빈 값은 null
        if self.mode == "Supabase":
            self.sb.table(PREFIX + "bottles").update(payload).eq("id", bottle_id).execute()
            return
        sets = ",".join(f"{k}=?" for k in payload)
        with sqlite3.connect(self.db) as conn:
            conn.execute(f"UPDATE study_bottles SET {sets} WHERE id=?",
                         (*[int(v) if isinstance(v, bool) else ("" if v is None else v)
                            for v in payload.values()], bottle_id))

    def _deducted_total(self, student_id: str, bottle_id: str) -> int:
        return sum(max(0, _int(row.get("amount")))
                   for row in self.list_bottle_logs(student_id, bottle_id=bottle_id))

    def sync_bottle_completion(self, bottle_id: Any, day: Any = None) -> dict | None:
        """잔량이 0이 되면 완독일을 남기고, 다시 늘어나면 지운다(🏆 트로피 선반).

        완독일은 '잔량을 0으로 만든 마지막 차감일'이다. 총 목표량을 늘려 다시 채워지면
        트로피에서 내려간다(완독일 비움).
        """
        bottle = self.get_bottle(bottle_id)
        if not bottle:
            return None
        remaining = max(0, bottle["total"] - self._deducted_total(bottle["student_id"], bottle["id"]))
        if remaining <= 0:
            if not bottle.get("completed_at"):
                logs = self.list_bottle_logs(bottle["student_id"], bottle_id=bottle["id"])
                stamp = (ps.date_key(day) or (logs[-1]["date"] if logs else "")
                         or ps.date_key(_now()))
                self._write_bottle_fields(bottle["id"], {"completed_at": stamp})
        elif bottle.get("completed_at"):
            self._write_bottle_fields(bottle["id"], {"completed_at": ""})
        return self.get_bottle(bottle["id"])

    def update_bottle(self, bottle_id: Any, **fields: Any) -> dict | None:
        """병 정보·보류·보관 상태 바꾸기(허용한 칸만)."""
        current = self.get_bottle(bottle_id)
        if not current:
            return None
        patch = {k: v for k, v in fields.items() if k in BOTTLE_FIELDS}
        if "total" in patch:
            patch["total"] = max(1, _int(patch["total"]))
        if not patch:
            return current
        self._write_bottle_fields(current["id"], patch)
        if "total" in patch:
            self.sync_bottle_completion(current["id"])
        return self.get_bottle(current["id"])

    def pause_bottle(self, bottle_id: Any, until: Any) -> dict | None:
        return self.update_bottle(bottle_id, paused_until=ps.date_key(until))

    def clear_pause(self, bottle_id: Any) -> dict | None:
        return self.update_bottle(bottle_id, paused_until="")

    def add_bottle_log(self, student_id: Any, bottle_id: Any, day: Any, amount: Any,
                       memo: str = "") -> str:
        """차감 정산 한 줄. amount는 1 이상. 병이 그 학생 것인지 확인한다."""
        sid, bid, iso = str(student_id or ""), str(bottle_id or ""), ps.date_key(day)
        if not sid or not bid or not iso:
            raise ValueError("학생·교재·날짜가 필요합니다.")
        bottle = self.get_bottle(bid)
        if not bottle or bottle["student_id"] != sid:
            raise ValueError("이 학생의 교재 병이 아닙니다.")
        try:
            value = int(amount)
        except (TypeError, ValueError):
            raise ValueError("차감량은 숫자여야 합니다.")
        if value <= 0:
            raise ValueError("차감량은 1 이상이어야 합니다.")
        row = {"id": uuid.uuid4().hex, "student_id": sid, "bottle_id": bid, "date": iso,
               "amount": value, "memo": str(memo or "").strip()[:200], "created_at": _now()}
        if self.mode == "Supabase":
            self.sb.table(PREFIX + "bottle_logs").insert(row).execute()
        else:
            with sqlite3.connect(self.db) as conn:
                conn.execute("INSERT INTO study_bottle_logs"
                             "(id,student_id,bottle_id,date,amount,memo,created_at)"
                             " VALUES(:id,:student_id,:bottle_id,:date,:amount,:memo,:created_at)", row)
        self.sync_bottle_completion(bid, iso)
        return row["id"]

    def list_bottle_logs(self, student_id: Any, start: Any = None, end: Any = None,
                         bottle_id: Any = None) -> list[dict]:
        sid = str(student_id or "")
        if not sid:
            return []
        # 범위를 안 주면(그 학생 기록 전부) 날짜 조건을 걸지 않는다 — 더미 날짜는 PostgreSQL이 거절한다.
        start_iso, end_iso = _range_edges(start, end)
        if self.mode == "Supabase":
            query = self.sb.table(PREFIX + "bottle_logs").select("*").eq("student_id", sid)
            query = _filter_range(query, "date", start_iso, end_iso)
            if bottle_id:
                query = query.eq("bottle_id", str(bottle_id))
            rows = query.order("date").order("created_at").execute().data or []
        else:
            sql = "SELECT * FROM study_bottle_logs WHERE student_id=?"
            params: list[Any] = [sid]
            sql, params = _sql_range(sql, params, "date", start_iso, end_iso)
            if bottle_id:
                sql += " AND bottle_id=?"
                params.append(str(bottle_id))
            sql += " ORDER BY date, created_at"
            with sqlite3.connect(self.db) as conn:
                conn.row_factory = sqlite3.Row
                rows = [dict(r) for r in conn.execute(sql, params)]
        return [self._log_out(row) for row in rows]

    @staticmethod
    def _log_out(row: Mapping) -> dict:
        """차감 기록 한 줄 — 수치·날짜를 화면이 바로 쓰는 모양으로."""
        item = dict(row)
        item["student_id"] = str(item.get("student_id") or "")
        item["bottle_id"] = str(item.get("bottle_id") or "")
        item["amount"] = _int(item.get("amount"))
        item["date"] = ps.date_key(item.get("date"))
        return item

    def delete_last_bottle_log(self, student_id: Any, bottle_id: Any, day: Any) -> str | None:
        """'방금 차감 취소' — 그 날 그 교재의 마지막 한 줄만 지운다."""
        sid, bid, iso = str(student_id or ""), str(bottle_id or ""), ps.date_key(day)
        if not sid or not bid or not iso:
            return None        # 날짜가 없으면 '그 날의 마지막 한 줄'을 고를 수 없다(다른 날 기록을 지우지 않게)
        rows = [r for r in self.list_bottle_logs(sid, iso, iso) if r.get("bottle_id") == bid]
        if not rows:
            return None
        target = rows[-1]
        if self.mode == "Supabase":
            self.sb.table(PREFIX + "bottle_logs").delete().eq("id", target["id"]).execute()
        else:
            with sqlite3.connect(self.db) as conn:
                conn.execute("DELETE FROM study_bottle_logs WHERE id=?", (target["id"],))
        self.sync_bottle_completion(bid, iso)
        return str(target["id"])

    # ── 하루 시작/마감 세션 ──────────────────────────────────────────
    def get_session(self, student_id: Any, day: Any) -> dict | None:
        sid, iso = str(student_id or ""), ps.date_key(day)
        if not sid or not iso:
            return None
        if self.mode == "Supabase":
            rows = (self.sb.table(PREFIX + "day_sessions").select("*").eq("student_id", sid)
                    .eq("date", iso).limit(1).execute().data)
            return self._session_out(rows[0]) if rows else None
        with sqlite3.connect(self.db) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM study_day_sessions WHERE student_id=? AND date=?",
                               (sid, iso)).fetchone()
        return self._session_out(dict(row)) if row else None

    @staticmethod
    def _session_out(row: Mapping) -> dict:
        out = dict(row)
        out["student_id"] = str(out.get("student_id") or "")
        out["date"] = ps.date_key(out.get("date"))
        for key in ("started_at", "closed_at", "start_deadline", "close_deadline"):
            out[key] = str(out.get(key) or "")
        for key in ("start_late", "close_late"):
            out[key] = bool(_int(out.get(key)))
        for key in ("start_late_min", "close_late_min"):
            out[key] = _int(out.get(key))
        out["close_pct"] = _int(out.get("close_pct"))
        out["close_memo"] = str(out.get("close_memo") or "").strip()
        return out

    def save_session(self, student_id: Any, day: Any, **fields: Any) -> dict:
        """그날 세션을 부분 갱신(없으면 만든다)."""
        sid, iso = str(student_id or ""), ps.date_key(day)
        if not sid or not iso:
            raise ValueError("학생과 날짜가 필요합니다.")
        current = self.get_session(sid, iso) or {
            "id": uuid.uuid4().hex, "student_id": sid, "date": iso,
            "started_at": "", "start_deadline": "", "start_late": False, "start_late_min": 0,
            "closed_at": "", "close_deadline": "", "close_late": False, "close_late_min": 0,
            "close_pct": 0, "close_memo": "",
        }
        patch = {k: v for k, v in fields.items() if k in SESSION_FIELDS}
        if "close_memo" in patch:
            patch["close_memo"] = str(patch.get("close_memo") or "").strip()[:200]
        current.update(patch)
        payload = {
            "id": current["id"], "student_id": sid, "date": iso,
            "started_at": current["started_at"], "start_deadline": current["start_deadline"],
            "start_late": bool(current["start_late"]), "start_late_min": _int(current["start_late_min"]),
            "closed_at": current["closed_at"], "close_deadline": current["close_deadline"],
            "close_late": bool(current["close_late"]), "close_late_min": _int(current["close_late_min"]),
            "close_pct": _int(current["close_pct"]),
            "close_memo": str(current.get("close_memo") or "").strip()[:200],
        }
        if self.mode == "Supabase":
            self.sb.table(PREFIX + "day_sessions").upsert(payload, on_conflict="student_id,date").execute()
        else:
            with sqlite3.connect(self.db) as conn:
                conn.execute(
                    "INSERT INTO study_day_sessions(id,student_id,date,started_at,start_deadline,"
                    "start_late,start_late_min,closed_at,close_deadline,close_late,close_late_min,close_pct,"
                    "close_memo)"
                    " VALUES(:id,:student_id,:date,:started_at,:start_deadline,:start_late,"
                    ":start_late_min,:closed_at,:close_deadline,:close_late,:close_late_min,:close_pct,"
                    ":close_memo)"
                    " ON CONFLICT(student_id,date) DO UPDATE SET started_at=excluded.started_at,"
                    " start_deadline=excluded.start_deadline, start_late=excluded.start_late,"
                    " start_late_min=excluded.start_late_min, closed_at=excluded.closed_at,"
                    " close_deadline=excluded.close_deadline, close_late=excluded.close_late,"
                    " close_late_min=excluded.close_late_min, close_pct=excluded.close_pct,"
                    " close_memo=excluded.close_memo",
                    payload)
        return self.get_session(sid, iso) or payload

    def list_sessions(self, student_id: Any, start: Any = None, end: Any = None) -> list[dict]:
        sid = str(student_id or "")
        if not sid:
            return []
        # 범위를 안 주면 날짜 조건을 걸지 않는다(위 list_bottle_logs와 같은 이유).
        start_iso, end_iso = _range_edges(start, end)
        if self.mode == "Supabase":
            query = self.sb.table(PREFIX + "day_sessions").select("*").eq("student_id", sid)
            rows = (_filter_range(query, "date", start_iso, end_iso)
                    .order("date").execute().data or [])
        else:
            sql = "SELECT * FROM study_day_sessions WHERE student_id=?"
            sql, params = _sql_range(sql, [sid], "date", start_iso, end_iso)
            sql += " ORDER BY date"
            with sqlite3.connect(self.db) as conn:
                conn.row_factory = sqlite3.Row
                rows = [dict(r) for r in conn.execute(sql, params)]
        return [self._session_out(r) for r in rows]

    # ── 설정(기준 시작/마감 시각) ────────────────────────────────────
    def get_settings(self, student_id: Any) -> dict:
        sid = str(student_id or "")
        raw = None
        if sid:
            if self.mode == "Supabase":
                rows = (self.sb.table(PREFIX + "settings").select("*").eq("student_id", sid)
                        .limit(1).execute().data)
                raw = _loads(rows[0].get("settings"), {}) if rows else None
            else:
                with sqlite3.connect(self.db) as conn:
                    row = conn.execute("SELECT settings FROM study_settings WHERE student_id=?",
                                       (sid,)).fetchone()
                raw = _loads(row[0], {}) if row else None
        return bt.normalize_settings(raw)

    def save_settings(self, student_id: Any, settings: Mapping) -> dict:
        sid = str(student_id or "")
        if not sid:
            raise ValueError("학생이 필요합니다.")
        clean = bt.normalize_settings(settings)
        if self.mode == "Supabase":
            self.sb.table(PREFIX + "settings").upsert(
                {"student_id": sid, "settings": clean, "updated_at": _now()},
                on_conflict="student_id").execute()
        else:
            with sqlite3.connect(self.db) as conn:
                conn.execute(
                    "INSERT INTO study_settings(student_id,settings,updated_at) VALUES(?,?,?)"
                    " ON CONFLICT(student_id) DO UPDATE SET settings=excluded.settings,"
                    " updated_at=excluded.updated_at",
                    (sid, _json(clean), _now()))
        return clean

    # ── 원장님 전체 현황 — 학생 전원을 표마다 한 번씩만 읽는다 ────────────────
    #
    # 예전 `_overview`는 학생 1명마다 7~10번(설정·플랜·고정·교재·차감기록×2·오늘세션·120일 세션)
    # 수파베이스에 차례로 물었다. 47명이면 500번이 넘는 HTTP 요청이 순서대로 쌓여 화면이
    # 몇 분씩 멈췄다. 여기서는 **표 6개만** 읽고 student_id별로 메모리에서 나눈다(병렬 조회).
    BATCH_PAGE = 1000       # 수파베이스 PostgREST가 한 번에 돌려주는 최대 행 수(db-max-rows)
    BATCH_IDS = 100         # `.in_()` 목록 길이 — URL이 길어지지 않게 나누는 단위

    def overview_bundle(self, students: Iterable[Mapping], week: Any, today: Any) -> dict[str, dict]:
        """원장님 전체 현황 — 학생 전원의 자료를 표 6개 조회로 만든다.

        돌려주는 모양은 예전 `admin_view._student_data`와 같다:
        `{학생 id: settings·plan·bottles·logs·session·today_logs·sessions·all_logs·
        trophies·streak·summary}`. 값도 같도록 계산은 기존 함수(`_bottles_from_rows`·
        `bt.decorate`·`bt.streak`·`planner.week_summary` 등)를 그대로 쓴다.

        - 설정·📌 고정·주간 플랜(고정 대체값 찾기까지)·교재 병·차감 기록·최근 120일 세션 = 6회
        - 차감 기록은 학생 전원의 **전 기간**을 읽어 병 잔량과 이번 주·오늘 기록을 모두 여기서 만든다.
        - 행이 1,000개를 넘으면 `.range()`로 이어 읽고, 학생이 많으면 `.in_()` 목록을 나눠 읽는다.
        """
        records = [dict(s) for s in students or [] if str(s.get("id") or "")]
        ids = [str(s["id"]) for s in records]
        if not ids:
            return {}
        today_date = ps.parse_date(today) or clock.today()
        today_iso = today_date.isoformat()
        week_first = ps.week_start(week)
        week_key = week_first.isoformat() if week_first else ""
        week_last = (week_first + timedelta(days=6)).isoformat() if week_first else ""
        session_start = (today_date - timedelta(days=120)).isoformat()

        settings_rows, fixed_rows, plan_rows, bottle_rows, log_rows, session_rows = self._gather([
            lambda: self._batch_rows("settings", "student_id,settings", ids, ("student_id",)),
            lambda: self._batch_rows("fixed_schedules", "student_id,fixed", ids, ("student_id",)),
            lambda: self._batch_rows("week_plans", "student_id,week_start,plan", ids,
                                     ("week_start", "student_id")),
            lambda: self._batch_rows("bottles", "*", ids, ("created_at", "id")),
            lambda: self._batch_rows("bottle_logs", "*", ids, ("date", "created_at", "id")),
            lambda: self._batch_rows("day_sessions", "*", ids, ("date", "student_id"),
                                     start=session_start, end=today_iso, date_column="date"),
        ])

        settings_by = {str(r.get("student_id") or ""): bt.normalize_settings(_loads(r.get("settings"), {}))
                       for r in settings_rows}
        # 이 표에 행이 있는 학생은 '기록된 고정'(null=고정 없음)이 우선 — attach_fixed와 같은 규칙
        fixed_by = {str(r.get("student_id") or ""): ps.normalize_fixed(_loads(r.get("fixed"), None))
                    for r in fixed_rows}
        plans_by: dict[str, dict[str, dict]] = {}
        for row in plan_rows:
            sid = str(row.get("student_id") or "")
            key = ps.date_key(row.get("week_start"))
            if sid and key:
                # 정규화는 그 주 plan을 꺼낼 때만 — 지난 주들은 📌 고정만 보면 된다.
                plans_by.setdefault(sid, {})[key] = _loads(row.get("plan"), {})
        bottles_by = _by_student(bottle_rows)
        logs_by = _by_student(log_rows)
        sessions_by = _by_student(session_rows)

        bundle: dict[str, dict] = {}
        for student in records:
            sid = str(student["id"])
            settings = settings_by.get(sid) or bt.normalize_settings(None)
            plan = self._plan_with_fixed(plans_by.get(sid) or {}, week_key,
                                         known=sid in fixed_by, fixed=fixed_by.get(sid))
            all_logs = [self._log_out(row) for row in logs_by.get(sid, [])]
            bottles = bt.decorate(self._bottles_from_rows(bottles_by.get(sid, []), all_logs),
                                  today_date, settings, closed=calendar_kr.is_closed)
            sessions = [self._session_out(row) for row in sessions_by.get(sid, [])]
            session = next((row for row in sessions if row["date"] == today_iso), None)
            bundle[sid] = {
                "settings": settings,
                "plan": plan,
                "bottles": bottles,
                "logs": [r for r in all_logs if _within(r["date"], week_key, week_last)],
                "session": session,
                "today_logs": [r for r in all_logs if _within(r["date"], today_iso, today_iso)],
                "sessions": sessions,
                "all_logs": all_logs,
                "trophies": bt.trophies(bottles),
                "streak": bt.streak(sessions, today_date, closed=calendar_kr.is_closed),
                "summary": planner.week_summary(plan, week_first or today_date),
            }
        return bundle

    @staticmethod
    def _plan_with_fixed(plans: Mapping[str, dict], week_key: str, known: bool, fixed: Any) -> dict:
        """그 주 plan에 📌 고정을 붙인다 — `get_plan_full`/`attach_fixed`와 같은 규칙.

        `plans`는 그 학생의 주별 plan 전부({week_start: plan(저장된 그대로)}) — 고정 시각표에
        기록이 없는 학생은 예전처럼 '고정이 들어 있는 가장 최근 주'를 대신 쓴다.
        """
        raw = plans.get(week_key) if week_key in plans else None
        plan = ps.normalize_plan(raw if isinstance(raw, Mapping) else ps.default_plan())
        if known:
            plan["timetable"]["fixed"] = fixed
            return plan
        if not plan["timetable"].get("fixed"):
            for key in sorted(plans, reverse=True):
                stored = plans[key] if isinstance(plans.get(key), Mapping) else {}
                candidate = ps.normalize_fixed((stored.get("timetable") or {}).get("fixed"))
                if candidate:
                    plan["timetable"]["fixed"] = candidate
                    break
        return plan

    def _gather(self, jobs: list) -> list:
        """서로 독립인 조회를 병렬로 — 표 6개를 동시에 읽어 기다리는 시간을 겹친다.

        실서버(수파베이스)에서만 병렬로 돌리고 로컬 SQLite는 순서대로 읽는다(개발·시험이 단순해진다).
        스레드 쪽 문제로 실패하면 한 번 더 순차로 읽는다(읽기 전용이라 안전하다).
        """
        if self.mode != "Supabase" or len(jobs) < 2:
            return [job() for job in jobs]
        try:
            with ThreadPoolExecutor(max_workers=min(6, len(jobs))) as pool:
                return [future.result() for future in [pool.submit(job) for job in jobs]]
        except Exception:  # noqa: BLE001 - 스레드에서 못 돌면 순차로 다시 읽는다
            return [job() for job in jobs]

    def _batch_rows(self, table: str, columns: str, ids: list[str], order: tuple[str, ...] = (),
                    start: Any = None, end: Any = None, date_column: str = "") -> list[dict]:
        """여러 학생의 한 표를 한 번에 읽는다(행이 많으면 1,000행씩 이어서).

        `columns`는 수파베이스 select 문법 그대로 — SQLite 조회에도 같은 글자를 그대로 쓴다.
        """
        if not ids:
            return []
        start_iso, end_iso = _range_edges(start, end) if date_column else ("", "")
        rows: list[dict] = []
        for chunk in _chunks(ids, self.BATCH_IDS):
            if self.mode == "Supabase":
                rows.extend(self._sb_pages(table, columns, chunk, order, date_column,
                                           start_iso, end_iso))
            else:
                rows.extend(self._sql_batch(table, columns, chunk, order, date_column,
                                            start_iso, end_iso))
        return rows

    def _sb_pages(self, table: str, columns: str, ids: list[str], order: tuple[str, ...],
                  date_column: str, start_iso: str, end_iso: str) -> list[dict]:
        """`.in_()` + `.range()` 페이지네이션 — db-max-rows(기본 1,000)에 잘리지 않게."""
        out: list[dict] = []
        offset = 0
        while True:
            query = self.sb.table(PREFIX + table).select(columns).in_("student_id", ids)
            if date_column:
                query = _filter_range(query, date_column, start_iso, end_iso)
            for column in order:
                query = query.order(column)
            page = query.range(offset, offset + self.BATCH_PAGE - 1).execute().data or []
            out.extend(page)
            if len(page) < self.BATCH_PAGE:
                return out
            offset += self.BATCH_PAGE

    def _sql_batch(self, table: str, columns: str, ids: list[str], order: tuple[str, ...],
                   date_column: str, start_iso: str, end_iso: str) -> list[dict]:
        """SQLite 쪽 같은 일괄 조회 — IN 목록 + 날짜 범위 + 정렬."""
        marks = ",".join("?" for _ in ids)
        sql = f"SELECT {columns} FROM {PREFIX}{table} WHERE student_id IN ({marks})"
        params: list[Any] = list(ids)
        if date_column:
            sql, params = _sql_range(sql, params, date_column, start_iso, end_iso)
        if order:
            sql += " ORDER BY " + ", ".join(order)
        with sqlite3.connect(self.db) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(r) for r in conn.execute(sql, params)]

    # ── 설명회 참석 신청(1회용) — study_students 표를 빌려 쓴다 ──────────────
    @staticmethod
    def _seminar_out(row: Mapping) -> dict:
        out = dict(row)
        out["id"] = str(out.get("id") or "")
        out["name"] = str(out.get("name") or "").strip()
        out["grade"] = str(out.get("grade") or "").strip()
        out["note"] = str(out.get("note") or "").strip()
        out["created_at"] = str(out.get("created_at") or "")
        out["session_label"] = sm.grade_label(out["grade"])
        return out

    def add_seminar_application(self, grade: Any, name: Any, note: Any = "") -> dict:
        """설명회 참석 신청 한 건 저장. id=seminar_… · class_no=__seminar_202612__ · active=False."""
        clean = sm.clean_application(grade, name, note)
        record = {
            "id": sm.ID_PREFIX + uuid.uuid4().hex,
            "name": clean["name"], "school": "", "grade": clean["grade"],
            "class_no": sm.CLASS_NO, "phone4": "", "schedule": {},
            "active": False, "note": clean["note"], "created_at": sm.now_stamp(),
        }
        if self.mode == "Supabase":
            self.sb.table(PREFIX + "students").insert(dict(record)).execute()
        else:
            with sqlite3.connect(self.db) as conn:
                conn.execute(
                    "INSERT INTO study_students"
                    "(id,name,school,grade,class_no,phone4,schedule,active,note,created_at)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (record["id"], record["name"], "", record["grade"], sm.CLASS_NO, "",
                     _json({}), 0, record["note"], record["created_at"]))
        return self._seminar_out(record)

    def list_seminar_applications(self, grade: Any = None) -> list[dict]:
        """설명회 신청만 — 신청 시각 오름차순. grade를 주면 그 회차만."""
        if self.mode == "Supabase":
            rows = self.sb.table(PREFIX + "students").select("*").execute().data or []
        else:
            with sqlite3.connect(self.db) as conn:
                conn.row_factory = sqlite3.Row
                rows = [dict(r) for r in conn.execute("SELECT * FROM study_students")]
        apps = [self._seminar_out(r) for r in rows if sm.is_seminar_row(r)]
        if grade:
            session = sm.session_for(grade)
            want = session["grade"] if session else str(grade).strip()
            apps = [a for a in apps
                    if a["grade"] == want
                    or (sm.session_for(a["grade"]) or {}).get("grade") == want]
        apps.sort(key=lambda a: (sm.created_sort_key(a["created_at"]), a["id"]))
        return apps

    def delete_seminar_application(self, app_id: Any) -> dict:
        """설명회 신청 한 건 지우기. 9 to 10 학생(id)은 이 함수로 못 지운다(delete_student를 쓴다)."""
        aid = str(app_id or "").strip()
        if not aid:
            raise ValueError("지울 신청을 골라 주세요.")
        if self.mode == "Supabase":
            rows = (self.sb.table(PREFIX + "students").select("*").eq("id", aid)
                    .limit(1).execute().data or [])
            found = rows[0] if rows else None
        else:
            with sqlite3.connect(self.db) as conn:
                conn.row_factory = sqlite3.Row
                row = conn.execute("SELECT * FROM study_students WHERE id=?", (aid,)).fetchone()
            found = dict(row) if row else None
        if not found or not sm.is_seminar_row(found):
            raise ValueError("설명회 신청 명단에서 그 신청을 찾지 못했습니다(이미 지워졌을 수 있습니다).")
        app = self._seminar_out(found)
        if self.mode == "Supabase":
            self.sb.table(PREFIX + "students").delete().eq("id", aid).execute()
        else:
            with sqlite3.connect(self.db) as conn:
                conn.execute("DELETE FROM study_students WHERE id=?", (aid,))
        return app

    def clear_seminar_applications(self) -> int:
        """설명회 신청 명단 전체 삭제(1회용 정리). 9 to 10 학생 명부·기록은 건드리지 않는다."""
        apps = self.list_seminar_applications()
        if not apps:
            return 0
        if self.mode == "Supabase":
            self.sb.table(PREFIX + "students").delete().eq("class_no", sm.CLASS_NO).execute()
            for app in self.list_seminar_applications():   # class_no가 달라도 seminar_ 접두사면 함께
                self.sb.table(PREFIX + "students").delete().eq("id", app["id"]).execute()
        else:
            with sqlite3.connect(self.db) as conn:
                conn.execute("DELETE FROM study_students WHERE class_no=? OR id LIKE ?",
                             (sm.CLASS_NO, sm.ID_PREFIX + "%"))
        return len(apps)

    # ── 보조 ─────────────────────────────────────────────────────────
    def health(self) -> dict:
        try:
            self.list_students(active_only=False)
            return {"ok": True, "mode": self.mode}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "mode": self.mode, "error": str(exc)}
