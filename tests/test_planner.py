"""30분 단위 학습 플랜 — 블록 추가/겹침/삭제·주간·월간 플래너."""

from __future__ import annotations

from datetime import date

import planner
import plan_service as ps

WEEK = date(2026, 12, 14)          # 월요일
MON, FRI, SAT, SUN = date(2026, 12, 14), date(2026, 12, 18), date(2026, 12, 19), date(2026, 12, 20)


def test_30_minute_slots_split_self_study_windows():
    labels = planner.boundary_labels(MON)
    assert labels[0] == "09:00" and labels[-1] == "14:00"
    assert "09:30" in labels and "12:00" in labels and "13:30" in labels
    # 점심(12:00~12:50)은 칸이 아니다
    assert "12:30" not in labels
    pairs = planner.slot_pairs(MON)
    assert pairs[0] == {"start": "09:00", "end": "09:30", "label": "09:00~09:30"}
    assert pairs[-1]["end"] == "14:00"
    assert all(ps.parse_time(p["end"]) - ps.parse_time(p["start"]) == 30 for p in pairs)


def test_short_tail_slot_uses_real_end():
    # 21:00~22:50은 30분 칸 + 20분 마지막 칸
    pairs = planner.slot_pairs(SAT)
    assert pairs[-1] == {"start": "22:30", "end": "22:50", "label": "22:30~22:50"}


def test_add_block_can_span_several_30_minute_cells():
    plan = planner.add_block(ps.default_plan(), MON, "09:00", "10:30", "math", "마플", "1회")
    blocks = planner.day_blocks(plan, MON)
    assert blocks == [{"start": "09:00", "end": "10:30", "subject": "math",
                       "textbook": "마플", "goal": "1회"}]
    assert planner.minutes(blocks) == 90


def test_add_block_rejects_overlap_wrong_grid_outside_window_bad_subject():
    plan = planner.add_block(ps.default_plan(), MON, "09:00", "10:30", "math", "마플")
    for args, needle in (
        (("09:30", "10:00", "english", "", ""), "겹칩니다"),
        (("09:10", "09:40", "english", "", ""), "30분"),
        (("12:00", "12:30", "english", "", ""), "자율학습 시간"),
        (("09:00", "09:30", "없는과목", "", ""), "과목"),
        (("10:00", "09:30", "english", "", ""), "시작과 종료"),
    ):
        try:
            planner.add_block(plan, MON, *args)
            raise AssertionError(f"거부되어야 한다: {args}")
        except ValueError as exc:
            assert needle in str(exc), (args, str(exc))


def test_add_block_rejects_holiday_and_sunday():
    for day in (SUN, date(2026, 12, 25)):
        try:
            planner.add_block(ps.default_plan(), day, "09:00", "09:30", "math")
            raise AssertionError("휴관·일요일에는 블록을 넣을 수 없다")
        except ValueError:
            pass


def test_remove_and_clear_blocks():
    plan = planner.add_block(ps.default_plan(), MON, "09:00", "09:30", "math")
    plan = planner.add_block(plan, MON, "09:30", "10:00", "english")
    plan = planner.remove_block(plan, MON, 0)
    assert [b["subject"] for b in planner.day_blocks(plan, MON)] == ["english"]
    plan = planner.clear_day(plan, MON)
    assert planner.day_blocks(plan, MON) == []


def test_week_summary_totals_and_closed_days():
    plan = ps.default_plan()
    plan = planner.add_block(plan, MON, "09:00", "10:30", "math")
    plan = planner.add_block(plan, MON, "10:30", "11:00", "english")
    plan = planner.add_block(plan, FRI, "14:00", "15:00", "korean")
    summary = planner.week_summary(plan, WEEK)
    assert summary["total_minutes"] == 180
    assert summary["planned_days"] == 2
    assert summary["subjects"]["math"] == 90
    assert summary["subjects"]["english"] == 30
    assert summary["subjects"]["korean"] == 60
    assert summary["closed_days"] == 1          # 일요일 휴무
    # 12/25가 낀 주는 일요일 + 성탄절 = 휴관 2일
    december = planner.week_summary(plan, date(2026, 12, 21))
    assert december["closed_days"] == 2


def test_month_cells_and_holidays():
    plan = planner.add_block(ps.default_plan(), MON, "09:00", "10:30", "math")
    rows = planner.month_cells(plan, 2026, 12, date(2026, 12, 11))
    cells = [c for row in rows for c in row if c]
    assert len(cells) == 31
    by_date = {c["date"]: c for c in cells}
    assert by_date["2026-12-14"]["minutes"] == 90
    assert by_date["2026-12-14"]["count"] == 1
    assert by_date["2026-12-25"]["closed"] and "성탄절" in by_date["2026-12-25"]["reason"]
    assert by_date["2026-12-11"]["is_today"]
    assert by_date["2026-12-13"]["weekend"]
    # 2027년 2월은 설날 연휴가 휴관
    feb = [c for row in planner.month_cells(ps.default_plan(), 2027, 2) for c in row if c]
    closed = {c["date"] for c in feb if c["closed"]}
    assert {"2027-02-06", "2027-02-07", "2027-02-08", "2027-02-09"} <= closed


def test_month_summary():
    plan = planner.add_block(ps.default_plan(), MON, "09:00", "10:30", "math")
    summary = planner.month_summary(plan, 2026, 12, date(2026, 12, 11))
    assert summary["days"] == 31
    assert summary["total_minutes"] == 90
    assert summary["planned_days"] == 1
    assert summary["closed_days"] == 5          # 일요일 4 + 성탄절 1


def test_copy_week_moves_blocks_by_weekday():
    plan = planner.add_block(ps.default_plan(), MON, "09:00", "09:30", "math", "마플")
    plan = planner.add_block(plan, FRI, "14:00", "15:00", "korean")
    copied = planner.copy_week(plan, WEEK, WEEK + __import__("datetime").timedelta(days=7))
    assert planner.day_blocks(copied, date(2026, 12, 21))[0]["subject"] == "math"
    assert planner.day_blocks(copied, date(2026, 12, 25)) == []           # 성탄절은 휴관 → 복사 제외


def test_slot_boundaries_start_at_nine_and_end_at_window_end():
    labels = planner.boundary_labels(SAT)
    assert labels[0] == "09:00"
    assert labels[-1] == "22:50"
    assert "17:50" not in labels        # 저녁 시간은 자습이 아니다
