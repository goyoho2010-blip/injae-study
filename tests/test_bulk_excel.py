"""여러 학생 학습플랜 일괄 업로드 — 시트 이름 매칭·미리보기·적용(모델) + 원장 화면(AppTest)."""

from __future__ import annotations

import io
import sys
from datetime import date
from pathlib import Path

import openpyxl
import pytest

import plan_service as ps
import timetable as tt
import weekly as wk
import weekly_excel as wkex

ROOT = Path(__file__).resolve().parents[1]
AppTest = pytest.importorskip("streamlit.testing.v1").AppTest

TODAY = date(2026, 12, 14)          # 월요일
WEEK = "2026-12-14"


# ── 도우미 ───────────────────────────────────────────────────────────
def _cells(book: str = "마플수능기출") -> dict:
    cells = wk.set_cell({}, "mon", "09:00", "math", book, "30문항", 30, "문항")
    cells = wk.set_cell(cells, "tue", "13:00", "english", "자이스토리 영어 독해 기본", "4지문", 4, "지문")
    cells = wk.set_cell(cells, "sat", "10:00", "korean", "마더텅 수능기출", "20문항", 20, "문항")
    return cells


def _sheet(wb, title: str, cells: dict | None = None, week: date | None = TODAY):
    """학생 시트 한 장 — 앱 양식과 같은 입력 표로 그린다."""
    ws = wb.create_sheet(title)
    wkex._fill_input_sheet(ws, cells if cells is not None else {}, week, False)
    return ws


def _bulk_bytes(entries, template: bool = True) -> bytes:
    """[(시트명, cells, week), ...] → 여러 시트가 든 엑셀 한 벌."""
    if template:
        wb = openpyxl.load_workbook(io.BytesIO(wkex.template_bytes()))
    else:
        wb = openpyxl.Workbook()
        wb.remove(wb.active)
    for title, cells, week in entries:
        _sheet(wb, title, cells, week)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _by_sheet(parsed: dict) -> dict:
    return {row["sheet"]: row for row in parsed["sheets"]}


def _students(store) -> dict:
    return {s["name"] + "|" + s["school"]: s for s in store.list_students(active_only=False)}


# ── 매칭: 이름·이름_학교·이름(학교)·이름 학교 ──────────────────────
@pytest.mark.parametrize("title", [
    "김인재", "김인재_횡성여고", "김인재(횡성여고)", "김인재 횡성여고",
    "김인재(횡성여고등학교)", "김인재_횡성여고등학교", "김 인재",
])
def test_sheet_name_forms_match_the_student(store, two_students, title):
    student = two_students[1]
    data = _bulk_bytes([(title, _cells(), TODAY)])
    parsed = wkex.parse_bulk_workbook(data, store.list_students(active_only=False), default_week=TODAY)
    assert parsed["ok"] and not parsed["error"]
    assert parsed["counts"]["apply"] == 1, parsed["sheets"]
    assert parsed["counts"]["check"] == 0
    row = parsed["sheets"][0]
    assert row["student_id"] == student["id"]
    assert row["status"] == wkex.BULK_APPLY and row["ok"] is True
    assert "김인재" in row["student_label"] and "횡성여고" in row["student_label"]
    assert row["count"] == 3 and row["week_start"] == TODAY
    assert row["week_label"] == ps.week_label(TODAY)


def test_template_sheet_names_are_recognised():
    for name in wkex.SHEET_NAMES:
        assert wkex.is_template_sheet(name)
    assert wkex.is_template_sheet("학습플랜 입력")
    assert wkex.is_template_sheet("학습플랜_입력 (2)")
    assert not wkex.is_template_sheet("홍길동")
    assert not wkex.is_template_sheet("홍길동_횡성고")


# ── 양식 기본 시트 · 빈 시트는 건너뛴다 ──────────────────────────────
def test_template_sheets_and_empty_sheets_are_skipped(store, two_students):
    wb = openpyxl.load_workbook(io.BytesIO(wkex.template_bytes()))
    wb.create_sheet("빈시트")
    _sheet(wb, "홍길동", _cells(), TODAY)
    out = io.BytesIO()
    wb.save(out)
    parsed = wkex.parse_bulk_workbook(out.getvalue(), store.list_students(active_only=False),
                                       default_week=TODAY)
    assert parsed["skipped_templates"] == list(wkex.SHEET_NAMES)
    assert [r["sheet"] for r in parsed["sheets"]] == ["빈시트", "홍길동"]
    empty = _by_sheet(parsed)["빈시트"]
    assert empty["status"] == wkex.BULK_SKIP and empty["reason"] == "빈 시트"
    assert parsed["counts"] == {"apply": 1, "skip": 1, "check": 0, "total": 2}
    # 양식의 '학습플랜_입력'에 든 샘플은 학생 시트로 취급하지 않는다
    assert all(r["sheet"] != wkex.SHEET_INPUT for r in parsed["sheets"])


# ── 명부에 없는 이름은 적용하지 않고 목록으로 보고 ──────────────────
def test_unknown_name_sheet_is_reported_not_applied(store, two_students):
    data = _bulk_bytes([("학생Z", _cells(), TODAY)])
    parsed = wkex.parse_bulk_workbook(data, store.list_students(active_only=False), default_week=TODAY)
    row = parsed["sheets"][0]
    assert row["status"] == wkex.BULK_SKIP
    assert "명부에 없는 이름" in row["reason"]
    assert row["student_id"] == "" and row["ok"] is False
    assert parsed["counts"] == {"apply": 0, "skip": 1, "check": 0, "total": 1}
    assert wkex.apply_bulk_plan(store, parsed["sheets"])["applied"] == 0


# ── 동명이인 ─────────────────────────────────────────────────────────
def _add_homonym(store) -> dict:
    store.upsert_students([{"name": "홍길동", "school": "원주고", "grade": "고2",
                            "class_no": "2-2", "phone4": "9999"}])
    return _students(store)["홍길동|원주고"]


def test_homonym_sheet_without_school_is_needs_check(store, two_students):
    other = _add_homonym(store)
    data = _bulk_bytes([("홍길동", _cells(), TODAY)])
    parsed = wkex.parse_bulk_workbook(data, store.list_students(active_only=False), default_week=TODAY)
    row = parsed["sheets"][0]
    assert row["status"] == wkex.BULK_CHECK
    assert "같은 이름" in row["reason"] and "2명" in row["reason"]
    assert "이름_학교" in row["reason"]
    assert parsed["counts"] == {"apply": 0, "skip": 0, "check": 1, "total": 1}
    assert wkex.apply_bulk_plan(store, parsed["sheets"])["applied"] == 0
    assert store.get_plan(two_students[0]["id"], WEEK) is None
    assert store.get_plan(other["id"], WEEK) is None


def test_homonym_sheet_with_school_picks_the_right_student(store, two_students):
    other = _add_homonym(store)
    data = _bulk_bytes([("홍길동_원주고", _cells("개념원리"), TODAY)])
    parsed = wkex.parse_bulk_workbook(data, store.list_students(active_only=False), default_week=TODAY)
    row = parsed["sheets"][0]
    assert row["status"] == wkex.BULK_APPLY
    assert row["student_id"] == other["id"]
    assert "원주고" in row["student_label"]


def test_homonym_sheet_with_unknown_school_is_needs_check(store, two_students):
    _add_homonym(store)
    data = _bulk_bytes([("홍길동_춘천고", _cells(), TODAY)])
    parsed = wkex.parse_bulk_workbook(data, store.list_students(active_only=False), default_week=TODAY)
    row = parsed["sheets"][0]
    assert row["status"] == wkex.BULK_CHECK
    assert "춘천고" in row["reason"] and "명부 학교" in row["reason"]
    assert row["student_id"] == ""


# ── 같은 학생에게 두 시트가 걸리면 모두 확인 필요 ───────────────────
def test_two_sheets_for_the_same_student_are_both_needs_check(store, two_students):
    data = _bulk_bytes([("홍길동", _cells(), TODAY), ("홍길동_횡성고", _cells(), TODAY)])
    parsed = wkex.parse_bulk_workbook(data, store.list_students(active_only=False), default_week=TODAY)
    assert parsed["counts"] == {"apply": 0, "skip": 0, "check": 2, "total": 2}
    for row in parsed["sheets"]:
        assert row["status"] == wkex.BULK_CHECK and row["ok"] is False
        assert "2장" in row["reason"]
    assert wkex.apply_bulk_plan(store, parsed["sheets"])["applied"] == 0
    assert store.get_plan(two_students[0]["id"], WEEK) is None


# ── 혼합 파일: 적용 예정·건너뜀·확인 필요가 함께 ────────────────────
def test_mixed_workbook_counts_each_status(store, two_students):
    data = _bulk_bytes([
        ("홍길동", _cells(), TODAY),
        ("김인재(횡성여고)", _cells(), TODAY),
        ("없는학생", _cells(), TODAY),
        ("김인재_원주고", _cells(), TODAY),
    ])
    parsed = wkex.parse_bulk_workbook(data, store.list_students(active_only=False), default_week=TODAY)
    rows = _by_sheet(parsed)
    assert rows["홍길동"]["status"] == wkex.BULK_APPLY
    assert rows["김인재(횡성여고)"]["status"] == wkex.BULK_APPLY
    assert rows["없는학생"]["status"] == wkex.BULK_SKIP
    assert rows["김인재_원주고"]["status"] == wkex.BULK_CHECK
    assert parsed["counts"] == {"apply": 2, "skip": 1, "check": 1, "total": 4}
    assert parsed["skipped_templates"] == list(wkex.SHEET_NAMES)


# ── 적용 주: 시트에 적힌 주, 없으면 화면에서 고른 주 ────────────────
def test_sheet_without_week_uses_default_week(store, two_students):
    data = _bulk_bytes([("홍길동", _cells(), None)])
    students = store.list_students(active_only=False)
    parsed = wkex.parse_bulk_workbook(data, students, default_week=TODAY)
    row = parsed["sheets"][0]
    assert row["status"] == wkex.BULK_APPLY
    assert row["week_start"] == TODAY and row["week_from_sheet"] is False

    no_default = wkex.parse_bulk_workbook(data, students, default_week=None)
    assert no_default["sheets"][0]["status"] == wkex.BULK_CHECK
    assert "적용 주를 알 수 없습니다" in no_default["sheets"][0]["reason"]


def test_sheet_week_wins_over_default_week(store, two_students):
    next_week = date(2026, 12, 21)
    data = _bulk_bytes([("홍길동", _cells(), next_week)])
    parsed = wkex.parse_bulk_workbook(data, store.list_students(active_only=False), default_week=TODAY)
    assert parsed["sheets"][0]["week_start"] == next_week and parsed["sheets"][0]["week_from_sheet"] is True


# ── 양식 그대로(샘플)·양식 오류·빈 계획은 확인 필요 ────────────────
def test_sample_left_sheet_needs_check(store, two_students):
    data = _bulk_bytes([("홍길동", wkex.sample_cells(False), TODAY)])
    parsed = wkex.parse_bulk_workbook(data, store.list_students(active_only=False), default_week=TODAY)
    row = parsed["sheets"][0]
    assert row["status"] == wkex.BULK_CHECK
    assert "샘플" in row["reason"]
    assert row["sample_left"] is True


def test_broken_sheet_needs_check_with_reason(store, two_students):
    wb = openpyxl.load_workbook(io.BytesIO(wkex.template_bytes()))
    ws = wb.create_sheet("홍길동")
    ws["A1"] = "표가 아닌 메모"
    out = io.BytesIO()
    wb.save(out)
    parsed = wkex.parse_bulk_workbook(out.getvalue(), store.list_students(active_only=False),
                                       default_week=TODAY)
    row = parsed["sheets"][0]
    assert row["status"] == wkex.BULK_CHECK
    assert "양식 오류" in row["reason"]
    assert row["student_id"] == two_students[0]["id"]


def test_blank_plan_sheet_needs_check(store, two_students):
    data = _bulk_bytes([("홍길동", {}, TODAY)])
    parsed = wkex.parse_bulk_workbook(data, store.list_students(active_only=False), default_week=TODAY)
    row = parsed["sheets"][0]
    assert row["status"] == wkex.BULK_CHECK
    assert "채운 학습 칸이 없습니다" in row["reason"]
    assert row["count"] == 0


def test_fixed_cell_is_restored_in_bulk_sheet(store, two_students):
    wb = openpyxl.load_workbook(io.BytesIO(wkex.template_bytes()))
    ws = _sheet(wb, "홍길동", _cells(), TODAY)
    ws.cell(row=6, column=2, value="게임")         # 월 AM 8 = VOCA 고정 칸
    out = io.BytesIO()
    wb.save(out)
    parsed = wkex.parse_bulk_workbook(out.getvalue(), store.list_students(active_only=False),
                                       default_week=TODAY)
    row = parsed["sheets"][0]
    assert row["status"] == wkex.BULK_APPLY
    assert wk.cell_text(row["cells"]["mon"]["08:00"]) == "VOCA"
    assert row["fixed_changed"] == ["월 AM 8"]
    assert any("고정 칸" in notice for notice in row["notices"])


def test_hidden_student_sheet_needs_check(store, two_students):
    student = two_students[0]
    store.deactivate_missing([])          # 명부 전체를 숨김 상태로
    data = _bulk_bytes([("홍길동", _cells(), TODAY)])
    parsed = wkex.parse_bulk_workbook(data, store.list_students(active_only=False), default_week=TODAY)
    row = parsed["sheets"][0]
    assert row["status"] == wkex.BULK_CHECK
    assert "숨김" in row["reason"]


def test_broken_file_is_reported_not_raised(store, two_students):
    parsed = wkex.parse_bulk_workbook(b"broken", store.list_students(active_only=False), default_week=TODAY)
    assert parsed["ok"] is False and "엑셀 파일을 열 수 없습니다" in parsed["error"]
    assert parsed["sheets"] == []


# ── 미리보기 변경점 · 적용(작성 중, 확정 풀림, 고정 유지) ─────────────
def test_preview_shows_diff_against_current_plan(store, two_students):
    student = two_students[0]
    existing_cells = wk.set_cell({}, "mon", "09:00", "math", "마플수능기출", "30문항", 30, "문항")
    plan = ps.normalize_plan({})
    plan["weekly"] = {"status": wk.STATUS_CONFIRMED, "confirmed_at": "2026-12-13T10:00:00",
                      "cells": existing_cells, "links": {}}
    store.save_plan(student["id"], TODAY, plan)

    data = _bulk_bytes([("홍길동", _cells(), TODAY)])
    parsed = wkex.parse_bulk_workbook(data, store.list_students(active_only=False), default_week=TODAY)
    existing = store.plans_bulk([student["id"]], [TODAY])
    preview = wkex.bulk_preview(parsed["sheets"], existing)
    row = preview[0]
    assert row["was_confirmed"] is True
    assert row["diff"]["added"] == 2 and row["diff"]["changed"] == 0 and row["diff"]["removed"] == 0
    assert "새로 2" in row["diff_text"]

    # 적용 전에는 저장되지 않는다
    assert store.get_plan(student["id"], WEEK)["weekly"]["status"] == wk.STATUS_CONFIRMED
    result = wkex.apply_bulk_plan(store, preview, existing=existing)
    assert result == {"applied": 1, "failed": []}
    saved = store.get_plan(student["id"], WEEK)
    assert saved["weekly"]["status"] == wk.STATUS_DRAFT
    assert saved["weekly"]["confirmed_at"] == ""
    assert saved["weekly"]["cells"]["mon"]["09:00"]["textbook"] == "마플수능기출"
    assert saved["weekly"]["cells"]["tue"]["13:00"]["textbook"] == "자이스토리 영어 독해 기본"
    assert saved["weekly"]["cells"]["sat"]["10:00"]["qty"] == 20


def test_bulk_apply_only_touches_apply_rows_and_keeps_fixed(store, two_students):
    student, other = two_students
    fixed_plan = tt.pin(tt.set_hours(ps.default_plan(), WEEK, "1", "math", "마플 수1"), WEEK)
    store.save_fixed_schedule(student["id"], fixed_plan["timetable"]["fixed"])

    data = _bulk_bytes([
        ("홍길동", _cells(), TODAY),
        ("김인재_원주고", _cells(), TODAY),       # 확인 필요 — 적용하지 않는다
    ])
    parsed = wkex.parse_bulk_workbook(data, store.list_students(active_only=False), default_week=TODAY)
    existing = store.plans_bulk([student["id"]], [TODAY])
    preview = wkex.bulk_preview(parsed["sheets"], existing)
    result = wkex.apply_bulk_plan(store, preview, existing=existing)
    assert result["applied"] == 1

    saved = store.get_plan_full(student["id"], TODAY)
    assert saved["weekly"]["status"] == wk.STATUS_DRAFT
    assert saved["weekly"]["cells"]["mon"]["09:00"]["textbook"] == "마플수능기출"
    assert saved["timetable"]["fixed"] is not None, "📌 고정은 적용 뒤에도 남는다"
    assert store.get_plan(other["id"], WEEK) is None, "확인 필요 시트는 저장하지 않는다"
    # 다른 주는 그대로다
    assert store.get_plan(student["id"], date(2026, 12, 21)) is None


def test_two_students_apply_in_one_batch(store, two_students):
    data = _bulk_bytes([("홍길동", _cells(), TODAY), ("김인재", _cells("개념원리"), TODAY)])
    parsed = wkex.parse_bulk_workbook(data, store.list_students(active_only=False), default_week=TODAY)
    result = wkex.apply_bulk_plan(store, parsed["sheets"])
    assert result == {"applied": 2, "failed": []}
    assert store.get_plan(two_students[0]["id"], WEEK)["weekly"]["cells"]["mon"]["09:00"]["textbook"] == "마플수능기출"
    assert store.get_plan(two_students[1]["id"], WEEK)["weekly"]["cells"]["mon"]["09:00"]["textbook"] == "개념원리"


# ── 원장 화면(AppTest) ──────────────────────────────────────────────
@pytest.fixture()
def app_env(tmp_path, monkeypatch):
    data_dir = tmp_path / "bulk-data"
    monkeypatch.setenv("INJAE_DATA_DIR", str(data_dir))
    monkeypatch.setenv("APP_PASSWORD", "2580")
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-14T08:50:00")
    sys.path.insert(0, str(ROOT))
    from storage import Store

    store = Store(data_dir=str(data_dir))
    store.upsert_students([
        {"name": "홍길동", "school": "횡성고", "grade": "고1", "class_no": "1-3", "phone4": "1234"},
        {"name": "김인재", "school": "횡성여고", "grade": "고2", "class_no": "2-1", "phone4": "5678"},
    ])
    return store


def _app():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.run()
    return at


def _admin(at, password="2580"):
    at.query_params["mode"] = "admin"
    at.run()
    at.text_input(key="study_admin_pw").set_value(password)
    at.button(key="FormSubmitter:study_admin_gate-🔐 관리자 화면 열기").click().run()
    return at


def _texts(at) -> str:
    parts = [m.value or "" for m in at.markdown]
    parts += [s.value or "" for s in at.success]
    parts += [w.value or "" for w in at.warning]
    parts += [e.value or "" for e in at.error]
    parts += [c.value or "" for c in at.caption]
    return " ".join(parts)


def test_admin_has_bulk_upload_tab_with_guide(app_env):
    at = _admin(_app())
    assert not at.exception
    assert "📥 학습플랜 일괄 업로드" in [t.label for t in at.tabs]
    texts = _texts(at)
    assert "여러 학생 학습플랜 일괄 업로드" in texts
    assert "시트 이름을 학생 이름으로 적어 주세요" in texts
    assert "동명이인이면 이름_학교로 적어 주세요" in texts
    assert "학습플랜_입력·안내문_주의사항·참고_교재목록·샘플시간표" in texts
    assert at.file_uploader(key="bulk_xlsx_up_0")


def test_admin_bulk_preview_then_apply_keeps_draft(app_env):
    store = app_env
    students = _students(store)
    hong, kim = students["홍길동|횡성고"], students["김인재|횡성여고"]

    at = _admin(_app())
    data = _bulk_bytes([
        ("홍길동", _cells(), TODAY),
        ("김인재(횡성여고)", _cells("개념원리"), TODAY),
        ("없는학생", _cells(), TODAY),
    ])
    at.file_uploader(key="bulk_xlsx_up_0").set_value(("학습플랜_모음.xlsx", data, wkex.MIME_XLSX))
    at.run()
    assert not at.exception

    metrics = {m.label: m.value for m in at.metric}
    assert metrics.get("적용 예정") == "2명"
    assert metrics.get("건너뜀") == "1명"
    assert metrics.get("확인 필요") == "0명"
    texts = _texts(at)
    assert "양식 기본 시트라 건너뜀" in texts
    assert "명부에 없는 이름" in texts
    # 적용 전에는 저장되지 않는다
    assert store.get_plan(hong["id"], WEEK) is None
    assert store.get_plan(kim["id"], WEEK) is None
    assert at.button(key="bulk_xlsx_apply_0").disabled is True
    assert at.checkbox(key="bulk_xlsx_confirm_0")

    at.checkbox(key="bulk_xlsx_confirm_0").set_value(True).run()
    at.button(key="bulk_xlsx_apply_0").click().run()
    assert not at.exception

    saved_hong = store.get_plan(hong["id"], WEEK)
    saved_kim = store.get_plan(kim["id"], WEEK)
    assert saved_hong["weekly"]["status"] == wk.STATUS_DRAFT
    assert saved_hong["weekly"]["cells"]["mon"]["09:00"]["textbook"] == "마플수능기출"
    assert saved_kim["weekly"]["status"] == wk.STATUS_DRAFT
    assert saved_kim["weekly"]["cells"]["mon"]["09:00"]["textbook"] == "개념원리"
    assert saved_hong["weekly"]["confirmed_at"] == ""

    texts = _texts(at)
    assert "일괄 적용 완료" in texts
    assert "적용 2명" in texts and "건너뜀 1" in texts and "확인 필요 0" in texts
    assert at.file_uploader(key="bulk_xlsx_up_1")          # 적용 뒤 업로더가 비워진다


def test_admin_bulk_shows_needs_check_without_apply_button(app_env):
    store = app_env
    at = _admin(_app())
    data = _bulk_bytes([("홍길동", _cells(), TODAY), ("홍길동_횡성고", _cells(), TODAY)])
    at.file_uploader(key="bulk_xlsx_up_0").set_value(("학습플랜_모음.xlsx", data, wkex.MIME_XLSX))
    at.run()
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics.get("적용 예정") == "0명"
    assert metrics.get("확인 필요") == "2명"
    assert any("같은 학생에게 시트가" in (w.value or "") for w in at.warning)
    assert not any("bulk_xlsx_apply" in (b.key or "") for b in at.button)
    assert store.get_plan(_students(store)["홍길동|횡성고"]["id"], WEEK) is None
