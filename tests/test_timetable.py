"""정규 시간표(09:00~22:50)·의무/선택·자습 시간대·📌 고정(2027-02-28, 휴관 제외)."""

from __future__ import annotations

from datetime import date

import plan_service as ps
import timetable as tt

WEEK = date(2026, 12, 14)   # 월요일


def test_period_structure_covers_09_to_2250():
    assert len(tt.PERIODS) == 11
    assert tt.PERIODS[0]["start"] == "09:00"
    assert tt.PERIODS[2]["end"] == "12:00"
    assert tt.PERIODS[3]["start"] == "13:00"      # 점심 12:00~12:50 뒤
    assert tt.PERIODS[-1]["start"] == "21:00"
    assert tt.PERIODS[-1]["end"] == "22:50"
    assert [m["label"] for m in tt.MEALS] == ["점심", "저녁"]


def test_monday_blocks_are_duty_and_optional_as_specified():
    blocks = tt.regular_blocks(date(2026, 12, 14))       # 월
    activities = [(b["periods"], b["activity"], b["mode"]) for b in blocks]
    assert activities == [
        ("1~3", "자율학습", "선택"),
        ("4", "자율학습", "선택"),
        ("5~7", "특강 국영수", "의무"),
        ("8~11", "정규수업", "의무"),
    ]
    # 화·목도 월과 같다
    assert [b["activity"] for b in tt.regular_blocks(date(2026, 12, 15))] == \
           [b["activity"] for b in blocks]


def test_wednesday_and_friday_have_optional_science_lecture():
    for day in (date(2026, 12, 16), date(2026, 12, 18)):
        blocks = tt.regular_blocks(day)
        assert blocks[2]["activity"] == "자율학습"
        assert blocks[3]["activity"] == "사과탐 특강"
        assert blocks[3]["mode"] == "선택"


def test_saturday_is_variant_time():
    blocks = tt.regular_blocks(date(2026, 12, 19))
    assert blocks[0]["activity"] == "미니모의 / 더프"
    assert blocks[0]["periods"] == "1~3"
    assert blocks[-1]["activity"] == "귀가 / 자율학습"


def test_sunday_has_no_classes():
    assert tt.regular_blocks(date(2026, 12, 20)) == []
    assert tt.self_study_windows(date(2026, 12, 20)) == []


def test_self_study_windows_merge_adjacent_blocks():
    assert tt.self_study_windows(date(2026, 12, 14)) == [(540, 720), (780, 840)]      # 09~12, 13~14
    assert tt.self_study_windows(date(2026, 12, 16)) == [(540, 720), (780, 1020)]     # 13~17 합침
    assert tt.self_study_windows(date(2026, 12, 19)) == [(540, 720), (780, 1020), (1080, 1370)]
    assert tt.self_study_minutes(date(2026, 12, 14)) == 240


def test_holiday_is_closed_and_has_no_self_study():
    info = tt.day_info(ps.default_plan(), date(2026, 12, 25))
    assert info["closed"] and info["holiday"]["name"] == "성탄절"
    assert info["reason"].startswith("성탄절")
    assert tt.self_study_windows(date(2026, 12, 25)) == []


def test_set_hours_for_week_and_effective_hours():
    plan = tt.set_hours(ps.default_plan(), WEEK, "1", "math", "마플", target="week")
    plan = tt.set_hours(plan, WEEK, "2", "math", "마플", target="week")
    plan = tt.set_hours(plan, WEEK + __import__("datetime").timedelta(days=5), "1", "english", "워드",
                        target="week")
    assert tt.effective_hours(plan, WEEK)["1"] == {"subject": "math", "textbook": "마플", "memo": ""}
    assert tt.effective_hours(plan, WEEK)["2"]["subject"] == "math"
    assert "1" in tt.effective_hours(plan, "2026-12-19")      # 토요일
    assert tt.effective_hours(plan, "2026-12-20") == {}       # 일요일은 수업 없음


def test_set_hours_bad_subject_and_period():
    try:
        tt.set_hours(ps.default_plan(), WEEK, "1", "없는과목")
        raise AssertionError("과목 오류는 ValueError여야 한다")
    except ValueError:
        pass
    try:
        tt.set_hours(ps.default_plan(), WEEK, "99", "math")
        raise AssertionError("교시 오류는 ValueError여야 한다")
    except ValueError:
        pass


def test_pin_copies_week_and_keeps_until_2027_02_28():
    plan = tt.set_hours(ps.default_plan(), WEEK, "1", "math", "마플", target="week")
    pinned = tt.pin(plan, WEEK)
    fixed = tt.fixed(pinned)
    assert fixed["from"] == "2026-12-14"
    assert fixed["until"] == "2027-02-28"
    assert fixed["weeks"]["mon"]["1"]["subject"] == "math"
    # 다른 주(2027-01-04)도 같은 고정 일정
    assert tt.effective_hours(pinned, "2027-01-04")["1"]["subject"] == "math"
    assert tt.is_fixed(pinned, "2027-01-04")
    # 고정 기간이 끝나면(2027-03-01) 적용하지 않는다
    assert tt.effective_hours(pinned, "2027-03-01") == {}
    assert not tt.is_fixed(pinned, "2027-03-01")


def test_pin_requires_hours():
    try:
        tt.pin(ps.default_plan(), WEEK)
        raise AssertionError("빈 교과시간은 고정할 수 없다")
    except ValueError as exc:
        assert "교과시간" in str(exc)


def test_holiday_is_excluded_even_when_pinned():
    plan = tt.set_hours(ps.default_plan(), WEEK, "1", "math", "마플")
    pinned = tt.pin(plan, WEEK)
    # 설날 연휴(2027-02-08)는 고정 기간 안이지만 휴관
    assert tt.effective_hours(pinned, "2027-02-08") == {}
    assert not tt.is_fixed(pinned, "2027-02-08")
    info = tt.day_info(pinned, "2027-02-08")
    assert info["closed"] and info["holiday"]["kind"] == "명절"
    # 성탄절도 휴관
    assert tt.effective_hours(pinned, "2026-12-25") == {}


def test_unpin_restores_week_only_schedule():
    plan = tt.set_hours(ps.default_plan(), WEEK, "1", "math", "마플")
    pinned = tt.pin(plan, WEEK)
    loose = tt.unpin(pinned)
    assert tt.fixed(loose) is None
    assert tt.effective_hours(loose, WEEK)["1"]["subject"] == "math"
    # 고정이 없으면 이 plan은 이번 주 일정만 담는다(다른 주에 적용되지 않는다)
    assert not tt.is_fixed(loose, "2027-01-04")


def test_fixed_weeks_list_marks_holidays():
    plan = tt.pin(tt.set_hours(ps.default_plan(), WEEK, "1", "math", "마플"), WEEK)
    weeks = tt.fixed_weeks(plan)
    assert weeks[0]["week_start"] == "2026-12-14"
    all_closed = {d["date"] for week in weeks for d in week["days"] if d["closed"]}
    assert {"2026-12-25", "2027-01-01", "2027-02-06", "2027-02-08"} <= all_closed
    assert weeks[-1]["week_start"] == "2027-02-22"
