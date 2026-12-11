"""날짜·시간·plan 정규화·비율 계산(순수 함수)."""

from __future__ import annotations

from datetime import date, datetime

import plan_service as ps


def test_date_helpers():
    assert ps.parse_date("2026-12-11") == date(2026, 12, 11)
    assert ps.parse_date("2026/12/11") == date(2026, 12, 11)
    assert ps.parse_date(datetime(2026, 12, 11, 9, 0)) == date(2026, 12, 11)
    assert ps.parse_date("나쁜 날짜", None) is None
    assert ps.date_key("2026-12-11") == "2026-12-11"
    assert ps.date_key("") == ""
    assert ps.week_start("2026-12-11") == date(2026, 12, 7)
    assert ps.week_start("2026-12-07") == date(2026, 12, 7)
    assert ps.week_start_key("2026-12-11") == "2026-12-07"
    assert [d.isoformat() for d in ps.week_days("2026-12-11")][0] == "2026-12-07"
    assert len(ps.week_days("2026-12-11")) == 7
    assert ps.week_label("2026-12-07") == "12/7 ~ 12/13"
    assert ps.day_key("2026-12-11") == "fri"
    assert ps.day_label("2026-12-11") == "금"
    assert ps.month_label("2026-12-11") == "2026년 12월"
    assert ps.add_months("2026-12-11", 1) == date(2027, 1, 1)
    assert ps.add_months("2026-12-11", -1) == date(2026, 11, 1)


def test_time_helpers():
    assert ps.parse_time("09:00") == 540
    assert ps.parse_time("22:50") == 1370
    assert ps.parse_time("") == 0
    assert ps.parse_time("9:70", -1) == -1
    assert ps.parse_time("24:00") == 1440
    assert ps.parse_time("24:30", -1) == -1
    assert ps.format_time(540) == "09:00"
    assert ps.format_time(1370) == "22:50"
    assert ps.format_time(-5) == "00:00"
    assert ps.duration(540, 720) == 180
    assert ps.duration(720, 540) == 0
    assert ps.overlap(540, 660, 600, 720) == 60
    assert ps.overlap(540, 600, 600, 720) == 0
    assert ps.minutes_label(0) == "0분"
    assert ps.minutes_label(90) == "1시간 30분"
    assert ps.minutes_label(120) == "2시간"


def test_default_plan_is_empty_but_valid():
    plan = ps.normalize_plan(None)
    assert plan["version"] == ps.PLAN_VERSION
    assert plan["slots"] == {}
    assert plan["timetable"] == {"week": {}, "fixed": None}


def test_normalize_slots_drops_bad_and_overlaps():
    plan = ps.normalize_plan({"slots": {
        "2026-12-14": [
            {"start": "09:00", "end": "10:30", "subject": "math", "textbook": "마플", "goal": "1회"},
            {"start": "09:30", "end": "10:00", "subject": "english"},      # 겹침 → 버림
            {"start": "10:30", "end": "10:30", "subject": "math"},          # 0분 → 버림
            {"start": "11:00", "end": "12:00", "subject": "없는과목"},       # 과목 오류 → 버림
            {"start": "11:00", "end": "12:00", "subject": "korean", "goal": "3지문"},
        ],
        "나쁜날짜": [{"start": "09:00", "end": "09:30", "subject": "math"}],
    }})
    rows = plan["slots"]["2026-12-14"]
    assert [r["subject"] for r in rows] == ["math", "korean"]
    assert rows[0]["start"] == "09:00" and rows[0]["end"] == "10:30"
    assert rows[0]["goal"] == "1회"
    assert "나쁜날짜" not in plan["slots"]


def test_normalize_timetable_hours_and_fixed():
    plan = ps.normalize_plan({"timetable": {
        "week": {"mon": {"1": {"subject": "math", "textbook": "마플"},
                          "2": {"subject": "없음"},
                          "99": {"subject": "korean"}}},
        "fixed": {"from": "2026-12-14", "until": "2027-02-28",
                  "weeks": {"mon": {"1": {"subject": "english"}}}},
    }})
    assert plan["timetable"]["week"]["mon"]["1"] == {"subject": "math", "textbook": "마플", "memo": ""}
    assert "2" not in plan["timetable"]["week"]["mon"]
    assert "99" not in plan["timetable"]["week"]["mon"]
    fixed = plan["timetable"]["fixed"]
    assert fixed["from"] == "2026-12-14" and fixed["until"] == "2027-02-28"
    assert fixed["weeks"]["mon"]["1"]["subject"] == "english"


def test_normalize_fixed_requires_dates_and_weeks():
    assert ps.normalize_plan({"timetable": {"fixed": {"from": "2026-12-14"}}})["timetable"]["fixed"] is None
    assert ps.normalize_plan({"timetable": {"fixed": {"weeks": {"mon": {"1": {"subject": "math"}}}}}})[
        "timetable"]["fixed"] is None


def test_pct_and_level():
    assert ps.pct(50, 200) == 25
    assert ps.pct(0, 0) is None
    assert ps.pct(-10, 100) == 0
    assert ps.pct(120, 100) == 120
    assert ps.water_level(0) == 0
    assert ps.water_level(50) == 0.5
    assert ps.water_level(140) == 1.0
