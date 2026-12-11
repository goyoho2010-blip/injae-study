"""저장소 — 명부, 주간 plan, 교재 병·차감 기록, 하루 세션, 설정, 학생 격리."""

from __future__ import annotations

import plan_service as ps
import timetable as tt
from phone_utils import only_last4


def test_upsert_students_adds_then_updates(store):
    result = store.upsert_students([
        {"name": "홍길동", "school": "횡성고", "grade": "고1", "class_no": "1-3", "phone4": "1234"},
    ])
    assert result == {"added": 1, "updated": 0, "skipped": 0, "errors": []}
    result = store.upsert_students([
        {"name": "홍길동", "school": "횡성고", "grade": "고1", "class_no": "1-4", "phone4": "010-1234"},
    ])
    assert result["added"] == 0 and result["updated"] == 1
    students = store.list_students()
    assert len(students) == 1
    assert students[0]["class_no"] == "1-4"
    assert students[0]["phone4"] == "1234"


def test_upsert_rejects_rows_without_last4_and_duplicates(store):
    result = store.upsert_students([
        {"name": "홍길동", "school": "횡성고", "phone4": ""},
        {"name": "", "school": "횡성고", "phone4": "1234"},
        {"name": "김인재", "school": "횡성여고", "phone4": "5678"},
        {"name": "김인재", "school": "횡성여고", "phone4": "5678"},
    ])
    assert result["added"] == 1
    assert result["skipped"] == 3
    assert len(result["errors"]) == 3


def test_only_last4_storage(store):
    store.upsert_students([{"name": "홍길동", "school": "횡성고", "phone4": "010-1234-5678"}])
    student = store.list_students()[0]
    assert student["phone4"] == "5678"
    assert "12345678" not in str(student)


def test_find_student_requires_name_and_last4(store):
    store.upsert_students([
        {"name": "홍길동", "school": "횡성고", "phone4": "1234"},
        {"name": "홍길동", "school": "횡성여고", "phone4": "9999"},
    ])
    assert store.find_student("홍길동", "1234")["school"] == "횡성고"
    assert store.find_student("홍 길 동", "1234")["school"] == "횡성고"
    assert store.find_student("홍길동", "0000") is None
    assert store.find_student("없는사람", "1234") is None
    assert store.find_student("홍길동", "12") is None


def test_duplicate_name_and_last4_is_not_resolved(store):
    store.upsert_students([
        {"name": "김민수", "school": "A고", "phone4": "1111"},
        {"name": "김민수", "school": "B고", "phone4": "1111"},
    ])
    assert len(store.find_student_candidates("김민수", "1111")) == 2
    assert store.find_student("김민수", "1111") is None


def test_plan_is_per_student_and_per_week(store, two_students):
    a, b = two_students
    plan = tt.set_hours(ps.default_plan(), "2026-12-07", "1", "math", "마플")
    store.save_plan(a["id"], "2026-12-07", plan)

    loaded = store.get_plan(a["id"], "2026-12-07")
    assert loaded["timetable"]["week"]["mon"]["1"]["subject"] == "math"
    assert store.get_plan(b["id"], "2026-12-07") is None, "다른 학생 계획이 보이면 안 된다"
    assert store.get_plan(a["id"], "2026-12-14") is None, "다른 주는 따로"

    plan = tt.set_hours(plan, "2026-12-07", "1", "english", "워드")
    store.save_plan(a["id"], "2026-12-07", plan)
    assert store.get_plan(a["id"], "2026-12-07")["timetable"]["week"]["mon"]["1"]["subject"] == "english"


def test_get_plans_only_returns_saved_weeks(store, two_students):
    a, _ = two_students
    store.save_plan(a["id"], "2026-12-07", ps.default_plan())
    plans = store.get_plans(a["id"], ["2026-12-07", "2026-12-14"])
    assert list(plans) == ["2026-12-07"]


def test_fixed_schedule_attaches_to_other_weeks(store, two_students):
    a, b = two_students
    plan = tt.set_hours(ps.default_plan(), "2026-12-07", "1", "math", "마플")
    pinned = tt.pin(plan, "2026-12-07")
    store.save_plan(a["id"], "2026-12-07", pinned)

    other = store.get_plan_full(a["id"], "2027-01-04")
    assert tt.fixed(other)["until"] == "2027-02-28"
    assert tt.effective_hours(other, "2027-01-04")["1"]["subject"] == "math"
    # 다른 학생은 고정이 없다
    assert tt.fixed(store.get_plan_full(b["id"], "2027-01-04")) is None


def test_unpin_propagates_to_other_weeks(store, two_students):
    a, _ = two_students
    plan = tt.set_hours(ps.default_plan(), "2026-12-07", "1", "math", "마플")
    pinned = tt.pin(plan, "2026-12-07")
    store.save_plan(a["id"], "2026-12-07", pinned)
    store.save_fixed_schedule(a["id"], tt.fixed(pinned))
    assert tt.fixed(store.get_plan_full(a["id"], "2027-01-04"))

    loose = tt.unpin(store.get_plan_full(a["id"], "2026-12-07"))
    store.save_plan(a["id"], "2026-12-07", loose)
    store.save_fixed_schedule(a["id"], None)
    assert tt.fixed(store.get_plan_full(a["id"], "2027-01-04")) is None
    assert tt.fixed(store.get_plan_full(a["id"], "2026-12-07")) is None


def test_student_schedule_field_roundtrip(store, two_students):
    a, b = two_students
    store.save_default_schedule(a["id"], {"class_no": "1-3"})
    assert store.get_student(a["id"])["schedule"] == {"class_no": "1-3"}
    assert store.get_student(b["id"])["schedule"] == {}


# ── 교재 병 ─────────────────────────────────────────────────────────
def test_add_bottle_and_validation(store, two_students):
    a, _ = two_students
    bottle = store.add_bottle(a["id"], "math", "마플 수1", "문항", 600)
    assert bottle["total"] == 600 and bottle["remaining"] == 600
    for args, _needle in (
        (("math", "", "문항", 600), "교재 이름"),
        (("math", "마플", "문항", 0), "1 이상"),
        (("없는과목", "마플", "문항", 600), "과목"),
        (("math", "마플", "문항", "많이"), "숫자"),
    ):
        try:
            store.add_bottle(a["id"], *args)
            raise AssertionError(f"거부되어야 한다: {args}")
        except ValueError:
            pass


def test_bottle_deduction_reduces_remaining(store, student_with_bottles):
    student, math, english = (student_with_bottles["student"], student_with_bottles["math"],
                              student_with_bottles["english"])
    rows = {b["id"]: b for b in store.list_bottles(student["id"])}
    assert rows[math["id"]]["deducted"] == 75
    assert rows[math["id"]]["remaining"] == 525
    assert rows[math["id"]]["last_deduct"] == "2026-12-09"
    assert rows[english["id"]]["deducted"] == 0
    assert rows[english["id"]]["remaining"] == 400


def test_bottle_log_validation_and_cross_student(store, two_students):
    a, b = two_students
    bottle = store.add_bottle(a["id"], "math", "마플", "문항", 600)
    for amount in (0, -5, "x"):
        try:
            store.add_bottle_log(a["id"], bottle["id"], "2026-12-11", amount)
            raise AssertionError("0 이하는 거부")
        except ValueError:
            pass
    try:
        store.add_bottle_log(b["id"], bottle["id"], "2026-12-11", 5)
        raise AssertionError("다른 학생의 병에는 넣을 수 없다")
    except ValueError as exc:
        assert "이 학생의 교재 병이 아닙니다" in str(exc)


def test_delete_last_bottle_log(store, student_with_bottles):
    student, math = student_with_bottles["student"], student_with_bottles["math"]
    assert store.delete_last_bottle_log(student["id"], math["id"], "2026-12-09")
    rows = {b["id"]: b for b in store.list_bottles(student["id"])}
    assert rows[math["id"]]["deducted"] == 40
    assert store.delete_last_bottle_log(student["id"], math["id"], "2026-12-01") is None


def test_bottle_log_filters(store, student_with_bottles):
    student, math, english = (student_with_bottles["student"], student_with_bottles["math"],
                              student_with_bottles["english"])
    store.add_bottle_log(student["id"], english["id"], "2026-12-11", 12)
    assert len(store.list_bottle_logs(student["id"], bottle_id=math["id"])) == 2
    assert len(store.list_bottle_logs(student["id"], "2026-12-10", "2026-12-31")) == 1


def test_bottles_are_isolated_between_students(store, student_with_bottles, two_students):
    a = student_with_bottles["student"]
    b = two_students[1]
    store.add_bottle(b["id"], "english", "EBS", "지문", 60)
    a_bottles = store.list_bottles(a["id"])
    b_bottles = store.list_bottles(b["id"])
    assert {bottle["textbook"] for bottle in a_bottles} == {"마플 수1", "워드마스터"}
    assert {bottle["textbook"] for bottle in b_bottles} == {"EBS"}
    assert store.list_bottle_logs(b["id"]) == []


def test_pause_and_archive_bottle(store, two_students):
    a, _ = two_students
    bottle = store.add_bottle(a["id"], "math", "마플", "문항", 100)
    paused = store.pause_bottle(bottle["id"], "2026-12-13")
    assert paused["paused_until"] == "2026-12-13"
    assert store.clear_pause(bottle["id"])["paused_until"] == ""
    store.update_bottle(bottle["id"], archived=True)
    assert store.list_bottles(a["id"]) == []
    assert len(store.list_bottles(a["id"], include_archived=True)) == 1


# ── 하루 세션·설정 ──────────────────────────────────────────────────
def test_session_partial_upsert(store, two_students):
    a, b = two_students
    store.save_session(a["id"], "2026-12-11", started_at="09:12", start_deadline="09:00",
                       start_late=True, start_late_min=12)
    session = store.get_session(a["id"], "2026-12-11")
    assert session["started_at"] == "09:12" and session["start_late"] is True
    store.save_session(a["id"], "2026-12-11", closed_at="22:40", close_deadline="22:50",
                       close_late=False, close_pct=88)
    session = store.get_session(a["id"], "2026-12-11")
    assert session["started_at"] == "09:12", "부분 갱신은 시작 기록을 지우지 않는다"
    assert session["closed_at"] == "22:40" and session["close_pct"] == 88
    assert store.get_session(b["id"], "2026-12-11") is None
    assert store.list_sessions(a["id"], "2026-12-01", "2026-12-31")[0]["date"] == "2026-12-11"


def test_settings_defaults_and_save(store, two_students):
    a, b = two_students
    assert store.get_settings(a["id"])["start_time"] == "09:00"
    store.save_settings(a["id"], {"start_time": "08:40", "close_time": "23:00"})
    conf = store.get_settings(a["id"])
    assert conf["start_time"] == "08:40" and conf["close_time"] == "23:00"
    assert store.get_settings(b["id"])["start_time"] == "09:00", "학생별 설정"


def test_deactivate_missing_keeps_rows(store, two_students):
    a, b = two_students
    hidden = store.deactivate_missing([a["id"]])
    assert hidden == 1
    assert [s["name"] for s in store.list_students()] == ["홍길동"]
    assert len(store.list_students(active_only=False)) == 2, "삭제하지 않고 숨기기만"


def test_phone_stored_is_four_digits_only():
    assert only_last4("010-1234-5678") == "5678"
    assert only_last4("5678") == "5678"
    assert only_last4(5678) == "5678"
    assert only_last4("12") == ""


# ── 수기 등록 ───────────────────────────────────────────────────────
def test_add_student_registers_one(store):
    saved = store.add_student({"name": "박산", "school": "횡성고", "grade": "고2",
                               "class_no": "2-1", "phone4": "3456", "note": "주말 자습"})
    assert saved["name"] == "박산" and saved["phone4"] == "3456"
    assert saved["active"] is True and saved["note"] == "주말 자습"
    assert [s["name"] for s in store.list_students()] == ["박산"]
    assert store.find_student("박 산", "3456")["id"] == saved["id"], "등록하자마자 본인확인이 된다"


def test_add_student_refuses_bad_input_without_saving(store):
    for bad in ({"name": "", "phone4": "1234"},
                {"name": "김인재", "phone4": "12"},
                {"name": "김인재", "phone4": "010-1234-5678"}):
        try:
            store.add_student(bad)
            raise AssertionError(f"거부되어야 한다: {bad}")
        except ValueError:
            pass
    assert store.list_students(active_only=False) == []


def test_add_student_refuses_duplicates_and_keeps_existing(store):
    store.add_student({"name": "홍길동", "school": "횡성고", "grade": "고1",
                       "class_no": "1-3", "phone4": "1234"})
    try:
        store.add_student({"name": "홍 길동", "school": "횡성고", "grade": "고3", "phone4": "9999"})
        raise AssertionError("같은 이름·학교는 거부")
    except ValueError as exc:
        assert "이미 명부에 있는 학생" in str(exc)
    students = store.list_students(active_only=False)
    assert len(students) == 1 and students[0]["grade"] == "고1", "기존 학생을 덮어쓰지 않는다"

    try:
        store.add_student({"name": "홍길동", "school": "다른고", "phone4": "1234"})
        raise AssertionError("이름+뒤 4자리 중복은 거부")
    except ValueError as exc:
        assert "뒤 4자리가 같은" in str(exc)
    assert len(store.list_students(active_only=False)) == 1


def test_add_student_allows_same_name_in_other_school_with_other_last4(store):
    store.add_student({"name": "홍길동", "school": "횡성고", "phone4": "1234"})
    store.add_student({"name": "홍길동", "school": "횡성여고", "phone4": "9999"})
    assert len(store.list_students()) == 2


# ── 개별 삭제 ───────────────────────────────────────────────────────
def _fill_student(store, student):
    store.save_plan(student["id"], "2026-12-07", ps.default_plan())
    store.save_fixed_schedule(student["id"], None)
    store.save_session(student["id"], "2026-12-10", started_at="09:05", closed_at="22:40")
    store.save_settings(student["id"], {"start_time": "08:30"})


def test_delete_student_removes_student_and_every_related_row(store, student_with_bottles, two_students):
    student = student_with_bottles["student"]
    other = two_students[1]
    _fill_student(store, student)
    store.save_plan(other["id"], "2026-12-07", ps.default_plan())

    counts = store.related_counts(student["id"])
    assert counts == {"bottle_logs": 2, "bottles": 2, "week_plans": 1,
                      "day_sessions": 1, "fixed_schedules": 1, "settings": 1}

    result = store.delete_student(student["id"])
    assert result["student"]["name"] == "홍길동"
    assert result["total"] == sum(counts.values()) == 8

    assert store.get_student(student["id"]) is None
    assert store.list_bottles(student["id"], include_archived=True) == []
    assert store.list_bottle_logs(student["id"]) == []
    assert store.list_sessions(student["id"]) == []
    assert store.get_plan(student["id"], "2026-12-07") is None
    assert store.get_fixed_schedule(student["id"]) == (False, None)
    assert store.related_counts(student["id"]) == dict.fromkeys(counts, 0)

    # 다른 학생 기록은 그대로
    assert store.get_student(other["id"])["name"] == "김인재"
    assert store.get_plan(other["id"], "2026-12-07") is not None
    assert [s["name"] for s in store.list_students()] == ["김인재"]


def test_delete_student_twice_is_refused(store, two_students):
    student = two_students[0]
    store.delete_student(student["id"])
    try:
        store.delete_student(student["id"])
        raise AssertionError("이미 지운 학생은 거부")
    except ValueError as exc:
        assert "찾지 못했습니다" in str(exc)


def test_delete_student_needs_an_id(store):
    for value in ("", None, "없는-id"):
        try:
            store.delete_student(value)
            raise AssertionError("거부되어야 한다")
        except ValueError:
            pass
