"""앱 화면 스모크 — Streamlit AppTest로 학생·원장님 화면을 실제로 실행한다.

HTML은 판정하지 않고, 예외 없이 그려지는지 + 시작/마감·지각·차감·보류가 저장되는지 +
학생 격리 + 원장님 화면이 기록을 바꾸지 않는지(조회 전용)를 확인한다.
시각은 `INJAE_FAKE_NOW`로 넣어 지각 판정을 그대로 시험한다.
"""

from __future__ import annotations

import os
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest

TODAY = date(2026, 12, 14)          # 월요일(자습 09:00~12:00, 13:00~14:00)


@pytest.fixture()
def app_env(tmp_path, monkeypatch):
    data_dir = tmp_path / "appdata"
    monkeypatch.setenv("INJAE_DATA_DIR", str(data_dir))
    monkeypatch.setenv("APP_PASSWORD", "2580")
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-14T08:50:00")
    sys.path.insert(0, str(ROOT))
    import plan_service as ps
    import timetable as tt
    from storage import Store

    store = Store(data_dir=str(data_dir))
    store.upsert_students([
        {"name": "홍길동", "school": "횡성고", "grade": "고1", "class_no": "1-3", "phone4": "1234"},
        {"name": "김인재", "school": "횡성여고", "grade": "고2", "class_no": "2-1", "phone4": "5678"},
    ])
    student = store.find_student("홍길동", "1234")
    other = store.find_student("김인재", "5678")

    plan = tt.set_hours(ps.default_plan(), TODAY, "1", "math", "마플 수1")
    plan = tt.set_hours(plan, TODAY, "2", "english", "워드마스터")
    plan = tt.pin(plan, TODAY)
    store.save_plan(student["id"], TODAY, plan)

    math = store.add_bottle(student["id"], "math", "마플 수1", "문항", 600)
    english = store.add_bottle(student["id"], "english", "워드마스터", "단어", 400)
    store.add_bottle_log(student["id"], english["id"], "2026-12-11", 20, "마감 정산")
    store.add_bottle(other["id"], "english", "EBS 리딩", "지문", 60)
    return {"store": store, "student": student, "other": other, "math": math,
            "english": english, "dir": str(data_dir)}


def _app():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.run()
    return at


def _login(at, name="홍길동", last4="1234"):
    at.text_input(key="login_name").set_value(name)
    at.text_input(key="login_last4").set_value(last4)
    at.button(key="login_submit").click()
    at.run()
    return at


def _texts(at) -> str:
    return " ".join(m.value or "" for m in at.markdown)


def test_login_screen_renders(app_env):
    at = _app()
    assert not at.exception
    assert at.text_input(key="login_name")
    assert at.text_input(key="login_last4")
    assert at.button(key="login_submit")
    assert "study_student_id" not in at.session_state
    assert "9 to 10" in _texts(at)


def test_wrong_last4_is_rejected(app_env):
    at = _login(_app(), last4="0000")
    assert not at.exception
    assert "study_student_id" not in at.session_state
    assert any("찾지 못했습니다" in (e.value or "") for e in at.error)


def test_student_screen_shows_tabs_timetable_and_textbook_bottles(app_env):
    at = _login(_app())
    assert not at.exception
    assert at.session_state["study_student_id"] == app_env["student"]["id"]
    labels = [t.label for t in at.tabs]
    for name in ["오늘 시작과 마감", "자기주도 학습플랜 작성", "정규 시간표", "교재 병"]:
        assert name in labels
    # 중복되던 탭(주간 학습플랜·주간 30분 플랜·월간 플래너)은 사라졌다
    for old in ["주간 학습플랜", "주간 30분 플랜", "월간 플래너"]:
        assert old not in labels
    texts = _texts(at)
    assert "오늘의 학습량" in texts
    assert at.radio(key="study_plan_view").options == ["일단위", "주단위"]
    assert "특강 국영수" in texts and "정규수업" in texts and "의무" in texts
    assert "09:00" in texts and "22:50" in texts
    assert "자율학습" in texts
    assert "마플 수1" in texts and "워드마스터" in texts
    # 다른 학생 교재는 보이지 않는다
    assert "EBS 리딩" not in texts


def test_start_on_time_has_no_late_notice(monkeypatch, app_env):
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-14T08:50:00")
    at = _login(_app())
    at.button(key="today_start").click().run()
    assert not at.exception
    session = app_env["store"].get_session(app_env["student"]["id"], TODAY)
    assert session["started_at"] == "08:50"
    assert session["start_late"] is False
    texts = _texts(at)
    assert "제시간에 시작했습니다" in texts
    assert "늦었습니다 (지각)" not in texts


def test_start_late_shows_late_notice(monkeypatch, app_env):
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-14T09:18:00")
    at = _login(_app())
    at.button(key="today_start").click().run()
    assert not at.exception
    session = app_env["store"].get_session(app_env["student"]["id"], TODAY)
    assert session["start_late"] is True
    assert session["start_late_min"] == 18
    texts = _texts(at)
    assert "늦었습니다 (지각)" in texts and "18분 늦음" in texts


def test_close_deducts_bottle_and_records_session(monkeypatch, app_env):
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-14T22:30:00")
    at = _login(_app())
    at.button(key="today_start").click().run()
    keys = [n.key for n in at.number_input if n.key and n.key.startswith("close_amt_")]
    assert keys
    at.number_input(key=f"close_amt_{app_env['math']['id']}").set_value(40)
    at.button(key="FormSubmitter:close_day_form-■ 오늘 마감하고 차감 정산").click().run()
    assert not at.exception
    session = app_env["store"].get_session(app_env["student"]["id"], TODAY)
    assert session["closed_at"] == "22:30"
    assert session["close_late"] is False
    assert session["close_pct"] == 80
    logs = app_env["store"].list_bottle_logs(app_env["student"]["id"], TODAY, TODAY)
    assert [(row["bottle_id"], row["amount"]) for row in logs] == [(app_env["math"]["id"], 40)]
    rows = {b["id"]: b for b in app_env["store"].list_bottles(app_env["student"]["id"])}
    assert rows[app_env["math"]["id"]]["remaining"] == 560
    assert "오늘 마감을 마쳤습니다" in _texts(at)


def test_close_late_shows_late_notice(monkeypatch, app_env):
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-14T23:10:00")
    at = _login(_app())
    keys = [n.key for n in at.number_input if n.key and n.key.startswith("close_amt_")]
    at.number_input(key=keys[0]).set_value(10)
    at.button(key="FormSubmitter:close_day_form-■ 오늘 마감하고 차감 정산").click().run()
    assert not at.exception
    session = app_env["store"].get_session(app_env["student"]["id"], TODAY)
    assert session["close_late"] is True and session["close_late_min"] == 20
    texts = _texts(at)
    assert "늦었습니다 (마감 지각)" in texts and "20분 늦음" in texts


def test_pause_button_sets_2_to_5_day_pause(app_env):
    at = _login(_app())
    at.button(key=f"pause_{app_env['math']['id']}").click().run()
    assert not at.exception
    bottle = app_env["store"].get_bottle(app_env["math"]["id"])
    # 기본 3일 → 오늘(12/14)부터 12/16까지
    assert bottle["paused_until"] == "2026-12-16"
    assert "보류 중 (D-" in _texts(at)
    at.button(key=f"unpause_{app_env['math']['id']}").click().run()
    assert app_env["store"].get_bottle(app_env["math"]["id"])["paused_until"] == ""


def test_slot_add_persists_30_minute_block(app_env):
    at = _login(_app())
    at.selectbox(key="today_slot_start").set_value("09:00")
    at.selectbox(key="today_slot_end").set_value("09:30")
    at.selectbox(key="today_slot_subject").set_value("math")
    at.text_input(key="today_slot_book").set_value("마플 수1")
    at.text_input(key="today_slot_goal").set_value("10문항")
    at.button(key="FormSubmitter:today_slot_add-30분 플랜에 추가").click().run()
    assert not at.exception
    import planner

    plan = app_env["store"].get_plan_full(app_env["student"]["id"], "2026-12-14")
    assert planner.day_blocks(plan, TODAY) == [{"start": "09:00", "end": "09:30",
                                                "subject": "math", "textbook": "마플 수1",
                                                "goal": "10문항"}]


def test_timetable_tab_holiday_and_fixed_info(app_env):
    at = _login(_app())
    assert not at.exception
    texts = _texts(at)
    assert "2027-02-28" in texts
    assert "📌 고정되어 있습니다" in texts or "고정되어 있습니다" in texts
    # 성탄절이 낀 주로 이동 → 휴관 표시, 무한 리런 없이 한 번에 끝난다
    at.selectbox(key="tt_week_week_select").set_value(date(2026, 12, 21))
    at.run()
    assert not at.exception
    texts = _texts(at)
    assert "성탄절" in texts and "휴관" in texts


def test_plan_view_switch_day_and_week(app_env):
    at = _login(_app())
    assert at.radio(key="study_plan_view").options == ["일단위", "주단위"]
    assert at.radio(key="study_plan_view").value == "일단위"
    assert "오늘 계획 <b>" in _texts(at)      # 일단위 = 오늘 계획 카드
    at.radio(key="study_plan_view").set_value("주단위").run()
    assert not at.exception
    assert at.radio(key="study_plan_view").value == "주단위"
    assert "오늘 계획 <b>" not in _texts(at)   # 주단위 = 오늘 카드 대신 주간표


def test_admin_gate_and_read_only(monkeypatch, app_env):
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-14T09:30:00")
    before_logs = len(app_env["store"].list_bottle_logs(app_env["student"]["id"]))
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.query_params["mode"] = "admin"
    at.run()
    assert not at.exception
    assert "원장님" in _texts(at)

    at.text_input(key="study_admin_pw").set_value("0000")
    at.button(key="FormSubmitter:study_admin_gate-🔐 관리자 화면 열기").click().run()
    assert not at.session_state.get("study_admin_ok")

    at.text_input(key="study_admin_pw").set_value("2580")
    at.button(key="FormSubmitter:study_admin_gate-🔐 관리자 화면 열기").click().run()
    assert at.session_state["study_admin_ok"] is True
    assert not at.exception
    assert "조회 전용" in _texts(at)
    frames = at.dataframe
    assert frames and "홍길동" in str(frames[0].value) and "김인재" in str(frames[0].value)
    # 조회만 했으므로 기록·계획이 변하지 않았다
    assert len(app_env["store"].list_bottle_logs(app_env["student"]["id"])) == before_logs
    plan = app_env["store"].get_plan(app_env["student"]["id"], "2026-12-14")
    assert plan["timetable"]["week"]["mon"]["1"]["subject"] == "math"


def test_admin_sees_lateness_and_warnings(monkeypatch, app_env):
    store = app_env["store"]
    student = app_env["student"]
    store.save_session(student["id"], TODAY, started_at="09:15", start_deadline="09:00",
                       start_late=True, start_late_min=15)
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-14T10:00:00")
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.query_params["mode"] = "admin"
    at.run()
    at.text_input(key="study_admin_pw").set_value("2580")
    at.button(key="FormSubmitter:study_admin_gate-🔐 관리자 화면 열기").click().run()
    assert not at.exception
    assert any(metric.label == "오늘 지각" for metric in at.metric)
    table = str(at.dataframe[0].value)
    assert "미실행 경고" in table and "홍길동" in table


# ── 명부 수기 등록 · 개별 삭제(원장님 화면) ──────────────────────────
def _admin(at, password="2580"):
    at.query_params["mode"] = "admin"
    at.run()
    at.text_input(key="study_admin_pw").set_value(password)
    at.button(key="FormSubmitter:study_admin_gate-🔐 관리자 화면 열기").click().run()
    return at


def _button(at, needle):
    found = [b for b in at.button if needle in (b.label or "")]
    assert found, f"'{needle}' 버튼이 없다"
    return found[0]


def test_admin_manual_add_registers_student(monkeypatch, app_env):
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-14T09:30:00")
    at = _admin(AppTest.from_file(str(ROOT / "app.py"), default_timeout=60))
    at.text_input(key="manual_name_0").set_value("박산")
    at.text_input(key="manual_school_0").set_value("횡성고등학교")
    at.text_input(key="manual_grade_0").set_value("고2")
    at.text_input(key="manual_class_0").set_value("2-1")
    at.text_input(key="manual_phone4_0").set_value("3456")
    _button(at, "명부에 등록").click().run()
    assert not at.exception
    saved = app_env["store"].find_student("박산", "3456")
    assert saved and saved["grade"] == "고2" and saved["school"] == "횡성고등학교"
    assert any("수기 등록 완료" in (s.value or "") for s in at.success), "등록 완료 안내가 보인다"
    assert at.text_input(key="manual_name_1").value == "", "등록 뒤 입력칸이 비워진다"


def test_admin_manual_add_reports_duplicate_and_last4_error(monkeypatch, app_env):
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-14T09:30:00")
    at = _admin(AppTest.from_file(str(ROOT / "app.py"), default_timeout=60))
    at.text_input(key="manual_name_0").set_value("홍길동")
    at.text_input(key="manual_school_0").set_value("횡성고")
    at.text_input(key="manual_phone4_0").set_value("9999")
    _button(at, "명부에 등록").click().run()
    assert not at.exception
    assert any("이미 명부에 있는 학생" in (e.value or "") for e in at.error)
    assert len(app_env["store"].list_students(active_only=False)) == 2

    at.text_input(key="manual_name_0").set_value("새학생")
    at.text_input(key="manual_school_0").set_value("")
    at.text_input(key="manual_phone4_0").set_value("010-1234-5678")
    _button(at, "명부에 등록").click().run()
    assert not at.exception
    assert any("뒤 4자리만" in (e.value or "") for e in at.error)
    assert len(app_env["store"].list_students(active_only=False)) == 2


def test_admin_delete_student_needs_two_steps(monkeypatch, app_env):
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-14T09:30:00")
    at = _admin(AppTest.from_file(str(ROOT / "app.py"), default_timeout=60))
    target = app_env["other"]
    at.selectbox(key="roster_delete_pick_0").set_value(target["id"])
    at.run()
    assert _button(at, "삭제 확인").disabled is True, "동의 체크 전에는 지울 수 없다"
    assert app_env["store"].get_student(target["id"]) is not None

    at.checkbox(key="roster_delete_confirm_0").check().run()
    _button(at, "삭제 확인").click().run()
    assert not at.exception
    store = app_env["store"]
    assert store.get_student(target["id"]) is None
    assert store.list_bottles(target["id"], include_archived=True) == []
    assert any("지웠습니다" in (s.value or "") for s in at.success)
    assert at.selectbox(key="roster_delete_pick_1"), "삭제 뒤 선택칸이 새로 그려진다"
