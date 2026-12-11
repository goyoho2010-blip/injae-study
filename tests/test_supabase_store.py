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
        self.filters.append(("gte", column, value))
        return self

    def lte(self, column: str, value):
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
        return self

    def upsert(self, payload, on_conflict=None):
        self.op, self.payload = "upsert", dict(payload)
        return self

    def insert(self, payload):
        self.op, self.payload = "insert", dict(payload)
        return self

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
         "total": 600, "created_at": "2026-12-01"},
        {"id": "b2", "student_id": "s2", "subject": "english", "textbook": "EBS", "unit": "지문",
         "total": 60, "created_at": "2026-12-01"},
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
