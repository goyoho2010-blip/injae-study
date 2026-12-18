"""v3.7 이전 UTC로 찍힌 기록 → 한국 시각(KST) 보정 스크립트 (**작성만 해 둠 · 실행은 천명님이 결정**).

배경
- v3.7 전에는 `clock.now()`가 서버(Streamlit Community Cloud = UTC)의 `datetime.now()`를 그대로
  돌려줬다. 그래서 한국 시각보다 9시간 이른 값이 기록됐다.
  · `study_day_sessions.started_at`·`closed_at`('HH:MM')과 지각 판정(`start_late`·`start_late_min`·
    `close_late`·`close_late_min`), `date`
  · `study_bottle_logs.date`, `study_bottles.completed_at` — UTC 날짜(한국 00:00~09:00은 하루 전)
  · 화면에 시각으로 보이는 `created_at`·`confirmed_at` 등 — 9시간 이른 벽시계
- 이미 저장된 기록은 이 스크립트를 **천명님이 실행하기로 정하실 때만** 바꾼다.
  기본은 읽기만 하는 미리보기이고, `--apply`를 붙여야 저장소에 쓴다.

무엇을 하는가
1. `study_day_sessions` — 저장된 (UTC 날짜 + UTC 'HH:MM')을 한국 날짜·시각으로 다시 세우고,
   기준 시각(`start_deadline`·`close_deadline`, 없으면 09:00·22:50)과 견주어 지각 칸을 다시 계산한다.
   UTC 날짜 경계(한국 09:00)를 넘나든 세션은 한 행이 두 한국 날짜로 갈라지거나 두 행이 한 날짜로
   합쳐질 수 있다. 시작·마감이 겹치거나(v3.7 이후 새 행과 같은 날짜 포함) 판단이 갈리는 묶음은
   **고치지 않고 '확인 필요'로만 보고**한다.
2. `study_week_plans.plan` — JSON 안의 `weekly.confirmed_at`(9시간 이른 벽시계)을 +9시간.
   `timetable.fixed.pinned_at`은 날짜만 있어 자동 판정하지 않고, 하루 어긋났을 수 있는 후보만 알린다.
3. 시각 칸(`timestamptz`/문자열) — v3.7 전에 쓰인 `created_at`·`updated_at`을 +9시간.
   설명회 신청 행(`id=seminar_…`, `created_at`이 이미 `+09:00`)은 건드리지 않는다.
4. `study_bottle_logs.date` — 그 기록의 `created_at`(+9시간) 날짜로. `study_bottles.completed_at`도
   같은 차감 기록 날짜를 따라 옮긴다. `study_bottles.paused_until`은 날짜만 있어 '확인 필요'로만 센다.

기준 시각(`--before`)
- v3.7이 배포된 한국 시각을 넘긴다(예: `--before 2026-12-18T14:00`).
  v3.7 전 기록은 벽시계가 한국 시각보다 9시간 이르므로, 저장된 벽시계가 `--before − 9시간`보다
  이른 행만 보정한다. 그 뒤에 쓰인 행은 건드리지 않는다.

사용법
    # (읽기만 — 아무것도 바꾸지 않는다)
    SUPABASE_URL=... SUPABASE_KEY=... python3 tools/fix_kst_timestamps.py --before 2026-12-18T14:00
    # 로컬 SQLite에서 먼저 시험
    python3 tools/fix_kst_timestamps.py --data-dir .demo-data --before 2026-12-18T14:00
    # 실제로 반영(천명님이 정하신 뒤에만)
    SUPABASE_URL=... SUPABASE_KEY=... python3 tools/fix_kst_timestamps.py --before 2026-12-18T14:00 --apply

- 수파베이스 접속 정보는 앱의 Streamlit Secrets가 아니라 환경변수 `SUPABASE_URL`·`SUPABASE_KEY`로 받는다.
- 학생 이름은 출력하지 않는다(학생 id 앞 8자만).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import bottles as bt  # noqa: E402  — 지각 판정 규칙을 앱과 똑같이 쓴다
import seminar as sm  # noqa: E402  — 설명회 신청 행(이미 +09:00) 구분

KST_SHIFT = timedelta(hours=9)
DEFAULT_START = bt.DEFAULT_START   # '09:00'
DEFAULT_CLOSE = bt.DEFAULT_CLOSE   # '22:50'
OFFSET_RE = re.compile(r"[+-]\d\d:\d\d$")

SESSION_COLUMNS = ("student_id", "date", "started_at", "start_deadline", "start_late",
                   "start_late_min", "closed_at", "close_deadline", "close_late",
                   "close_late_min", "close_pct", "close_memo")

# (표, 기본키 칸, 시각 칸)
TIMESTAMP_COLUMNS = (
    ("study_students", "id", "created_at"),
    ("study_week_plans", "id", "updated_at"),
    ("study_bottles", "id", "created_at"),
    ("study_bottle_logs", "id", "created_at"),
    ("study_settings", "student_id", "updated_at"),
    ("study_fixed_schedules", "student_id", "updated_at"),
)


# ── 시각 문자열 도우미 ───────────────────────────────────────────────
def parse_wall(value: Any) -> tuple[datetime, bool] | None:
    """저장된 시각 → (벽시계 naive datetime, UTC로 저장됐는지).

    - naive('2026-12-18T00:30:00') · '+00:00'·'Z' → UTC 벽시계(True)
    - '+09:00' → 이미 한국 시각(False) — 설명회 신청 시각처럼 v3.4부터 한국 시각으로 적은 값
    """
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value).strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return None
    offset = dt.utcoffset()
    if offset is not None and offset == KST_SHIFT:
        return dt.replace(tzinfo=None), False
    if offset is not None and offset != timedelta(0):
        dt = dt.astimezone(timezone.utc)
    return dt.replace(tzinfo=None), True


def format_like(original: Any, shifted: datetime) -> str:
    """원래 문자열의 모양(naive / +00:00 / Z)을 유지해 shifted를 문자열로."""
    if isinstance(original, datetime):
        text = original.isoformat()
    else:
        text = str(original or "").strip()
    body = shifted.isoformat(timespec="seconds")
    if text.endswith("Z"):
        return body + "Z"
    if text.endswith("+00:00"):
        return body + "+00:00"
    return body


def parse_hhmm(value: Any) -> time | None:
    text = str(value or "").strip()
    if not text:
        return None
    parts = text.split(":")
    try:
        hour, minute = int(parts[0]), int(parts[1])
    except (ValueError, IndexError):
        return None
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return time(hour, minute)
    return None


def as_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if len(text) < 10:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _short(item_id: Any) -> str:
    return str(item_id or "")[:8]


# ── 보정 계획(순수 함수 — 저장소를 건드리지 않는다) ───────────────────
@dataclass
class RepairPlan:
    updates: list[dict] = field(default_factory=list)   # {table,key,key_value,changes,why}
    inserts: list[dict] = field(default_factory=list)   # {table,row,why}
    deletes: list[dict] = field(default_factory=list)   # {table,key,key_value,why}
    notes: list[str] = field(default_factory=list)      # 사람이 확인할 것
    counts: dict[str, int] = field(default_factory=dict)

    def add_count(self, key: str, amount: int = 1) -> None:
        self.counts[key] = self.counts.get(key, 0) + amount

    @property
    def empty(self) -> bool:
        return not (self.updates or self.inserts or self.deletes)


def _session_events(row: dict, old_before: datetime) -> list[dict]:
    """세션 한 행의 시작·마감 시각을 한국 시각으로 옮겨 본다(저장은 하지 않는다)."""
    day = as_date(row.get("date"))
    if day is None:
        return []
    events = []
    for kind, col in (("start", "started_at"), ("close", "closed_at")):
        clock_time = parse_hhmm(row.get(col))
        if clock_time is None:
            continue
        wall = datetime.combine(day, clock_time)
        old = wall < old_before
        kst = wall + KST_SHIFT if old else wall
        events.append({"kind": kind, "wall": wall, "kst": kst, "old": old})
    return events


def _new_session_id() -> str:
    return uuid.uuid4().hex


def repair_sessions(rows: list[dict], cutoff: datetime) -> RepairPlan:
    plan = RepairPlan()
    old_before = cutoff - KST_SHIFT
    fresh_keys: dict[tuple[str, str], dict] = {}
    by_student: dict[str, list[dict]] = {}

    for row in rows:
        sid = str(row.get("student_id") or "")
        day = as_date(row.get("date"))
        if not sid or day is None:
            plan.add_count("sessions_skipped")
            continue
        events = _session_events(row, old_before)
        if not events:
            plan.add_count("sessions_skipped")
            continue
        if not any(e["old"] for e in events):
            fresh_keys[(sid, day.isoformat())] = row
            plan.add_count("sessions_already_kst")
            continue
        by_student.setdefault(sid, []).append(row)

    for sid, srows in by_student.items():
        row_events = [(row, _session_events(row, old_before)) for row in srows]
        groups: dict[str, dict] = {}
        for row, events in row_events:
            for event in events:
                key = event["kst"].date().isoformat()
                group = groups.setdefault(key, {"start": [], "close": [], "sources": set()})
                group[event["kind"]].append((row, event))
                group["sources"].add(str(row.get("id")))

        conflicts: dict[str, list[str]] = {}
        for key, group in groups.items():
            reasons = []
            if len(group["start"]) > 1:
                reasons.append("시작 시각이 두 행에 있습니다")
            if len(group["close"]) > 1:
                reasons.append("마감 시각이 두 행에 있습니다")
            if (sid, key) in fresh_keys:
                reasons.append("같은 날짜에 이미 v3.7 이후(한국 시각) 행이 있습니다")
            if reasons:
                conflicts[key] = reasons

        # 충돌한 묶음의 원본 행은 아무것도 건드리지 않는다 — 그 행을 쓰는 다른 묶음도 확인 필요로
        locked = {rid for key in conflicts for rid in groups[key]["sources"]}
        grew = True
        while grew:
            grew = False
            for key, group in groups.items():
                if key in conflicts:
                    continue
                if group["sources"] & locked:
                    conflicts[key] = ["충돌한 묶음과 같은 원본 행을 씁니다"]
                    new_ids = group["sources"] - locked
                    if new_ids:
                        locked |= new_ids
                        grew = True
        clean_groups = {key: group for key, group in groups.items() if key not in conflicts}

        for key, reasons in conflicts.items():
            plan.add_count("sessions_conflict")
            plan.notes.append(f"세션 확인 필요 [{_short(sid)} · {key}]: {'; '.join(reasons)} — 손대지 않았습니다")

        if not clean_groups:
            continue

        source_rows = {str(row.get("id")): row for row in srows}
        available = [rid for rid in source_rows if rid not in locked]
        used: set[str] = set()

        def pick_id(key: str, group: dict) -> str:
            sources = [rid for rid in group["sources"] if rid in available and rid not in used]
            # 그 날짜와 같은 행이 있으면 그 id를 그대로 쓴다(update)
            for rid in sources:
                if str(as_date(source_rows[rid].get("date"))) == key:
                    return rid
            if sources:
                return sources[0]
            return _new_session_id()

        targets = {}
        for key, group in sorted(clean_groups.items()):
            rid = pick_id(key, group)
            used.add(rid)
            target = {col: "" for col in SESSION_COLUMNS}
            target["student_id"] = sid
            target["date"] = key
            target["start_late"] = False
            target["start_late_min"] = 0
            target["close_late"] = False
            target["close_late_min"] = 0
            target["close_pct"] = 0
            target["close_memo"] = ""
            if group["start"]:
                row, event = group["start"][0]
                kst = event["kst"]
                deadline = str(row.get("start_deadline") or "") or DEFAULT_START
                check = bt.late_check(kst, deadline)
                target.update(started_at=kst.strftime("%H:%M"), start_deadline=deadline,
                              start_late=bool(check["late"]), start_late_min=int(check["minutes"]))
            if group["close"]:
                row, event = group["close"][0]
                kst = event["kst"]
                deadline = str(row.get("close_deadline") or "") or DEFAULT_CLOSE
                check = bt.late_check(kst, deadline)
                target.update(closed_at=kst.strftime("%H:%M"), close_deadline=deadline,
                              close_late=bool(check["late"]), close_late_min=int(check["minutes"]),
                              close_pct=int(row.get("close_pct") or 0),
                              close_memo=str(row.get("close_memo") or ""))
            target["id"] = rid
            targets[key] = target

        for rid, row in source_rows.items():
            if rid in locked or rid in used:
                continue
            plan.deletes.append({"table": "study_day_sessions", "key": "id", "key_value": rid,
                                 "why": "같은 한국 날짜로 합쳐진 이전 UTC 행"})
            plan.add_count("sessions_delete")

        existing_by_id = {str(r.get("id")): r for r in rows}
        for key, target in targets.items():
            before = existing_by_id.get(target["id"])
            if before is None:
                plan.inserts.append({"table": "study_day_sessions", "row": target,
                                     "why": "UTC 날짜 경계를 넘어 한국 날짜로 갈라진 세션"})
                plan.add_count("sessions_insert")
                continue
            # SQLite의 0/1과 bool처럼 타입만 다른 같은 값은 바꾸지 않는다(_norm)
            changes = {col: target[col] for col in SESSION_COLUMNS
                       if _norm(before.get(col)) != _norm(target[col])}
            if changes:
                plan.updates.append({"table": "study_day_sessions", "key": "id",
                                     "key_value": target["id"], "changes": changes,
                                     "why": "UTC 시각·날짜 → 한국 시각·날짜, 지각 재계산"})
                plan.add_count("sessions_update")
    return plan


def _norm(value: Any) -> str:
    """비교용 문자열 — bool과 SQLite의 0/1을 같은 값으로 본다."""
    if isinstance(value, bool):
        return "1" if value else "0"
    if value is None:
        return ""
    return str(value).strip()


def repair_week_plans(rows: list[dict], cutoff: datetime) -> RepairPlan:
    plan = RepairPlan()
    old_before = cutoff - KST_SHIFT
    for row in rows:
        raw_plan = row.get("plan")
        if isinstance(raw_plan, str):
            try:
                plan_data = json.loads(raw_plan)
            except ValueError:
                plan.add_count("plans_skipped")
                continue
        elif isinstance(raw_plan, dict):
            plan_data = raw_plan
        else:
            plan.add_count("plans_skipped")
            continue
        changed = False
        weekly = plan_data.get("weekly")
        if isinstance(weekly, dict) and weekly.get("confirmed_at"):
            parsed = parse_wall(weekly.get("confirmed_at"))
            if parsed and parsed[1] and parsed[0] < old_before:
                weekly["confirmed_at"] = (parsed[0] + KST_SHIFT).isoformat(timespec="seconds")
                changed = True
                plan.add_count("plans_confirmed_at")
        fixed = ((plan_data.get("timetable") or {}).get("fixed") or {})
        pinned = as_date(fixed.get("pinned_at")) if isinstance(fixed, dict) else None
        updated = parse_wall(row.get("updated_at"))
        if pinned and updated and updated[1]:
            updated_kst = updated[0] + KST_SHIFT
            if updated[0].date() == pinned and updated_kst.date() != pinned:
                plan.add_count("plans_pinned_candidates")
                plan.notes.append(
                    f"주간 플랜 확인 필요 [{_short(row.get('id'))}]: pinned_at {pinned} — "
                    f"updated_at(UTC {updated[0]}) 기준 한국 날짜는 {updated_kst.date()}일 수 있습니다"
                    " (날짜만 저장돼 자동 보정하지 않았습니다)")
        if changed:
            plan.updates.append({"table": "study_week_plans", "key": "id",
                                 "key_value": str(row.get("id")), "changes": {"plan": plan_data},
                                 "why": "확정 시각(JSON) +9시간"})
    return plan


def _is_seminar_row(row: dict) -> bool:
    """설명회 신청 행 — created_at을 v3.4부터 한국 시각(+09:00)으로 적어 이미 옳다."""
    if sm.is_seminar_row(row):
        return True
    created = row.get("created_at")
    return isinstance(created, str) and "+09:00" in created


def repair_timestamps(table: str, rows: list[dict], column: str,
                      cutoff: datetime) -> RepairPlan:
    plan = RepairPlan()
    old_before = cutoff - KST_SHIFT
    key_col = "id" if table not in ("study_settings", "study_fixed_schedules") else "student_id"
    for row in rows:
        if table == "study_students" and _is_seminar_row(row):
            plan.add_count("timestamps_seminar_skipped")
            continue
        original = row.get(column)
        parsed = parse_wall(original)
        if not parsed:
            continue
        wall, is_utc = parsed
        if not is_utc:
            plan.add_count("timestamps_already_kst")
            continue
        if wall >= old_before:
            plan.add_count("timestamps_after_cutoff")
            continue
        shifted = wall + KST_SHIFT
        new_text = format_like(original, shifted)
        if new_text == str(original):
            continue
        plan.updates.append({"table": table, "key": key_col,
                             "key_value": str(row.get(key_col)), "changes": {column: new_text},
                             "why": "UTC 벽시계 → 한국 시각 +9시간"})
        plan.add_count(f"timestamps_{table}")
    return plan


def repair_bottle_log_dates(rows: list[dict], cutoff: datetime) -> tuple[RepairPlan, dict]:
    """차감 기록의 date를 created_at(+9h)의 한국 날짜로. 함께 (bottle_id, 옛날짜) → 새 날짜 지도를 돌려준다."""
    plan = RepairPlan()
    old_before = cutoff - KST_SHIFT
    mapping: dict[tuple[str, str], set[str]] = {}
    for row in rows:
        parsed = parse_wall(row.get("created_at"))
        if not parsed or not parsed[1]:
            continue
        wall, _ = parsed
        if wall >= old_before:
            continue
        old_date = str(row.get("date") or "")[:10]
        new_date = (wall + KST_SHIFT).date().isoformat()
        if not old_date or new_date == old_date:
            continue
        mapping.setdefault((str(row.get("bottle_id")), old_date), set()).add(new_date)
        plan.updates.append({"table": "study_bottle_logs", "key": "id",
                             "key_value": str(row.get("id")), "changes": {"date": new_date},
                             "why": "UTC 날짜 → 한국 날짜(00:00~09:00 기록)"})
        plan.add_count("bottle_log_dates")
    unique = {key: next(iter(vals)) for key, vals in mapping.items() if len(vals) == 1}
    return plan, unique


def repair_bottle_completed(rows: list[dict], log_dates: dict) -> RepairPlan:
    plan = RepairPlan()
    for row in rows:
        done = as_date(row.get("completed_at"))
        if done is None:
            continue
        new_date = log_dates.get((str(row.get("id")), done.isoformat()))
        if new_date and new_date != done.isoformat():
            plan.updates.append({"table": "study_bottles", "key": "id",
                                 "key_value": str(row.get("id")),
                                 "changes": {"completed_at": new_date},
                                 "why": "완독일 → 차감 기록의 한국 날짜"})
            plan.add_count("bottle_completed_at")
        paused = as_date(row.get("paused_until"))
        if paused is not None:
            plan.add_count("bottle_paused_review")
            plan.notes.append(
                f"교재 보류 확인 필요 [bottle {_short(row.get('id'))}]: paused_until {paused} — "
                "날짜만 저장돼 있어 자동 보정하지 않았습니다(00:00~09:00에 눌렀다면 하루 차이)")
    return plan


# ── 저장소 어댑터 ────────────────────────────────────────────────────
class SqliteBackend:
    mode = "로컬 SQLite"

    def __init__(self, data_dir: str):
        self.db = os.path.join(os.path.abspath(data_dir), "injae_study.db")
        if not os.path.exists(self.db):
            raise SystemExit(f"SQLite 파일이 없습니다: {self.db}")

    def fetch(self, table: str) -> list[dict]:
        with sqlite3.connect(self.db) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(r) for r in conn.execute(f"SELECT * FROM {table}")]

    @staticmethod
    def _value(value: Any) -> Any:
        if isinstance(value, bool):
            return 1 if value else 0
        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=False)
        return value

    def update(self, table: str, key: str, key_value: Any, changes: dict) -> None:
        cols = ", ".join(f"{col}=?" for col in changes)
        params = [self._value(v) for v in changes.values()] + [key_value]
        with sqlite3.connect(self.db) as conn:
            conn.execute(f"UPDATE {table} SET {cols} WHERE {key}=?", params)

    def insert(self, table: str, row: dict) -> None:
        cols = ", ".join(row.keys())
        marks = ", ".join("?" for _ in row)
        values = [self._value(v) for v in row.values()]
        with sqlite3.connect(self.db) as conn:
            conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", values)

    def delete(self, table: str, key: str, key_value: Any) -> None:
        with sqlite3.connect(self.db) as conn:
            conn.execute(f"DELETE FROM {table} WHERE {key}=?", (key_value,))


class SupabaseBackend:
    mode = "수파베이스"

    def __init__(self, url: str, key: str):
        from supabase import create_client

        self.sb = create_client(url, key)

    def fetch(self, table: str) -> list[dict]:
        rows: list[dict] = []
        size, offset = 1000, 0
        while True:
            page = (self.sb.table(table).select("*").range(offset, offset + size - 1)
                    .execute().data or [])
            rows.extend(page)
            if len(page) < size:
                return rows
            offset += size

    def update(self, table: str, key: str, key_value: Any, changes: dict) -> None:
        self.sb.table(table).update(changes).eq(key, key_value).execute()

    def insert(self, table: str, row: dict) -> None:
        self.sb.table(table).insert(row).execute()

    def delete(self, table: str, key: str, key_value: Any) -> None:
        self.sb.table(table).delete().eq(key, key_value).execute()


# ── 계획 합치기·적용·출력 ────────────────────────────────────────────
def build_plan(backend, cutoff: datetime) -> RepairPlan:
    plan = RepairPlan()

    sessions = backend.fetch("study_day_sessions")
    _merge(plan, repair_sessions(sessions, cutoff))

    plans = backend.fetch("study_week_plans")
    _merge(plan, repair_week_plans(plans, cutoff))

    for table, key_col, column in TIMESTAMP_COLUMNS:
        rows = backend.fetch(table)
        _merge(plan, repair_timestamps(table, rows, column, cutoff))

    logs = backend.fetch("study_bottle_logs")
    log_plan, log_dates = repair_bottle_log_dates(logs, cutoff)
    _merge(plan, log_plan)

    bottles = backend.fetch("study_bottles")
    _merge(plan, repair_bottle_completed(bottles, log_dates))
    return plan


def _merge(base: RepairPlan, extra: RepairPlan) -> None:
    base.updates.extend(extra.updates)
    base.inserts.extend(extra.inserts)
    base.deletes.extend(extra.deletes)
    base.notes.extend(extra.notes)
    for key, value in extra.counts.items():
        base.counts[key] = base.counts.get(key, 0) + value


def apply_plan(backend, plan: RepairPlan) -> None:
    # 합쳐져 없어지는 행을 먼저 지워 unique(student_id, date) 충돌을 피한다.
    for item in plan.deletes:
        backend.delete(item["table"], item["key"], item["key_value"])
    for item in plan.updates:
        backend.update(item["table"], item["key"], item["key_value"], item["changes"])
    for item in plan.inserts:
        backend.insert(item["table"], item["row"])


def summary_lines(plan: RepairPlan) -> list[str]:
    lines = []
    labels = (
        ("sessions_update", "세션 행 수정(시각·날짜·지각 재계산)"),
        ("sessions_insert", "세션 행 새로 추가(UTC 날짜 경계로 갈라짐)"),
        ("sessions_delete", "세션 행 합침 삭제"),
        ("sessions_conflict", "세션 '확인 필요'(고치지 않음)"),
        ("sessions_skipped", "세션 건너뜀(시각 없음)"),
        ("sessions_already_kst", "세션 이미 한국 시각(건드리지 않음)"),
        ("plans_confirmed_at", "주간 플랜 확정 시각(JSON) +9시간"),
        ("plans_pinned_candidates", "주간 플랜 pinned_at '확인 필요'"),
        ("plans_skipped", "주간 플랜 건너뜀"),
        ("timestamps_study_students", "명부 created_at +9시간(설명회 신청 제외)"),
        ("timestamps_study_week_plans", "주간 플랜 updated_at +9시간"),
        ("timestamps_study_bottles", "교재 병 created_at +9시간"),
        ("timestamps_study_bottle_logs", "차감 기록 created_at +9시간"),
        ("timestamps_study_settings", "설정 updated_at +9시간"),
        ("timestamps_study_fixed_schedules", "📌 고정 updated_at +9시간"),
        ("timestamps_seminar_skipped", "설명회 신청 행 건너뜀(이미 +09:00)"),
        ("timestamps_already_kst", "이미 한국 시각(+09:00) 값 건너뜀"),
        ("timestamps_after_cutoff", "기준 시각 뒤 기록(건드리지 않음)"),
        ("bottle_log_dates", "차감 기록 date → 한국 날짜"),
        ("bottle_completed_at", "교재 완독일 → 한국 날짜"),
        ("bottle_paused_review", "교재 보류 '확인 필요'(날짜만 있음)"),
    )
    for key, label in labels:
        if plan.counts.get(key):
            lines.append(f"  - {label}: {plan.counts[key]}건")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v3.7 이전 UTC로 찍힌 9to10 기록을 한국 시각(KST)으로 보정합니다(기본은 미리보기).")
    parser.add_argument("--before", required=True,
                        help="v3.7 배포 시각(KST, 예: 2026-12-18T14:00). 이보다 먼저 쓰인 기록만 보정")
    parser.add_argument("--apply", action="store_true", help="실제로 저장합니다(없으면 읽기만)")
    parser.add_argument("--data-dir", default="", help="로컬 SQLite 폴더. 비우면 SUPABASE_URL·SUPABASE_KEY 사용")
    parser.add_argument("--json", default="", help="보정 계획을 JSON 파일로도 저장(선택)")
    args = parser.parse_args(argv)

    try:
        cutoff = datetime.fromisoformat(args.before.replace("/", "-"))
    except ValueError:
        raise SystemExit(f"--before 형식이 올바르지 않습니다: {args.before}")
    if cutoff.tzinfo is not None:
        cutoff = cutoff.astimezone(timezone(timedelta(hours=9))).replace(tzinfo=None)

    if args.data_dir:
        backend = SqliteBackend(args.data_dir)
    else:
        url = os.environ.get("SUPABASE_URL", "").strip()
        key = os.environ.get("SUPABASE_KEY", "").strip()
        if not (url and key):
            raise SystemExit("SUPABASE_URL·SUPABASE_KEY 환경변수를 주거나 --data-dir 로 로컬 SQLite를 지정하세요.")
        backend = SupabaseBackend(url, key)

    plan = build_plan(backend, cutoff)
    print(f"[KST 보정{' — 실제 적용' if args.apply else ' — 미리보기(변경 없음)'}] "
          f"저장소: {backend.mode} · 기준 시각(KST): {cutoff.isoformat(sep=' ')}")
    print("바꿀 내용:")
    lines = summary_lines(plan)
    print("\n".join(lines) if lines else "  (없음)")
    if plan.notes:
        print("확인 필요:")
        for note in plan.notes[:200]:
            print("  *", note)
        if len(plan.notes) > 200:
            print(f"  ... 그 밖에 {len(plan.notes) - 200}건")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fp:
            json.dump({"cutoff_kst": cutoff.isoformat(), "applied": bool(args.apply),
                       "counts": plan.counts, "notes": plan.notes,
                       "updates": plan.updates, "inserts": plan.inserts,
                       "deletes": plan.deletes}, fp, ensure_ascii=False, indent=2, default=str)
        print(f"계획 JSON: {args.json}")
    if args.apply:
        if plan.empty and not plan.notes:
            print("바꿀 것이 없습니다.")
            return 0
        apply_plan(backend, plan)
        print("적용했습니다. 되돌리려면 이 스크립트 실행 전에 수파베이스 백업(또는 표 내보내기)을 써야 합니다.")
    else:
        print("읽기만 했습니다. 실제로 바꾸려면 --apply 를 붙여 다시 실행하세요.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
