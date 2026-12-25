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


# --- 🟡② 관리자 암호 fail-closed + 🟠③ 본인확인 시도 제한 --------------------

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_authenticate_locks_name_after_five_failures(store):
    store.upsert_students([{"name": "홍길동", "school": "횡성고", "grade": "고1", "phone4": "1234"}])
    for _ in range(gate.LOGIN_LOCK_MAX_FAILS - 1):
        student, message = gate.authenticate(store, "홍길동", "0000")
        assert student is None and message == gate.LOGIN_MESSAGES["not_found"]

    # 5회째 실패(이름 앞뒤 공백이 달라도 같은 이름으로 센다)에서 잠긴다.
    student, message = gate.authenticate(store, " 홍길동 ", "0000")
    assert student is None and "일시적으로 잠겼습니다" in message
    assert gate.login_lock_remaining_seconds("홍길동") > 0

    # 잠금 중에는 맞는 번호여도 인증을 거부한다.
    student, message = gate.authenticate(store, "홍길동", "1234")
    assert student is None and "일시적으로 잠겼습니다" in message


def test_authenticate_success_resets_failure_count(store):
    store.upsert_students([{"name": "홍길동", "school": "횡성고", "grade": "고1", "phone4": "1234"}])
    for _ in range(gate.LOGIN_LOCK_MAX_FAILS - 1):
        gate.authenticate(store, "홍길동", "0000")
    assert gate.login_lock_remaining_seconds("홍길동") == 0

    student, message = gate.authenticate(store, "홍길동", "1234")
    assert student is not None and message == ""
    assert gate.login_lock_remaining_seconds("홍길동") == 0

    # 성공 뒤에는 실패 횟수가 0부터 다시 센다.
    student, message = gate.authenticate(store, "홍길동", "0000")
    assert student is None and message == gate.LOGIN_MESSAGES["not_found"]


def test_other_name_is_not_locked_by_one_students_failures(store):
    store.upsert_students([
        {"name": "홍길동", "school": "횡성고", "grade": "고1", "phone4": "1234"},
        {"name": "김인재", "school": "횡성여고", "grade": "고2", "phone4": "5678"},
    ])
    for _ in range(gate.LOGIN_LOCK_MAX_FAILS):
        gate.authenticate(store, "홍길동", "0000")
    assert gate.login_lock_remaining_seconds("홍길동") > 0
    assert gate.login_lock_remaining_seconds("김인재") == 0
    student, message = gate.authenticate(store, "김인재", "5678")
    assert student is not None and message == ""


def _app_test(monkeypatch, tmp_path, app_password):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("INJAE_DATA_DIR", str(tmp_path / "appdata"))
    if app_password is None:
        monkeypatch.delenv("APP_PASSWORD", raising=False)
    else:
        monkeypatch.setenv("APP_PASSWORD", app_password)
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)


def test_admin_mode_without_password_is_fail_closed(monkeypatch, tmp_path):
    at = _app_test(monkeypatch, tmp_path, None)
    at.query_params["mode"] = "admin"
    at.run()
    assert not at.exception
    assert any(gate.ADMIN_PASSWORD_MISSING_ERROR in (e.value or "") for e in at.error)
    assert at.session_state.get(gate.ADMIN_OK_KEY) is not True
    assert "study_admin_pw" not in [w.key for w in at.text_input], "암호가 없으면 관리자 화면 입력칸도 열지 않는다"


def test_admin_expander_with_blank_password_is_fail_closed(monkeypatch, tmp_path):
    at = _app_test(monkeypatch, tmp_path, "   ")
    at.run()
    assert not at.exception
    assert any(gate.ADMIN_PASSWORD_MISSING_ERROR in (e.value or "") for e in at.error)
    assert "study_admin_no_pw" not in [b.key for b in at.button], "암호 없이 여는 버튼이 없어야 한다"
    assert at.session_state.get(gate.ADMIN_OK_KEY) is not True


def test_admin_mode_with_password_still_works(monkeypatch, tmp_path):
    at = _app_test(monkeypatch, tmp_path, "2580")
    at.query_params["mode"] = "admin"
    at.run()
    assert not at.exception
    assert "study_admin_pw" in [w.key for w in at.text_input], "암호가 설정돼 있으면 관리자 암호 입력창이 뜬다"


def test_student_login_screen_shows_lock_message_after_five_failures(monkeypatch, tmp_path):
    from storage import Store

    monkeypatch.setenv("INJAE_DATA_DIR", str(tmp_path / "appdata"))
    attr = _app_test(monkeypatch, tmp_path, "2580")
    store = Store(data_dir=str(tmp_path / "appdata"))
    store.upsert_students([{"name": "홍길동", "school": "횡성고", "grade": "고1", "phone4": "1234"}])

    attr.run()
    for attempt in range(1, gate.LOGIN_LOCK_MAX_FAILS + 1):
        attr.text_input(key="login_name").set_value("홍길동")
        attr.text_input(key="login_last4").set_value("0000")
        attr.button(key="login_submit").click()
        attr.run()
        assert not attr.exception
    assert any("일시적으로 잠겼습니다" in (e.value or "") for e in attr.error)

    attr.text_input(key="login_name").set_value("홍길동")
    attr.text_input(key="login_last4").set_value("1234")
    attr.button(key="login_submit").click()
    attr.run()
    assert "study_student_id" not in attr.session_state, "잠금 중에는 맞는 번호여도 들어가지 못한다"
    assert any("일시적으로 잠겼습니다" in (e.value or "") for e in attr.error)
