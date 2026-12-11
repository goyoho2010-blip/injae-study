"""학습효율 3대 기능 — 🏆 완독 트로피 선반 · 📝 마감 1줄 메모 · 🔥 연속 정시 스트릭.

순수 함수(bottles) · 저장소(storage) · 화면(Streamlit AppTest) 세 층에서 확인한다.
"""

from __future__ import annotations

import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

import bottle as btl
import bottles as bt
import calendar_kr
import render_html as rh

ROOT = Path(__file__).resolve().parents[1]

TODAY = date(2026, 12, 11)      # 금요일(이번 주 월요일 2026-12-07)
WEEK = date(2026, 12, 7)


def _row(day, **kwargs) -> dict:
    """저장소가 돌려주는 하루 세션 모양."""
    base = {"date": day.isoformat() if hasattr(day, "isoformat") else str(day),
            "started_at": "08:50", "start_late": False, "start_late_min": 0,
            "closed_at": "22:40", "close_late": False, "close_late_min": 0,
            "close_pct": 85, "close_memo": ""}
    base.update(kwargs)
    return base


def _week_rows(start: date = WEEK, count: int = 5, **kwargs) -> list[dict]:
    return [_row(start + timedelta(days=i), **kwargs) for i in range(count)]


# ── 🔥 연속 정시 스트릭 ───────────────────────────────────────────────
def test_streak_counts_consecutive_on_time_days():
    info = bt.streak(_week_rows(), TODAY, closed=calendar_kr.is_closed)
    assert info["days"] == 5
    assert info["today_counted"] is True
    assert info["label"] == "🔥 5일 연속 정시"
    assert info["last_date"] == "2026-12-11"


def test_streak_keeps_prior_record_before_today_closes():
    info = bt.streak(_week_rows(count=4), TODAY, closed=calendar_kr.is_closed)   # 월~목만
    assert info["days"] == 4, "오늘 진행 전에는 직전 학습일까지의 기록을 유지한다"
    assert info["today_counted"] is False
    assert info["today_state"] == "before_start"


def test_streak_counts_today_after_on_time_close():
    sessions = _week_rows(count=4)
    before = bt.streak(sessions, TODAY, closed=calendar_kr.is_closed)
    after = bt.streak(sessions + [_row(TODAY)], TODAY, closed=calendar_kr.is_closed)
    assert after["days"] == before["days"] + 1
    assert after["today_state"] == "counted"


def test_streak_skips_sunday_and_holidays():
    # 12/23(화)·24(수)·25(성탄절)·26(금)·27(일) → 성탄절과 일요일을 빼고 3일
    sessions = [_row(date(2026, 12, 23)), _row(date(2026, 12, 24)), _row(date(2026, 12, 26))]
    info = bt.streak(sessions, date(2026, 12, 26), closed=calendar_kr.is_closed)
    assert info["days"] == 3
    # 12/28(월) 아침, 12/27(일)은 건너뛴다
    monday = bt.streak(sessions, date(2026, 12, 28), closed=calendar_kr.is_closed)
    assert monday["days"] == 3


def test_streak_skips_saturday_without_record_but_counts_it_when_recorded():
    week = _week_rows()
    next_monday = bt.streak(week, date(2026, 12, 14), closed=calendar_kr.is_closed)
    assert next_monday["days"] == 5, "토요일(선택 자습·모의) 기록이 없어도 끊지 않는다"
    with_saturday = bt.streak(week + [_row(date(2026, 12, 12))], date(2026, 12, 12),
                              closed=calendar_kr.is_closed)
    assert with_saturday["days"] == 6, "토요일에 정시 기록이 있으면 하루 더 센다"


def test_streak_resets_when_today_start_is_late():
    sessions = _week_rows(count=4) + [
        _row(TODAY, started_at="09:20", start_late=True, start_late_min=20)]
    info = bt.streak(sessions, TODAY, closed=calendar_kr.is_closed)
    assert info["days"] == 0
    assert info["today_state"] == "late"
    assert "지각" in info["detail"]


def test_streak_breaks_on_late_close_of_a_past_day():
    sessions = _week_rows(count=4) + [
        _row(TODAY, closed_at="23:05", close_late=True, close_late_min=15)]
    assert bt.streak(sessions, TODAY, closed=calendar_kr.is_closed)["days"] == 0

    past = [_row(date(2026, 12, 8)),
            _row(date(2026, 12, 9), closed_at="23:10", close_late=True, close_late_min=20),
            _row(date(2026, 12, 10)), _row(TODAY)]
    assert bt.streak(past, TODAY, closed=calendar_kr.is_closed)["days"] == 2


def test_streak_breaks_on_weekday_without_record():
    sessions = [_row(date(2026, 12, 7)), _row(date(2026, 12, 9)), _row(date(2026, 12, 10)),
                _row(TODAY)]      # 12/8(화) 기록 없음
    info = bt.streak(sessions, TODAY, closed=calendar_kr.is_closed)
    assert info["days"] == 3, "월~금 기록이 비면 그 앞에서 끊긴다"


def test_streak_zero_case_label():
    assert bt.streak([], TODAY, closed=calendar_kr.is_closed)["days"] == 0
    assert bt.streak_label({"days": 0}) == "🔥 연속 정시 0일"


# ── 📝 마감 1줄 메모 ─────────────────────────────────────────────────
def test_review_memo_shows_latest_memo_as_yesterday():
    sessions = [_row(date(2026, 12, 9), close_memo="옛 메모"),
                _row(date(2026, 12, 10), close_memo="수1 지수법칙 계산 실수")]
    memo = bt.review_memo(sessions, TODAY, closed=calendar_kr.is_closed)
    assert memo["memo"] == "수1 지수법칙 계산 실수"
    assert memo["kicker"] == "어제 남긴 복습 메모"
    assert memo["date"] == "2026-12-10"


def test_review_memo_survives_weekend_without_saturday():
    sessions = [_row(date(2026, 12, 11), close_memo="금요일 막힌 부분")]
    memo = bt.review_memo(sessions, date(2026, 12, 14), closed=calendar_kr.is_closed)
    assert memo["kicker"] == "어제 남긴 복습 메모", "마지막 출석일이 금요일이면 월요일에 '어제' 메모"


def test_review_memo_labels_older_memo_with_date():
    sessions = [_row(date(2026, 12, 9), close_memo="수요일 메모"),
                _row(date(2026, 12, 11))]
    memo = bt.review_memo(sessions, date(2026, 12, 14), closed=calendar_kr.is_closed)
    assert memo["memo"] == "수요일 메모"
    assert "지난 12월 9일" in memo["kicker"]


def test_review_memo_today_and_none():
    sessions = [_row(TODAY, close_memo="오늘 막힌 미적분 접선")]
    memo = bt.review_memo(sessions, TODAY, closed=calendar_kr.is_closed)
    assert memo["kicker"] == "오늘 남긴 복습 메모" and memo["is_today"] is True
    assert bt.review_memo([_row(TODAY)], TODAY) is None
    assert bt.review_memo([_row(TODAY, close_memo="  ")], TODAY) is None


# ── 🏆 완독 트로피 ───────────────────────────────────────────────────
def test_completed_bottle_is_stamped_and_moved_to_trophy_shelf(store, two_students):
    student, _ = two_students
    book = store.add_bottle(student["id"], "korean", "매3문", "지문", 20)
    store.add_bottle_log(student["id"], book["id"], "2026-12-09", 12)
    assert store.get_bottle(book["id"])["completed_at"] == ""
    assert bt.in_progress(bt.decorate(store.list_bottles(student["id"]), TODAY))

    store.add_bottle_log(student["id"], book["id"], "2026-12-11", 8)
    bottle = store.get_bottle(book["id"])
    assert bottle["completed_at"] == "2026-12-11", "잔량 0이 된 날이 완독일"

    rows = bt.decorate(store.list_bottles(student["id"]), TODAY)
    assert bt.in_progress(rows) == [], "완독한 병은 진행 중 목록에서 빠진다"
    shelf = bt.trophies(rows)
    assert [b["id"] for b in shelf] == [book["id"]]
    assert shelf[0]["total"] == 20 and shelf[0]["completed_at"] == "2026-12-11"


def test_raising_total_brings_bottle_back_to_progress(store, two_students):
    student, _ = two_students
    book = store.add_bottle(student["id"], "english", "워드마스터", "단어", 10)
    store.add_bottle_log(student["id"], book["id"], "2026-12-10", 10)
    assert store.get_bottle(book["id"])["completed_at"] == "2026-12-10"

    store.update_bottle(book["id"], total=30)
    bottle = store.get_bottle(book["id"])
    assert bottle["completed_at"] == "", "다시 채워지면 트로피에서 내려간다"
    rows = bt.decorate(store.list_bottles(student["id"]), TODAY)
    assert [b["id"] for b in bt.in_progress(rows)] == [book["id"]]
    assert bt.trophies(rows) == []


def test_undo_last_deduction_clears_completion(store, two_students):
    student, _ = two_students
    book = store.add_bottle(student["id"], "math", "마플", "문항", 10)
    store.add_bottle_log(student["id"], book["id"], "2026-12-11", 10)
    assert store.get_bottle(book["id"])["completed_at"] == "2026-12-11"
    assert store.delete_last_bottle_log(student["id"], book["id"], "2026-12-11")
    assert store.get_bottle(book["id"])["completed_at"] == ""
    assert bt.trophies(bt.decorate(store.list_bottles(student["id"]), TODAY)) == []


def test_trophy_shelf_html_shows_name_subject_total_and_date():
    item = {"id": "b1", "label": "국어", "subject": "korean", "textbook": "매3문",
            "total": 40, "unit": "지문", "remaining": 0, "completed_at": "2026-12-09",
            "color": "#4f83ff"}
    html = btl.trophy_shelf_html([item])
    assert "매3문" in html and "국어" in html
    assert "총 40지문" in html and "2026.12.09 완독" in html
    assert "완독 1권" in html
    assert "trophy-shelf" in html and "trophy-card" in html
    assert "아직 완독한 교재가 없습니다" in btl.trophy_shelf_html([])


def test_trophy_shelf_escapes_textbook_name():
    html = btl.trophy_shelf_html([{"textbook": "<script>x</script>", "total": 1, "unit": "회",
                                   "label": "수학"}])
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_streak_and_memo_cards_render():
    streak = rh.streak_card_html({"days": 5, "label": "🔥 5일 연속 정시",
                                  "detail": "오늘 시작·마감 모두 정시"})
    assert "🔥 5일 연속 정시" in streak and "streak-card s-on" in streak
    memo = rh.memo_card_html({"kicker": "어제 남긴 복습 메모", "memo": "<b>수1</b> 지수법칙",
                              "date": "2026-12-10"})
    assert "어제 남긴 복습 메모" in memo and "&lt;b&gt;" in memo
    assert "memo-card" in rh.memo_empty_html()
    row = rh.habit_row_html({"days": 3, "label": "🔥 3일 연속 정시"}, None)
    assert "habit-row" in row and "memo-empty" in row and "🔥 3일 연속 정시" in row


# ── 저장소: 마감 1줄 메모 · 예전 DB 마이그레이션 ──────────────────────
def test_close_memo_is_saved_and_listed(store, two_students):
    student, _ = two_students
    store.save_session(student["id"], "2026-12-10", started_at="08:50", start_deadline="09:00",
                       closed_at="22:40", close_deadline="22:50", close_pct=90,
                       close_memo="  수1 지수법칙 계산 실수  ")
    session = store.get_session(student["id"], "2026-12-10")
    assert session["close_memo"] == "수1 지수법칙 계산 실수"
    assert store.list_sessions(student["id"], "2026-12-01", "2026-12-31")[0]["close_memo"] == \
        "수1 지수법칙 계산 실수"
    # 부분 갱신이 메모를 지우지 않는다
    store.save_session(student["id"], "2026-12-10", closed_at="22:45")
    assert store.get_session(student["id"], "2026-12-10")["close_memo"] == "수1 지수법칙 계산 실수"


def test_old_database_gets_completed_at_and_close_memo(tmp_path):
    """v2.0에서 만든 DB(새 칸 없음)를 열어도 저장·조회가 된다."""
    data_dir = tmp_path / "old"
    data_dir.mkdir()
    conn = sqlite3.connect(data_dir / "injae_study.db")
    conn.execute("CREATE TABLE study_bottles(id TEXT PRIMARY KEY, student_id TEXT, subject TEXT,"
                 " textbook TEXT, unit TEXT, total INTEGER, created_at TEXT,"
                 " archived INTEGER DEFAULT 0, paused_until TEXT)")
    conn.execute("CREATE TABLE study_day_sessions(id TEXT PRIMARY KEY, student_id TEXT, date TEXT,"
                 " started_at TEXT, start_deadline TEXT, start_late INTEGER DEFAULT 0,"
                 " start_late_min INTEGER DEFAULT 0, closed_at TEXT, close_deadline TEXT,"
                 " close_late INTEGER DEFAULT 0, close_late_min INTEGER DEFAULT 0,"
                 " close_pct INTEGER, UNIQUE(student_id, date))")
    conn.commit()
    conn.close()

    from storage import Store

    store = Store(data_dir=str(data_dir))
    store.upsert_students([{"name": "홍길동", "school": "횡성고", "phone4": "1234"}])
    student = store.find_student("홍길동", "1234")
    book = store.add_bottle(student["id"], "math", "마플", "문항", 10)
    store.add_bottle_log(student["id"], book["id"], "2026-12-11", 10)
    assert store.get_bottle(book["id"])["completed_at"] == "2026-12-11"
    store.save_session(student["id"], "2026-12-11", started_at="08:50", closed_at="22:40",
                       close_memo="지수법칙 실수")
    assert store.get_session(student["id"], "2026-12-11")["close_memo"] == "지수법칙 실수"


# ── 화면(AppTest) ────────────────────────────────────────────────────
AppTest = pytest.importorskip("streamlit.testing.v1").AppTest

UI_TODAY = date(2026, 12, 11)      # 금요일


@pytest.fixture()
def habits_env(tmp_path, monkeypatch):
    data_dir = tmp_path / "appdata"
    monkeypatch.setenv("INJAE_DATA_DIR", str(data_dir))
    monkeypatch.setenv("APP_PASSWORD", "2580")
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-11T08:40:00")
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

    from storage import Store

    store = Store(data_dir=str(data_dir))
    store.upsert_students([
        {"name": "홍길동", "school": "횡성고", "grade": "고1", "class_no": "1-3", "phone4": "1234"},
    ])
    student = store.find_student("홍길동", "1234")

    math = store.add_bottle(student["id"], "math", "마플 수1", "문항", 600)
    korean = store.add_bottle(student["id"], "korean", "매3문", "지문", 40)
    done = store.add_bottle(student["id"], "english", "EBS 리딩", "지문", 60)
    store.add_bottle_log(student["id"], done["id"], "2026-12-09", 60)   # 🏆 완독(12/09)

    # 월~목 정시, 목요일 마감에 1줄 메모 → 금요일 아침 '어제 남긴 복습 메모'
    for offset in range(4):
        day = WEEK + timedelta(days=offset)
        store.save_session(student["id"], day, started_at="08:50", start_deadline="09:00",
                           start_late=False, start_late_min=0, closed_at="22:40",
                           close_deadline="22:50", close_late=False, close_late_min=0,
                           close_pct=88,
                           close_memo=("수1 지수법칙 계산 실수 — 오늘 예제 3번부터"
                                       if day == date(2026, 12, 10) else ""))
    return {"store": store, "student": student, "math": math, "korean": korean, "done": done,
            "dir": str(data_dir)}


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


def test_student_today_shows_streak_and_review_memo(habits_env):
    at = _login(_app())
    assert not at.exception
    texts = _texts(at)
    assert "🔥 4일 연속 정시" in texts
    assert "어제 남긴 복습 메모" in texts
    assert "수1 지수법칙 계산 실수" in texts


def test_student_today_shows_trophy_shelf(habits_env):
    at = _login(_app())
    texts = _texts(at)
    assert "🏆 완독 트로피 선반" in texts
    assert "EBS 리딩" in texts and "2026.12.09 완독" in texts
    # 완독한 교재는 진행 중 병 카드에서 빠진다
    bottle_rows = [m.value for m in at.markdown if "bottle-row" in (m.value or "")]
    assert bottle_rows and "EBS 리딩" not in bottle_rows[0]


def test_close_form_saves_memo_and_finishes_trophy(monkeypatch, habits_env):
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-11T22:30:00")
    at = _login(_app())
    at.button(key="today_start").click().run()
    at.number_input(key=f"close_amt_{habits_env['korean']['id']}").set_value(40)
    at.text_input(key="close_memo").set_value("미적분 접선 조건 놓침 — 주말에 3문항 다시")
    at.button(key="FormSubmitter:close_day_form-■ 오늘 마감하고 차감 정산").click().run()
    assert not at.exception

    session = habits_env["store"].get_session(habits_env["student"]["id"], UI_TODAY)
    assert session["closed_at"] == "22:30"
    assert session["close_memo"] == "미적분 접선 조건 놓침 — 주말에 3문항 다시"
    bottle = habits_env["store"].get_bottle(habits_env["korean"]["id"])
    assert bottle["completed_at"] == "2026-12-11"

    texts = _texts(at)
    assert "🏆 완독 트로피 선반" in texts
    assert "2026.12.11 완독" in texts
    assert "📝 내일 바로 볼 1줄 메모" in texts


def test_close_day_with_all_books_finished_saves_memo(monkeypatch, habits_env):
    """모든 교재를 완독한 날도 차감 없이 마감과 1줄 메모를 남길 수 있다."""
    store, student = habits_env["store"], habits_env["student"]
    store.add_bottle_log(student["id"], habits_env["math"]["id"], "2026-12-10", 600)
    store.add_bottle_log(student["id"], habits_env["korean"]["id"], "2026-12-10", 40)
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-11T22:30:00")
    at = _login(_app())
    at.button(key="today_start").click().run()
    assert not [n for n in at.number_input if n.key and n.key.startswith("close_amt_")]
    at.text_input(key="close_memo").set_value("완독 주간 마무리 — 내일 새 교재 등록")
    at.button(key="FormSubmitter:close_day_form-■ 오늘 마감하고 차감 정산").click().run()
    assert not at.exception
    session = store.get_session(student["id"], UI_TODAY)
    assert session["closed_at"] == "22:30"
    assert session["close_memo"] == "완독 주간 마무리 — 내일 새 교재 등록"
    assert store.list_bottle_logs(student["id"], UI_TODAY, UI_TODAY) == []


def test_memo_appears_at_the_top_on_the_next_learning_day(monkeypatch, habits_env):
    habits_env["store"].save_session(
        habits_env["student"]["id"], UI_TODAY, started_at="08:55", start_deadline="09:00",
        start_late=False, start_late_min=0, closed_at="22:40", close_deadline="22:50",
        close_late=False, close_late_min=0, close_pct=90,
        close_memo="영어 빈칸 추론 시간 부족 — 월요일 5문항 시간 재기")
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-14T08:40:00")
    at = _login(_app())
    assert not at.exception
    texts = _texts(at)
    assert "어제 남긴 복습 메모" in texts
    assert "영어 빈칸 추론 시간 부족" in texts
    assert "🔥 5일 연속 정시" in texts


def test_admin_overview_and_detail_show_streak_trophy_and_memo(monkeypatch, habits_env):
    habits_env["store"].save_session(
        habits_env["student"]["id"], UI_TODAY, started_at="08:55", start_deadline="09:00",
        start_late=False, start_late_min=0, closed_at="22:40", close_deadline="22:50",
        close_late=False, close_late_min=0, close_pct=92,
        close_memo="영어 빈칸 추론 시간 부족")
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-11T23:00:00")
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.query_params["mode"] = "admin"
    at.run()
    at.text_input(key="study_admin_pw").set_value("2580")
    at.button(key="FormSubmitter:study_admin_gate-🔐 관리자 화면 열기").click().run()
    assert not at.exception

    tables = [str(frame.value) for frame in at.dataframe]
    assert tables and "연속 정시" in tables[0] and "완독" in tables[0]
    assert any("1줄 메모" in table for table in tables), "원장 조회의 일별 기록에 1줄 메모가 보인다"
    assert any("영어 빈칸 추론 시간 부족" in table for table in tables)
    assert "🏆 완독 트로피 선반" in _texts(at)
    assert "EBS 리딩" in _texts(at)
