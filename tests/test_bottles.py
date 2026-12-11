"""교재 병 차감·미실행 감지·보류(2~5일)·하루 시작/마감 지각 판정."""

from __future__ import annotations

from datetime import date, datetime

import bottles as bt

TODAY = date(2026, 12, 11)      # 금요일


def _bottle(**kwargs):
    base = {"id": "b1", "textbook": "마플 수1", "total": 600, "deducted": 0,
            "created_at": "2026-12-01T09:00:00", "last_deduct": "2026-12-09",
            "paused_until": "", "unit": "문항", "subject": "math"}
    base.update(kwargs)
    return base


def test_stats_remaining_and_level():
    info = bt.stats(_bottle(deducted=75))
    assert (info["total"], info["deducted"], info["remaining"]) == (600, 75, 525)
    assert abs(info["level"] - 0.875) < 1e-9
    assert info["pct"] == 12.5
    assert not info["complete"]
    done = bt.stats(_bottle(deducted=600))
    assert done["remaining"] == 0 and done["level"] == 0 and done["complete"]


def test_stats_never_negative_on_over_deduction():
    info = bt.stats(_bottle(deducted=650))
    assert info["remaining"] == 0 and info["over"] == 50


def test_pause_days_are_2_to_5():
    assert bt.pause_until(TODAY, 2) == date(2026, 12, 12)
    assert bt.pause_until(TODAY, 5) == date(2026, 12, 15)
    for bad in (1, 0, 6, "x"):
        try:
            bt.pause_until(TODAY, bad)
            raise AssertionError(f"{bad}일은 보류할 수 없다")
        except ValueError:
            pass


def test_pause_left_counts_today_as_d_day():
    bottle = _bottle(paused_until="2026-12-13")      # 3일 보류(11·12·13)
    assert bt.is_paused(bottle, TODAY)
    assert bt.pause_left(bottle, TODAY) == 3
    assert bt.pause_left(bottle, date(2026, 12, 14)) == 0
    assert not bt.is_paused(bottle, date(2026, 12, 14))


def test_status_paused_and_done():
    paused = bt.status(_bottle(paused_until="2026-12-13"), TODAY)
    assert paused["kind"] == "paused" and paused["label"] == "보류 중 (D-3)"
    done = bt.status(_bottle(deducted=600, last_deduct="2026-12-01"), TODAY)
    assert done["kind"] == "done"


def test_status_watch_at_two_days_warn_at_three():
    assert bt.status(_bottle(last_deduct="2026-12-10"), TODAY)["kind"] == "ok"
    watch = bt.status(_bottle(last_deduct="2026-12-09"), TODAY)
    assert watch["kind"] == "watch" and watch["missed"] == 2
    assert "마플 수1" in watch["message"]
    warn = bt.status(_bottle(last_deduct="2026-12-08"), TODAY)
    assert warn["kind"] == "warn" and warn["missed"] == 3
    assert "보류" in warn["message"]


def test_deduction_today_resets_inactivity():
    assert bt.status(_bottle(last_deduct="2026-12-11"), TODAY)["missed"] == 0


def test_missed_days_skip_holidays():
    # 12/23(수) 마지막 차감 → 12/24, 12/25(성탄절), 12/26, 12/27, 12/28
    import calendar_kr

    assert bt.missed_days("2026-12-23", "2026-12-28", calendar_kr.is_closed) == 4
    bottle = _bottle(last_deduct="2026-12-23", created_at="2026-12-01")
    status = bt.status(bottle, date(2026, 12, 28), closed=calendar_kr.is_closed)
    assert status["kind"] == "warn" and status["missed"] == 4


def test_never_deducted_counts_from_created_date():
    bottle = _bottle(last_deduct="", created_at="2026-12-08T09:00:00")
    assert bt.status(bottle, TODAY)["missed"] == 3
    assert bt.status(_bottle(last_deduct="", created_at="2026-12-11T09:00:00"), TODAY)["missed"] == 0


def test_start_notice_before_at_and_after_deadline():
    early = bt.start_notice(datetime(2026, 12, 11, 8, 50), {"start_time": "09:00"})
    assert early["kind"] == "ok" and not early["late"] and "제시간" in early["title"]
    exact = bt.start_notice(datetime(2026, 12, 11, 9, 0), {"start_time": "09:00"})
    assert not exact["late"], "정시는 지각이 아니다"
    late = bt.start_notice(datetime(2026, 12, 11, 9, 12), {"start_time": "09:00"})
    assert late["late"] and late["minutes"] == 12
    assert late["title"] == "늦었습니다 (지각)"
    assert "12분 늦음" in late["detail"]


def test_close_notice_late():
    ok = bt.close_notice(datetime(2026, 12, 11, 22, 40), {"close_time": "22:50"})
    assert not ok["late"] and "마감했습니다" in ok["title"]
    late = bt.close_notice(datetime(2026, 12, 11, 23, 5), {"close_time": "22:50"})
    assert late["late"] and late["minutes"] == 15
    assert late["title"] == "늦었습니다 (마감 지각)"


def test_session_notices_show_late_start_and_close():
    session = {"started_at": "09:12", "start_late": True, "start_late_min": 12,
               "start_deadline": "09:00", "closed_at": "23:05", "close_late": True,
               "close_late_min": 15, "close_deadline": "22:50"}
    notices = bt.session_notices(session)
    assert [n["title"] for n in notices] == ["늦었습니다 (지각)", "늦었습니다 (마감 지각)"]
    assert "12분" in notices[0]["detail"]
    assert bt.session_notices(None) == []


def test_settings_defaults_and_normalization():
    conf = bt.normalize_settings(None)
    assert conf["start_time"] == "09:00" and conf["close_time"] == "22:50"
    conf = bt.normalize_settings({"start_time": "08:30", "close_time": "25:00",
                                  "inactive_days": 9, "inactive_warn_days": 1})
    assert conf["start_time"] == "08:30"
    assert conf["close_time"] == "22:50", "잘못된 시각은 기본값"
    assert conf["inactive_days"] == 9
    assert conf["inactive_warn_days"] == 10, "경고일은 주의일보다 뒤여야 한다"


def test_decorate_and_helpers():
    rows = bt.decorate([_bottle(deducted=100, last_deduct="2026-12-09"),
                        _bottle(id="b2", textbook="완자", paused_until="2026-12-13"),
                        _bottle(id="b3", deducted=600)], TODAY)
    assert len(bt.warnings(rows)) == 1
    assert len(bt.paused(rows)) == 1
    assert bt.total_remaining(rows) == 500 + 600 + 0
    assert rows[0]["status"]["kind"] == "watch"


def test_week_deductions_range():
    logs = [{"date": "2026-12-08", "bottle_id": "b1", "amount": 40},
            {"date": "2026-12-09", "bottle_id": "b1", "amount": 35},
            {"date": "2026-12-14", "bottle_id": "b2", "amount": 10}]
    assert bt.week_deductions(logs, "2026-12-07", "2026-12-13") == {"b1": 75}
