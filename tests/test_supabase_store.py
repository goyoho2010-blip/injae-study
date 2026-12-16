"""수파베이스 모드 — 명부 수기 등록·개별 삭제가 '자식 표 → 명부' 순서로 지워지는지 확인한다.

실서버 키 없이 돌도록 `supabase` 모듈을 가짜로 갈아 끼운다. 가짜 클라이언트는 표별 행을
메모리에 들고 있어서, 지운 뒤 **정말 남은 행이 없는지**를 직접 볼 수 있다(실서버에서는
`on delete cascade`가 걸려 있지만, 자식부터 지우므로 제약이 없어도 같은 결과가 나온다).
"""

from __future__ import annotations

import sys
import types
from datetime import datetime

import pytest

from storage import Store


class FakeResponse:
    def __init__(self, data):
        self.data = data
        self.count = len(data)


class FakeAPIError(Exception):
    """실서버 postgrest.APIError(400) 흉내 — 날짜 열에 이상한 값이 가면 터진다."""


# 수파베이스 스키마에서 date 형인 열 — PostgreSQL이 아니면 'date/time field value out of range'로 거절한다.
DATE_COLUMNS = {"date", "week_start", "paused_until", "completed_at"}


def _is_date(value) -> bool:
    if not isinstance(value, str):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def _check_date(column: str, value) -> None:
    if column in DATE_COLUMNS and value is not None and not _is_date(value):
        raise FakeAPIError(
            f"date/time field value out of range: \"{value}\" (컬럼 {column})")


class FakeQuery:
    def __init__(self, client: "FakeClient", table: str):
        self.client = client
        self.table = table
        self.op = "select"
        self.filters: list[tuple] = []
        self.payload = None

    # ── 조회·조건 ──
    def select(self, columns: str = "*", **_kw):
        self.op = "select"
        return self

    def eq(self, column: str, value):
        self.filters.append(("eq", column, value))
        return self

    def in_(self, column: str, values):
        self.filters.append(("in", column, list(values)))
        return self

    def gte(self, column: str, value):
        _check_date(column, value)
        self.filters.append(("gte", column, value))
        return self

    def lte(self, column: str, value):
        _check_date(column, value)
        self.filters.append(("lte", column, value))
        return self

    def order(self, *_a, **_k):
        return self

    def limit(self, _n):
        return self

    # ── 쓰기 ──
    def delete(self):
        self.op = "delete"
        return self

    def update(self, payload):
        self.op, self.payload = "update", dict(payload)
        self._check_payload()
        return self

    def upsert(self, payload, on_conflict=None):
        self.op, self.payload = "upsert", dict(payload)
        self._check_payload()
        return self

    def insert(self, payload):
        self.op, self.payload = "insert", dict(payload)
        self._check_payload()
        return self

    def _check_payload(self) -> None:
        """쓰기 값이 date 열에 맞는지 — 빈 글자('')나 더미 날짜를 실제 키와 같이 잡아낸다."""
        for column, value in (self.payload or {}).items():
            _check_date(column, value)


    # ── 실행 ──
    def _match(self, row: dict) -> bool:
        for kind, column, value in self.filters:
            current = row.get(column)
            if kind == "eq" and current != value:
                return False
            if kind == "in" and current not in value:
                return False
            if kind == "gte" and not (current is not None and current >= value):
                return False
            if kind == "lte" and not (current is not None and current <= value):
                return False
        return True

    def _key(self, payload: dict) -> list:
        if payload.get("id"):
            return [("id", payload["id"])]
        keys = [("student_id", payload.get("student_id"))]
        if "week_start" in payload:
            keys.append(("week_start", payload["week_start"]))
        return keys

    def execute(self):
        self.client.calls.append((self.op, self.table, tuple(self.filters)))
        rows = self.client.tables.setdefault(self.table, [])
        hit = [row for row in rows if self._match(row)]

        if self.op == "select":
            return FakeResponse([dict(row) for row in hit])
        if self.op == "delete":
            self.client.tables[self.table] = [row for row in rows if not self._match(row)]
            return FakeResponse([dict(row) for row in hit])
        if self.op in ("upsert", "insert"):
            key = self._key(self.payload)
            for row in self.client.tables[self.table]:
                if all(row.get(k) == v for k, v in key):
                    row.update(self.payload)
                    return FakeResponse([dict(row)])
            self.client.tables[self.table].append(dict(self.payload))
            return FakeResponse([dict(self.payload)])
        if self.op == "update":
            for row in hit:
                row.update(self.payload or {})
            return FakeResponse(hit)
        raise AssertionError(f"알 수 없는 op: {self.op}")


class FakeClient:
    def __init__(self):
        self.tables: dict[str, list[dict]] = {}
        self.calls: list[tuple] = []

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(self, name)

    def seed(self, table: str, rows: list[dict]) -> None:
        self.tables.setdefault(table, []).extend(rows)


STUDENT = {"id": "s1", "name": "홍길동", "school": "횡성고", "grade": "고1", "class_no": "1-3",
           "phone4": "1234", "schedule": {}, "active": True, "note": "",
           "created_at": "2026-12-01T09:00:00"}
OTHER = {"id": "s2", "name": "김인재", "school": "횡성여고", "grade": "고2", "class_no": "2-1",
         "phone4": "5678", "schedule": {}, "active": True, "note": "",
         "created_at": "2026-12-01T09:00:00"}


@pytest.fixture()
def client(monkeypatch):
    fake = FakeClient()
    module = types.ModuleType("supabase")
    module.create_client = lambda url, key: fake
    monkeypatch.setitem(sys.modules, "supabase", module)
    return fake


@pytest.fixture()
def sb_store(client):
    store = Store(url="https://example.supabase.co", key="anon-key")
    assert store.mode == "Supabase"
    client.seed("study_students", [dict(STUDENT), dict(OTHER)])
    client.seed("study_bottles", [
        {"id": "b1", "student_id": "s1", "subject": "math", "textbook": "마플", "unit": "문항",
         "total": 600, "created_at": "2026-12-01", "archived": False,
         "paused_until": None, "completed_at": None},
        {"id": "b2", "student_id": "s2", "subject": "english", "textbook": "EBS", "unit": "지문",
         "total": 60, "created_at": "2026-12-01", "archived": False,
         "paused_until": None, "completed_at": None},
    ])
    client.seed("study_bottle_logs", [
        {"id": "l1", "student_id": "s1", "bottle_id": "b1", "date": "2026-12-09", "amount": 40},
        {"id": "l2", "student_id": "s2", "bottle_id": "b2", "date": "2026-12-09", "amount": 5},
    ])
    client.seed("study_week_plans", [
        {"id": "p1", "student_id": "s1", "week_start": "2026-12-07", "plan": {}},
        {"id": "p2", "student_id": "s2", "week_start": "2026-12-07", "plan": {}},
    ])
    client.seed("study_day_sessions", [
        {"id": "d1", "student_id": "s1", "date": "2026-12-10", "started_at": "09:05"},
        {"id": "d2", "student_id": "s2", "date": "2026-12-10", "started_at": "09:00"},
    ])
    client.seed("study_settings", [{"student_id": "s1", "settings": {}},
                                   {"student_id": "s2", "settings": {}}])
    client.seed("study_fixed_schedules", [{"student_id": "s1", "fixed": None}])
    return store


def test_manual_registration_saves_into_study_students(sb_store, client):
    saved = sb_store.add_student({"name": "박산", "school": "횡성고", "grade": "고2",
                                  "class_no": "2-1", "phone4": "7890"})
    assert saved["name"] == "박산" and saved["phone4"] == "7890"
    rows = client.tables["study_students"]
    assert len(rows) == 3
    added = next(row for row in rows if row["name"] == "박산")
    assert added["active"] is True, "수파베이스 active는 boolean으로 넣는다"
    assert added["phone4"] == "7890" and added["schedule"] == {}
    assert any(call[0] == "upsert" and call[1] == "study_students" for call in client.calls)


def test_manual_registration_refuses_duplicate(sb_store, client):
    with pytest.raises(ValueError) as info:
        sb_store.add_student({"name": "홍길동", "school": "횡성고", "phone4": "9999"})
    assert "이미 명부에 있는 학생" in str(info.value)
    assert len(client.tables["study_students"]) == 2


def test_counts_use_study_tables(sb_store):
    assert sb_store.related_counts("s1") == {"bottle_logs": 1, "bottles": 1, "week_plans": 1,
                                             "day_sessions": 1, "fixed_schedules": 1, "settings": 1}


def test_delete_student_clears_child_tables_before_students(sb_store, client):
    result = sb_store.delete_student("s1")
    assert result["student"]["name"] == "홍길동"
    assert result["total"] == 6

    for table in ("study_bottle_logs", "study_bottles", "study_week_plans",
                  "study_day_sessions", "study_settings", "study_fixed_schedules",
                  "study_students"):
        left = [row for row in client.tables.get(table, []) if row.get("student_id") == "s1"]
        assert left == [], f"{table}에 홍길동 행이 남았다"

    order = [call[1] for call in client.calls if call[0] == "delete"]
    assert order[-1] == "study_students", "명부 행은 자식 표를 지운 뒤 마지막에 지운다"
    children = [name for name in order[:-1] if name != "study_day_logs"]
    assert children == ["study_bottle_logs", "study_bottles", "study_week_plans",
                        "study_day_sessions", "study_fixed_schedules", "study_settings"]
    assert order[-2] == "study_settings"
    student_call = [call for call in client.calls if call[0] == "delete"][-1]
    assert student_call[2] == (("eq", "id", "s1"),)

    # 다른 학생은 그대로
    assert [row["name"] for row in client.tables["study_students"]] == ["김인재"]
    assert len(client.tables["study_bottles"]) == 1
    assert len(client.tables["study_bottle_logs"]) == 1


def test_delete_missing_student_in_supabase_mode(sb_store):
    with pytest.raises(ValueError):
        sb_store.delete_student("없는-id")


# ── 2026-12-12 긴급 수정: 날짜 범위를 안 주면 date 조건을 걸지 않는다 ──────────────
# 실서버에서 `_overview` → `_student_data` → `list_bottles` → `list_bottle_logs`가 터졌다.
# 원인은 start/end가 비었을 때 '0000-00-00'·'9999-99-99'를 .gte/.lte로 보낸 것.

def _date_filters(client, table: str) -> list[tuple]:
    return [f for op, name, filters in client.calls if name == table for f in filters
            if f[1] == "date"]


def test_list_bottle_logs_without_range_sends_no_date_bounds(sb_store, client):
    client.calls.clear()
    logs = sb_store.list_bottle_logs("s1")
    assert [row["id"] for row in logs] == ["l1"], "범위를 안 주면 그 학생 기록 전부"
    assert _date_filters(client, "study_bottle_logs") == [], \
        "start/end가 비었으면 .gte/.lte('date', ...)를 걸지 않는다"


def test_list_bottles_works_without_date_range(sb_store, client):
    """실서버 트레이스백의 그 길 — list_bottles가 내부에서 list_bottle_logs를 부른다."""
    client.calls.clear()
    bottles = sb_store.list_bottles("s1")
    assert len(bottles) == 1
    assert bottles[0]["deducted"] == 40 and bottles[0]["remaining"] == 560
    assert bottles[0]["last_deduct"] == "2026-12-09"
    assert _date_filters(client, "study_bottle_logs") == []


def test_list_sessions_without_range_sends_no_date_bounds(sb_store, client):
    client.calls.clear()
    sessions = sb_store.list_sessions("s1")
    assert [row["id"] for row in sessions] == ["d1"]
    assert _date_filters(client, "study_day_sessions") == []


def test_list_bottle_logs_keeps_bounds_when_given(sb_store, client):
    client.calls.clear()
    assert sb_store.list_bottle_logs("s1", "2026-12-01", "2026-12-31")[0]["id"] == "l1"
    assert [(f[0], f[2]) for f in _date_filters(client, "study_bottle_logs")] == \
        [("gte", "2026-12-01"), ("lte", "2026-12-31")]


def test_single_sided_range_only_adds_that_side(sb_store, client):
    client.calls.clear()
    assert sb_store.list_bottle_logs("s1", start="2026-12-01")[0]["id"] == "l1"
    assert [(f[0], f[2]) for f in _date_filters(client, "study_bottle_logs")] == \
        [("gte", "2026-12-01")]

    client.calls.clear()
    assert sb_store.list_sessions("s1", end="2026-12-31")[0]["id"] == "d1"
    assert [(f[0], f[2]) for f in _date_filters(client, "study_day_sessions")] == \
        [("lte", "2026-12-31")]


def test_range_ignores_unparseable_date(sb_store, client):
    """빈 달력 입력('')이 와도 더미 날짜를 만들지 않는다."""
    client.calls.clear()
    assert sb_store.list_bottle_logs("s1", "", "")[0]["id"] == "l1"
    assert _date_filters(client, "study_bottle_logs") == []
    assert sb_store.delete_last_bottle_log("s1", "b1", "") is None, \
        "날짜가 비면 다른 날 기록을 지우지 않고 아무 것도 하지 않는다"


# ── date 열에는 빈 글자 대신 null ─────────────────────────────────────────────

def test_add_bottle_sends_null_for_blank_dates(sb_store, client):
    client.calls.clear()
    bottle = sb_store.add_bottle("s1", "korean", "수능특강", "지문", 10)
    assert bottle["paused_until"] == "" and bottle["completed_at"] == ""
    inserted = next(row for row in client.tables["study_bottles"] if row["id"] == bottle["id"])
    assert inserted["paused_until"] is None, "date 열에는 빈 글자가 아니라 null"
    assert inserted["completed_at"] is None
    assert inserted["archived"] is False


def test_clear_pause_sends_null_not_blank(sb_store, client):
    assert sb_store.pause_bottle("b1", "2026-12-13")["paused_until"] == "2026-12-13"
    cleared = sb_store.clear_pause("b1")
    assert cleared["paused_until"] == ""
    row = next(row for row in client.tables["study_bottles"] if row["id"] == "b1")
    assert row["paused_until"] is None


def test_completion_date_written_as_iso_and_cleared_as_null(sb_store, client):
    sb_store.add_bottle_log("s1", "b1", "2026-12-11", 560)   # 600 중 560+40 → 잔량 0
    row = next(row for row in client.tables["study_bottles"] if row["id"] == "b1")
    assert row["completed_at"] == "2026-12-11"
    sb_store.update_bottle("b1", total=700)                    # 다시 채우면 트로피에서 내려간다
    assert sb_store.get_bottle("b1")["completed_at"] == ""
    assert next(r for r in client.tables["study_bottles"] if r["id"] == "b1")["completed_at"] is None


# ── 설명회 참석 신청(v3.4) — 같은 study_students 표를 빌려 쓰되 학생 조회에서는 빠진다 ──────

def test_seminar_application_saved_hidden_in_study_students(sb_store, client):
    saved = sb_store.add_seminar_application("고1 목 6시", "박학부모", "학부모 동반")
    assert saved["id"].startswith("seminar_")
    row = next(r for r in client.tables["study_students"] if r["id"] == saved["id"])
    assert row["class_no"] == "__seminar_202612__" and row["active"] is False
    assert row["grade"] == "고1 목 6시" and row["name"] == "박학부모" and row["note"] == "학부모 동반"
    assert row["created_at"].endswith("+09:00"), "신청시각은 한국 시각 오프셋으로 남긴다"
    assert row["schedule"] == {} and row["phone4"] == ""
    assert any(call[0] == "insert" and call[1] == "study_students" for call in client.calls)


def test_seminar_rows_excluded_from_student_queries_in_supabase(sb_store, client):
    app = sb_store.add_seminar_application("고1 목 6시", "홍길동")
    assert [s["name"] for s in sb_store.list_students(active_only=False)] == ["홍길동", "김인재"]
    assert [s["name"] for s in sb_store.list_students(active_only=True)] == ["홍길동", "김인재"]
    assert sb_store.get_student(app["id"]) is None
    assert sb_store.find_student_candidates("홍길동", "") == []
    assert sb_store.find_student_candidates("홍길동", "1234")[0]["id"] == "s1"
    with pytest.raises(ValueError):
        sb_store.delete_student(app["id"])          # 9 to 10 학생 삭제 함수로는 못 지운다
    assert any(r["id"] == app["id"] for r in client.tables["study_students"])


def test_seminar_delete_and_clear_in_supabase(sb_store, client):
    first = sb_store.add_seminar_application("고1 목 6시", "가먼저")
    second = sb_store.add_seminar_application("고2 목 7시30분", "나둘째")
    assert len(sb_store.list_seminar_applications()) == 2
    assert [a["name"] for a in sb_store.list_seminar_applications("고2 목 7시30분")] == ["나둘째"]
    sb_store.delete_seminar_application(first["id"])
    assert [a["id"] for a in sb_store.list_seminar_applications()] == [second["id"]]
    with pytest.raises(ValueError):
        sb_store.delete_seminar_application("s1")   # 9 to 10 학생은 못 지운다
    assert sb_store.clear_seminar_applications() == 1
    assert sb_store.list_seminar_applications() == []
    assert [s["name"] for s in sb_store.list_students(active_only=False)] == ["홍길동", "김인재"]
    assert [r["id"] for r in client.tables["study_students"]] == ["s1", "s2"]
    assert len(client.tables["study_bottles"]) == 2 and len(client.tables["study_bottle_logs"]) == 2
