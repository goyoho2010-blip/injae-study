"""서버 시각(UTC) → 한국 시각(KST) 보정 — v3.7.

Streamlit Community Cloud 컨테이너는 UTC로 돌기 때문에 `datetime.now()`를 그대로 쓰면
한국 시각보다 9시간 이르게 찍혔다. clock.now()는 어느 시간대의 서버에서 돌든
Asia/Seoul 기준 naive 시각을 돌려주고, 시험용 가짜 시각 주입(INJAE_FAKE_NOW·세션)은 그대로 우선한다.
"""

from __future__ import annotations

import io
import sys
from datetime import date, datetime, timezone
from types import SimpleNamespace

import openpyxl
import pytest

import bottles as bt
import clock
import excel_service
import plan_service as ps
import planner
import timetable as tt
from storage import Store


# ── ① KST 변환 자체 ───────────────────────────────────────────────────
def test_to_kst_utc_0030_becomes_0930():
    assert clock.to_kst(datetime(2026, 12, 18, 0, 30, tzinfo=timezone.utc)) == \
        datetime(2026, 12, 18, 9, 30)


def test_to_kst_naive_is_treated_as_utc_and_returns_naive():
    got = clock.to_kst(datetime(2026, 12, 18, 0, 30))
    assert got == datetime(2026, 12, 18, 9, 30)
    assert got.tzinfo is None, "기존 코드의 naive 비교·.date()·.hour가 그대로 동작해야 한다"


def test_fixed_offset_fallback_gives_same_result_as_zoneinfo(monkeypatch):
    value = datetime(2026, 12, 18, 0, 30, tzinfo=timezone.utc)
    assert clock.to_kst(value) == datetime(2026, 12, 18, 9, 30)
    # tzdata가 없는 환경(윈도 등)을 흉내: 고정 +09:00으로 폴백해도 같은 결과
    monkeypatch.setattr(clock, "KST", clock.KST_FIXED)
    assert clock.to_kst(value) == datetime(2026, 12, 18, 9, 30)
    assert clock.KST_FIXED.utcoffset(None).total_seconds() == 9 * 3600


def test_kst_zone_is_asia_seoul_when_zoneinfo_available():
    # zoneinfo가 있으면 표준 라이브러리 시간대 이름을 그대로 쓴다(tzdata 폴백이 아님)
    assert clock.KST is clock.KST_FIXED or getattr(clock.KST, "key", "") == "Asia/Seoul"


def test_now_is_kst_naive_when_server_clock_is_utc(monkeypatch):
    """서버 시계가 UTC(00:30)여도 clock.now()는 한국 시각(09:30)을 돌려준다."""
    monkeypatch.delenv("INJAE_FAKE_NOW", raising=False)
    monkeypatch.setitem(sys.modules, "streamlit", SimpleNamespace(session_state={}))

    class _UtcServerDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            base = datetime(2026, 12, 18, 0, 30, 15)
            return base.replace(tzinfo=tz) if tz else base

    monkeypatch.setattr(clock, "datetime", _UtcServerDatetime)
    got = clock.now()
    assert got == datetime(2026, 12, 18, 9, 30, 15)
    assert got.tzinfo is None
    assert clock.today() == date(2026, 12, 18)


# ── ② 가짜 시각 주입은 여전히 우선 ───────────────────────────────────
def test_fake_now_env_takes_priority_over_real_clock(monkeypatch):
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-14T09:25:00")
    assert clock.now() == datetime(2026, 12, 14, 9, 25)
    assert clock.today() == date(2026, 12, 14)


def test_fake_now_from_streamlit_session_state(monkeypatch):
    monkeypatch.delenv("INJAE_FAKE_NOW", raising=False)
    stub = SimpleNamespace(session_state={"injae_fake_now": "2026-12-14T09:25:00"})
    monkeypatch.setitem(sys.modules, "streamlit", stub)
    assert clock.now() == datetime(2026, 12, 14, 9, 25)
    assert clock.today() == date(2026, 12, 14)


def test_env_fake_now_wins_over_session_state(monkeypatch):
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-14T09:25:00")
    stub = SimpleNamespace(session_state={"injae_fake_now": "2026-12-15T10:00:00"})
    monkeypatch.setitem(sys.modules, "streamlit", stub)
    assert clock.now() == datetime(2026, 12, 14, 9, 25)


def test_env_fake_now_accepts_datetime_object_from_session_state(monkeypatch):
    monkeypatch.delenv("INJAE_FAKE_NOW", raising=False)
    moment = datetime(2026, 12, 14, 9, 10)
    stub = SimpleNamespace(session_state={"injae_fake_now": moment})
    monkeypatch.setitem(sys.modules, "streamlit", stub)
    assert clock.now() == moment


# ── ③ 지각 판정: 09:00 정시, 09:10 10분 지각 ──────────────────────────
def test_start_at_0900_is_on_time_and_0910_is_ten_minutes_late(monkeypatch):
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-14T09:00:00")
    on_time = bt.start_notice(clock.now(), {"start_time": "09:00"})
    assert not on_time["late"] and on_time["minutes"] == 0
    assert "제시간" in on_time["title"]

    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-14T09:10:00")
    late = bt.start_notice(clock.now(), {"start_time": "09:00"})
    assert late["late"] and late["minutes"] == 10
    assert late["title"] == "늦었습니다 (지각)"


def test_late_check_without_now_uses_clock_fallback(monkeypatch):
    """now를 안 넘긴 late_check도 server UTC가 아니라 clock.now()(한국 시각)를 본다."""
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-14T09:10:00")
    check = bt.late_check(None, "09:00")
    assert check["late"] and check["minutes"] == 10
    assert check["at"] == "09:10"


def test_close_at_2250_is_on_time(monkeypatch):
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-14T22:50:00")
    notice = bt.close_notice(clock.now(), {"close_time": "22:50"})
    assert not notice["late"] and notice["minutes"] == 0


# ── ④ 자정 경계(UTC 15:30 = KST 다음 날 00:30) ─────────────────────────
def test_midnight_boundary_utc_1530_is_next_day_kst_0030(monkeypatch):
    kst = clock.to_kst(datetime(2026, 12, 17, 15, 30, tzinfo=timezone.utc))
    assert kst == datetime(2026, 12, 18, 0, 30)
    assert kst.date() == date(2026, 12, 18), "UTC 날짜(12-17)가 아니라 한국 날짜(12-18)다"
    # 연말 경계도 다음 해 1월 1일
    year_end = clock.to_kst(datetime(2026, 12, 31, 15, 30, tzinfo=timezone.utc))
    assert year_end == datetime(2027, 1, 1, 0, 30)
    # 가짜 시각 00:30 주입도 한국 날짜로 '오늘'을 잡는다
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-18T00:30:00")
    assert clock.today() == date(2026, 12, 18)


# ── ⑤ date.today()를 쓰던 곳들은 한국 날짜(clock.today())를 본다 ──────
def test_today_helpers_follow_kst_date(monkeypatch, tmp_path):
    # UTC로는 아직 2025-12-31이지만 한국은 2026-01-01 00:30
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-01-01T00:30:00")

    assert ps.add_months(None, 0) == date(2026, 1, 1)
    assert date(2026, 1, 1) in planner.month_options()

    plan = tt.set_hours(ps.default_plan(), date(2025, 12, 29), "1", "math", "마플")
    pinned = tt.pin(plan, date(2025, 12, 29))
    assert pinned["timetable"]["fixed"]["pinned_at"] == "2026-01-01"

    wb = openpyxl.load_workbook(io.BytesIO(excel_service.roster_template_bytes()))
    ws = wb[excel_service.TEMPLATE_SHEET]
    assert "작성일 2026-01-01" in str(ws["A2"].value)

    store = Store(data_dir=str(tmp_path / "clock-data"))
    store.upsert_students([{"name": "홍길동", "school": "횡성고", "grade": "고1",
                            "class_no": "1-3", "phone4": "1234"}])
    student = store.find_student("홍길동", "1234")
    bottle = store.add_bottle(student["id"], "math", "마플", "문항", 10)
    assert bottle["created_at"] == "2026-01-01T00:30:00"
    store.add_bottle_log(student["id"], bottle["id"], "2026-01-01", 3, "마감 정산")

    # today를 안 넘긴 원장 일괄 조회도 한국 날짜(2026-01-01)를 '오늘'로 본다
    bundle = store.overview_bundle([student], "2025-12-29", None)
    assert [log["date"] for log in bundle[student["id"]]["today_logs"]] == ["2026-01-01"]
