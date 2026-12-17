"""원장님 전체 현황 일괄 조회 — 학생 47명에서도 결과가 예전 '학생별 조회'와 똑같아야 한다.

2026-12-17: `_overview`가 학생 1명마다 7~9번(설정·플랜·고정·교재·차감기록×2·오늘 세션·120일
세션) 수파베이스에 차례로 물어, 47명이면 300번이 넘는 HTTP 요청이 줄을 서는 바람에 원장님
화면이 몇 분씩 멈췄다. 표 6개만 읽는 일괄 조회(`Store.overview_bundle`)로 바꿨고, 이 시험은
**학생별로 하나씩 읽어 만든 기준값과 정확히 같은지**를 반 전체 규모에서 확인한다.
"""

from __future__ import annotations

from datetime import date, timedelta

import bottles as bt
import calendar_kr
import plan_service as ps
import planner
import timetable as tt

TODAY = date(2026, 12, 17)        # 목요일
WEEK = date(2026, 12, 14)         # 그 주 월요일
LAST_WEEK = date(2026, 12, 7)


def _expected(store, student: dict, week: date = WEEK, today: date = TODAY) -> dict:
    """학생 1명을 **예전처럼 하나씩** 읽어 만든 기준값(바뀐 코드를 믿지 않는 대조군)."""
    settings = store.get_settings(student["id"])
    plan = store.get_plan_full(student["id"], week)
    bottles = bt.decorate(store.list_bottles(student["id"]), today, settings,
                          closed=calendar_kr.is_closed)
    logs = store.list_bottle_logs(student["id"], week, week + timedelta(days=6))
    session = store.get_session(student["id"], today)
    today_logs = store.list_bottle_logs(student["id"], today, today)
    sessions = store.list_sessions(student["id"], today - timedelta(days=120), today)
    return {"settings": settings, "plan": plan, "bottles": bottles, "logs": logs,
            "session": session, "today_logs": today_logs, "sessions": sessions,
            "all_logs": store.list_bottle_logs(student["id"]),
            "trophies": bt.trophies(bottles),
            "streak": bt.streak(sessions, today, closed=calendar_kr.is_closed),
            "summary": planner.week_summary(plan, week)}


def _class_of_47(store) -> dict:
    store.upsert_students([
        {"name": f"학생{index:02d}", "school": "횡성고", "grade": "고1" if index % 2 else "고2",
         "class_no": f"{index % 3 + 1}-{index % 4 + 1}", "phone4": f"{1000 + index}"}
        for index in range(1, 48)])
    found = {student["name"]: student for student in store.list_students(active_only=False)}
    assert len(found) == 47
    return found


def _fill(store, found: dict) -> None:
    """학생마다 모양을 다르게 — 설정·고정(세 가지 경로)·완독·보류·보관·옛 세션·무기록."""
    first, second, third, fifth, sixth = (found["학생01"], found["학생02"], found["학생03"],
                                          found["학생05"], found["학생06"])

    # 01 — 기준 시각을 바꾼 학생. 고정은 지난주 plan에만 있고 이번 주 plan에는 없다(대체값 경로).
    store.save_settings(first["id"], {"start_time": "08:30", "close_time": "22:00"})
    pinned = tt.pin(tt.set_hours(ps.default_plan(), LAST_WEEK, "1", "math", "마플 수1"), LAST_WEEK)
    store.save_plan(first["id"], LAST_WEEK, pinned)
    store.save_plan(first["id"], WEEK, planner.add_block(ps.default_plan(), WEEK, "09:00", "10:00",
                                                         "math", "마플 수1", "30문항"))
    math = store.add_bottle(first["id"], "math", "마플 수1", "문항", 600)
    english = store.add_bottle(first["id"], "english", "워드마스터", "단어", 40)
    store.add_bottle_log(first["id"], math["id"], "2026-12-13", 20)      # 지난주 기록
    store.add_bottle_log(first["id"], math["id"], "2026-12-15", 40)
    store.add_bottle_log(first["id"], math["id"], "2026-12-17", 30)
    store.add_bottle_log(first["id"], english["id"], "2026-12-16", 40)   # 완독 → 트로피
    for day in ("2026-12-15", "2026-12-16"):
        store.save_session(first["id"], day, started_at="09:00", start_late=False,
                           closed_at="22:50", close_late=False, close_pct=100)
    store.save_session(first["id"], "2026-12-17", started_at="08:20", start_late=False,
                       start_late_min=0)

    # 02 — 고정 시각표에 기록이 있고 이번 주 plan에는 고정이 없다 → 표의 고정을 쓴다.
    fixed = tt.pin(tt.set_hours(ps.default_plan(), WEEK, "1", "math", "마플 수1"), WEEK)
    store.save_fixed_schedule(second["id"], fixed["timetable"]["fixed"])
    store.save_plan(second["id"], WEEK, ps.default_plan())
    assert store.get_fixed_schedule(second["id"])[0] is True

    # 03 — 고정을 해제한 기록(null)이 plan에 남은 옛 고정을 이긴다.
    store.save_fixed_schedule(third["id"], None)
    store.save_plan(third["id"], WEEK, fixed)

    # 05 — 보관(archived)한 병은 목록에서 빠지고, 120일 창 밖 세션은 읽지 않는다.
    hidden = store.add_bottle(fifth["id"], "korean", "수능특강", "지문", 50)
    store.update_bottle(hidden["id"], archived=True)
    store.save_session(fifth["id"], (TODAY - timedelta(days=200)).isoformat(),
                       started_at="09:00", start_late=False, closed_at="22:50", close_late=False)

    # 06 — 보류 중 병 + 지난주·오늘 차감.
    paused = store.add_bottle(sixth["id"], "inquiry1", "통합사회", "문항", 120)
    store.pause_bottle(paused["id"], TODAY + timedelta(days=2))
    store.add_bottle_log(sixth["id"], paused["id"], "2026-12-13", 10)
    store.add_bottle_log(sixth["id"], paused["id"], "2026-12-17", 15)

    # 07~47 — 평범한 학생들(교재 1권·이번 주 차감·어제 세션).
    for index in range(7, 48):
        student = found[f"학생{index:02d}"]
        bottle = store.add_bottle(student["id"], "english", f"교재{index}", "단어", 100 + index)
        store.add_bottle_log(student["id"], bottle["id"], "2026-12-15", 10 + index % 7)
        store.add_bottle_log(student["id"], bottle["id"], "2026-12-17", 5)
        store.save_session(student["id"], "2026-12-16", started_at="09:00", start_late=False,
                           closed_at="22:50", close_late=False)


def test_overview_bundle_equals_one_by_one_reads_for_47_students(store):
    found = _class_of_47(store)
    _fill(store, found)
    active = store.list_students(active_only=True)
    assert len(active) == 47

    bundle = store.overview_bundle(active, WEEK, TODAY)
    assert set(bundle) == {student["id"] for student in active}
    for student in active:
        assert bundle[student["id"]] == _expected(store, student), student["name"]


def test_overview_bundle_keeps_the_numbers_straight(store):
    found = _class_of_47(store)
    _fill(store, found)
    first = found["학생01"]
    item = store.overview_bundle([first], WEEK, TODAY)[first["id"]]

    bottles = {bottle["textbook"]: bottle for bottle in item["bottles"]}
    assert bottles["마플 수1"]["deducted"] == 90
    assert bottles["마플 수1"]["remaining"] == 510
    assert bottles["마플 수1"]["last_deduct"] == "2026-12-17"
    assert bottles["마플 수1"]["log_count"] == 3, "잔량은 이번 주가 아니라 전 기간 차감으로 센다"
    assert [bottle["textbook"] for bottle in item["trophies"]] == ["워드마스터"]
    assert [row["amount"] for row in item["logs"]] == [40, 40, 30], "이번 주(12/14~12/20) 차감만"
    assert [row["amount"] for row in item["today_logs"]] == [30]
    assert len(item["all_logs"]) == 4
    assert item["settings"]["start_time"] == "08:30"
    assert item["plan"]["timetable"]["fixed"] is not None, "지난주에 고정한 일정을 이어 쓴다"
    assert item["streak"]["days"] == 2
    assert item["summary"]["total_minutes"] == 60
    assert item["session"]["started_at"] == "08:20"


def test_overview_bundle_honours_fixed_release_and_skips_hidden_rows(store):
    found = _class_of_47(store)
    _fill(store, found)
    bundle = store.overview_bundle([found["학생02"], found["학생03"], found["학생05"], found["학생06"]],
                                   WEEK, TODAY)

    assert bundle[found["학생02"]["id"]]["plan"]["timetable"]["fixed"] is not None
    assert bundle[found["학생03"]["id"]]["plan"]["timetable"]["fixed"] is None, \
        "고정 해제(null) 기록이 plan에 남은 옛 고정을 이긴다"

    fifth = bundle[found["학생05"]["id"]]
    assert [bottle["textbook"] for bottle in fifth["bottles"]] == [], "보관한 병은 빠진다"
    assert fifth["sessions"] == [], "120일 창 밖(200일 전) 세션은 읽지 않는다"
    assert fifth["bottles"] == _expected(store, found["학생05"])["bottles"]

    sixth = bundle[found["학생06"]["id"]]
    assert [bottle["status"]["kind"] for bottle in sixth["bottles"]] == ["paused"]


def test_overview_bundle_reads_more_than_one_id_chunk(store):
    """학생이 100명을 넘으면 `.in_()` 목록을 나눠 읽는다 — 120명도 한 번에 같은 결과."""
    store.upsert_students([
        {"name": f"학생{index:03d}", "school": "횡성고", "grade": "고1",
         "class_no": "1-1", "phone4": f"{1000 + index % 9000}"}
        for index in range(1, 121)])
    students = store.list_students(active_only=True)
    assert len(students) == 120

    bundle = store.overview_bundle(students, WEEK, TODAY)
    assert len(bundle) == 120
    for item in bundle.values():
        assert item["bottles"] == [] and item["sessions"] == [] and item["logs"] == []
        assert item["settings"]["start_time"] == bt.DEFAULT_START
        assert item["summary"]["total_minutes"] == 0


def test_overview_bundle_without_students_is_empty(store):
    assert store.overview_bundle([], WEEK, TODAY) == {}
