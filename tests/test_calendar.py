"""대한민국 공휴일·명절·국경일 → 인재관 휴관 판정."""

from __future__ import annotations

from datetime import date

import calendar_kr as cal


def test_fixed_until_is_2027_02_28():
    assert cal.fixed_until() == date(2027, 2, 28)
    assert cal.fixed_until_key() == "2027-02-28"
    assert cal.in_fixed_period("2027-02-28")
    assert not cal.in_fixed_period("2027-03-01")


def test_december_2026_christmas():
    info = cal.holiday_info("2026-12-25")
    assert info["name"] == "성탄절" and info["kind"] == "공휴일"
    assert cal.is_closed("2026-12-25")
    assert cal.holiday_info("2026-12-24") is None


def test_new_year_2027():
    assert cal.is_closed("2027-01-01")
    assert cal.holiday_info("2027-01-01")["name"] == "신정"


def test_lunar_new_year_2027_full_break():
    names = [cal.holiday_info(d)["name"] for d in
             ("2027-02-06", "2027-02-07", "2027-02-08", "2027-02-09")]
    assert all(name for name in names)
    assert cal.holiday_info("2027-02-07")["kind"] == "명절"
    assert "대체공휴일" in cal.holiday_info("2027-02-09")["name"]
    assert cal.holiday_info("2027-02-10") is None


def test_national_days():
    assert cal.holiday_info("2027-03-01")["kind"] == "국경일"
    assert cal.holiday_info("2026-10-09")["name"] == "한글날"
    assert cal.holiday_info("2026-08-15")["kind"] == "국경일"


def test_confirmed_2026_dates():
    assert cal.holiday_info("2026-02-17")["name"] == "설날"
    assert cal.holiday_info("2026-09-25")["name"] == "추석"
    assert cal.holiday_info("2026-05-05")["name"] == "어린이날"
    assert cal.holiday_info("2026-07-17")["name"] == "제헌절"


def test_closures_range_and_reasons():
    found = cal.closures("2026-12-20", "2027-01-03")
    assert [item["date"] for item in found] == ["2026-12-25", "2027-01-01"]
    assert "성탄절" in cal.closure("2026-12-25")["reason"]
    assert cal.closures("2027-03-01", "2026-01-01") == []      # 거꾸로 된 기간
    assert cal.closures("2026-12-01", "2026-12-31")[0]["date"] == "2026-12-25"


def test_ordinary_day_is_open():
    assert cal.holiday_info("2026-12-11") is None
    assert not cal.is_closed("2026-12-11")
