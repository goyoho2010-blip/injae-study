"""진입 분기·본인확인·관리자 암호."""

from __future__ import annotations

import access_gate as gate
from phone_utils import last4_matches, normalize_last4, normalize_name


def test_password_matching_variants():
    assert gate.password_matches("1234", "1234")
    assert gate.password_matches(1234, "1234")
    assert gate.password_matches(" 1234 ", "1234")
    assert not gate.password_matches("1234", "12345")
    assert not gate.password_matches("", "")       # 암호 미설정은 통과로 치지 않는다
    assert not gate.password_matches(None, "1234")


def test_route_decision():
    assert gate.decide_route("student", False) == gate.ROUTE_STUDENT
    assert gate.decide_route("student", True) == gate.ROUTE_STUDENT, "학생 링크는 관리자 화면을 열지 않는다"
    assert gate.decide_route("admin", False) == gate.ROUTE_ADMIN
    assert gate.decide_route(None, True) == gate.ROUTE_ADMIN
    assert gate.decide_route(None, False) == gate.ROUTE_STUDENT_FIRST
    assert gate.decide_route(" STUDENT ", False) == gate.ROUTE_STUDENT
    # 설명회 신청은 로그인 없이, 관리자 상태여도 학생 신청 화면이다
    assert gate.decide_route("seminar", False) == gate.ROUTE_SEMINAR
    assert gate.decide_route("seminar", True) == gate.ROUTE_SEMINAR
    assert gate.decide_route("seminar_admin", False) == gate.ROUTE_SEMINAR_ADMIN
    assert gate.decide_route(" SEMINAR_ADMIN ", True) == gate.ROUTE_SEMINAR_ADMIN


def test_authenticate_paths(store):
    store.upsert_students([{"name": "홍길동", "school": "횡성고", "grade": "고1", "phone4": "1234"}])

    student, message = gate.authenticate(store, "홍길동", "1234")
    assert student and student["name"] == "홍길동" and message == ""

    student, message = gate.authenticate(store, "홍길동", "0000")
    assert student is None and message == gate.LOGIN_MESSAGES["not_found"]

    student, message = gate.authenticate(store, "", "")
    assert student is None and message == gate.LOGIN_MESSAGES["empty"]

    store.upsert_students([{"name": "김민수", "school": "A고", "phone4": "1111"},
                           {"name": "김민수", "school": "B고", "phone4": "1111"}])
    student, message = gate.authenticate(store, "김민수", "1111")
    assert student is None and message == gate.LOGIN_MESSAGES["duplicate"]


def test_authenticate_accepts_full_phone_input(store):
    store.upsert_students([{"name": "홍길동", "school": "횡성고", "phone4": "1234"}])
    student, _ = gate.authenticate(store, "홍길동", "010-1234-1234")
    assert student is not None


def test_phone_helpers():
    assert normalize_last4("010-1234-5678") == "5678"
    assert normalize_last4("5678") == "5678"
    assert normalize_last4(None) == ""
    assert last4_matches("5678", "5678")
    assert not last4_matches("", "5678")
    assert normalize_name(" 홍 길 동 ") == "홍길동"
