"""테스트 공통 설정 — 앱 폴더를 import 경로에 넣고 임시 SQLite 저장소를 만든다."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TODAY = date(2026, 12, 11)      # 금요일(이번 주 월요일 2026-12-07)
WEEK = "2026-12-07"


@pytest.fixture(autouse=True)
def _reset_login_failures():
    """서버 프로세스 공용 본인확인 실패 기록이 테스트 사이에 남지 않게 비운다."""
    import access_gate

    access_gate.reset_all_login_failures()
    yield
    access_gate.reset_all_login_failures()


@pytest.fixture()
def store(tmp_path):
    from storage import Store

    return Store(data_dir=str(tmp_path / "data"))


@pytest.fixture()
def two_students(store):
    store.upsert_students([
        {"name": "홍길동", "school": "횡성고", "grade": "고1", "class_no": "1-3", "phone4": "1234"},
        {"name": "김인재", "school": "횡성여고", "grade": "고2", "class_no": "2-1", "phone4": "5678"},
    ])
    students = {s["name"]: s for s in store.list_students(active_only=False)}
    return students["홍길동"], students["김인재"]


@pytest.fixture()
def student_with_bottles(store, two_students):
    """홍길동: 마플(600) · 워드마스터(400) 병과 어제까지의 차감 기록."""
    student, _ = two_students
    math = store.add_bottle(student["id"], "math", "마플 수1", "문항", 600)
    english = store.add_bottle(student["id"], "english", "워드마스터", "단어", 400)
    store.add_bottle_log(student["id"], math["id"], "2026-12-08", 40, "마감 정산")
    store.add_bottle_log(student["id"], math["id"], "2026-12-09", 35, "마감 정산")
    return {"student": student, "math": math, "english": english}
