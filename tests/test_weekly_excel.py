"""학습플랜 엑셀 양식 — 생성·읽기·적용(모델) + 학생·원장 화면(AppTest)."""

from __future__ import annotations

import io
import sys
from datetime import date
from pathlib import Path

import openpyxl
import pytest

import plan_service as ps
import weekly as wk
import weekly_excel as wkex

ROOT = Path(__file__).resolve().parents[1]
AppTest = pytest.importorskip("streamlit.testing.v1").AppTest

TODAY = date(2026, 12, 14)          # 월요일
WEEK = "2026-12-14"
NEXT_WEEK = "2026-12-21"


def _cells() -> dict:
    cells = wk.set_cell({}, "mon", "09:00", "math", "마플수능기출", "30문항", 30, "문항")
    cells = wk.set_cell(cells, "mon", "09:00", "math", "마플수능기출", "30문항", 30, "문항")
    cells = wk.set_cell(cells, "tue", "13:00", "english", "자이스토리 영어 독해 기본", "4지문", 4, "지문")
    cells = wk.set_cell(cells, "sat", "10:00", "korean", "마더텅 수능기출", "20문항", 20, "문항")
    return cells


# ── 양식 만들기 ──────────────────────────────────────────────────────
def test_template_has_four_sheets_and_opens_on_input():
    wb = openpyxl.load_workbook(io.BytesIO(wkex.template_bytes()))
    assert wb.sheetnames == [wkex.SHEET_INPUT, wkex.SHEET_GUIDE, wkex.SHEET_BOOKS, wkex.SHEET_SAMPLE]
    assert wb.active.title == wkex.SHEET_INPUT


def test_input_sheet_keeps_17_rows_and_7_day_columns():
    wb = openpyxl.load_workbook(io.BytesIO(wkex.template_bytes()))
    ws = wb[wkex.SHEET_INPUT]
    header = next(r for r in range(1, 15)
                  if [ws.cell(row=r, column=c).value for c in range(2, 9)] == list(wk.DAY_LABELS))
    assert ws.cell(row=header, column=1).value == "시간"
    labels = [ws.cell(row=header + 1 + i, column=1).value for i in range(len(wk.ROWS))]
    assert labels == [row["label"] for row in wk.ROWS]
    assert labels[0] == "AM 8" and labels[-1] == "PM 12(밤)"


def test_input_sheet_marks_fixed_cells_with_their_own_colours():
    wb = openpyxl.load_workbook(io.BytesIO(wkex.template_bytes()))
    ws = wb[wkex.SHEET_INPUT]
    header = 5
    rows = {ws.cell(row=header + 1 + i, column=1).value: header + 1 + i for i in range(len(wk.ROWS))}
    mon_voca = ws.cell(row=rows["AM 8"], column=2)
    mon_lunch = ws.cell(row=rows["AM 12(낮)"], column=2)
    mon_injae = ws.cell(row=rows["PM 6"], column=2)
    mon_free = ws.cell(row=rows["PM 11"], column=2)
    assert mon_voca.value == "VOCA" and mon_voca.fill.fgColor.rgb.endswith(wkex.C_VOCA)
    assert mon_lunch.value == "점심" and mon_lunch.fill.fgColor.rgb.endswith(wkex.C_MEAL)
    assert mon_injae.value == "인재관" and mon_injae.fill.fgColor.rgb.endswith(wkex.C_INJAE)
    assert mon_free.value is None
    # 토·일 머리글은 흰 글자가 보이도록 진한 색
    assert ws.cell(row=header, column=7).fill.fgColor.rgb.endswith(wkex.C_SAT)


def test_template_writes_the_week_and_file_name():
    data = wkex.template_bytes(_cells(), TODAY)
    parsed = wkex.parse_plan_workbook(data)
    assert parsed["week_start"] == TODAY
    wb = openpyxl.load_workbook(io.BytesIO(data))
    assert wb[wkex.SHEET_INPUT].cell(row=3, column=1).value.startswith("적용 주")
    assert wkex.file_name(TODAY) == "인재관_9to10_학습플랜_2026-12-14.xlsx"
    assert wkex.file_name(None) == "인재관_9to10_학습플랜.xlsx"


def test_template_from_existing_cells_roundtrips_without_sample_notice():
    cells = _cells()
    parsed = wkex.parse_plan_workbook(wkex.template_bytes(cells, TODAY))
    assert parsed["ok"] and not parsed["errors"]
    assert wkex._custom_only(parsed["cells"]) == wkex._custom_only(cells)
    assert parsed["sample_left"] is False
    assert parsed["count"] == 3


def test_default_template_is_the_sample_and_says_so():
    parsed = wkex.parse_plan_workbook(wkex.template_bytes())
    assert parsed["ok"] and parsed["count"] == len(wkex.SAMPLE_BALANCED)
    assert parsed["sample_left"] is True
    assert any("샘플" in notice for notice in parsed["notices"])


def test_sample_cells_parse_into_all_six_subjects():
    summary = wk.summary(wkex.sample_cells(False))
    used = {sid for sid, minutes in summary["per_subject"].items() if minutes}
    assert used == set(ps.SUBJECT_IDS)
    senior = wk.summary(wkex.sample_cells(True))
    assert senior["minutes"] > 0
    assert senior["per_subject"]["math"] > summary["per_subject"]["math"]


# ── 읽기: 문제 있는 파일 ────────────────────────────────────────────
def _mutate(data: bytes, fn) -> bytes:
    wb = openpyxl.load_workbook(io.BytesIO(data))
    fn(wb)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_missing_sheet_name_is_reported():
    data = _mutate(wkex.template_bytes(), lambda wb: wb[wkex.SHEET_INPUT].title.__class__)
    wb = openpyxl.load_workbook(io.BytesIO(wkex.template_bytes()))
    wb[wkex.SHEET_INPUT].title = "표1"
    out = io.BytesIO()
    wb.save(out)
    parsed = wkex.parse_plan_workbook(out.getvalue())
    assert parsed["ok"] is False and parsed["cells"] is None
    assert any("학습플랜_입력" in error for error in parsed["errors"])


def test_missing_day_column_is_reported():
    def drop_sunday(wb):
        wb[wkex.SHEET_INPUT].cell(row=5, column=8, value="휴무")

    parsed = wkex.parse_plan_workbook(_mutate(wkex.template_bytes(), drop_sunday))
    assert parsed["ok"] is False
    assert any("일" in error for error in parsed["errors"])


def test_missing_time_row_is_reported():
    def blank_row(wb):
        ws = wb[wkex.SHEET_INPUT]
        ws.cell(row=22, column=1).value = None         # PM 12(밤) 줄

    parsed = wkex.parse_plan_workbook(_mutate(wkex.template_bytes(), blank_row))
    assert parsed["ok"] is False
    assert any("PM 12(밤)" in error for error in parsed["errors"])


def test_wrong_file_is_reported_not_raised():
    parsed = wkex.parse_plan_workbook(b"this is not a workbook")
    assert parsed["ok"] is False and parsed["errors"]


def test_fixed_cell_tampering_is_restored_and_reported():
    def tamper(wb):
        ws = wb[wkex.SHEET_INPUT]
        ws.cell(row=6, column=2, value="게임")         # 월 AM 8 = VOCA
        ws.cell(row=22, column=2, value="야식")        # 월 PM 12(밤)은 자유 칸

    parsed = wkex.parse_plan_workbook(_mutate(wkex.template_bytes(), tamper))
    assert parsed["ok"]
    assert wk.cell_text(parsed["cells"]["mon"]["08:00"]) == "VOCA"
    assert parsed["fixed_changed"] == ["월 AM 8"]
    assert any("고정 칸" in notice for notice in parsed["notices"])
    assert "야식" in wk.cell_text(parsed["cells"]["mon"]["24:00"])


def test_day_and_time_headers_accept_loose_spellings():
    def respell(wb):
        ws = wb[wkex.SHEET_INPUT]
        for column, label in zip(range(2, 9), ("월요일", "화", "수", "목", "금", "토", "일")):
            ws.cell(row=5, column=column, value=label)
        ws.cell(row=6, column=1, value="08:00")
        ws.cell(row=7, column=1, value="am 9")
        ws.cell(row=8, column=1, value="오전 10시")

    parsed = wkex.parse_plan_workbook(_mutate(wkex.template_bytes(), respell))
    assert parsed["ok"], parsed["errors"]
    assert parsed["count"] == len(wkex.SAMPLE_BALANCED)


def test_time_key_and_day_key_aliases():
    assert wkex.time_key("AM 8") == "08:00"
    assert wkex.time_key("am8") == "08:00"
    assert wkex.time_key("08:00") == "08:00"
    assert wkex.time_key("8:00~9:00") == "08:00"
    assert wkex.time_key("오전 8시") == "08:00"
    assert wkex.time_key("PM 1") == "13:00"
    assert wkex.time_key("AM 12(낮)") == "12:00"
    assert wkex.time_key("PM 12(밤)") == "24:00"
    assert wkex.time_key("24:00") == "24:00"
    assert wkex.time_key("점심") == "" and wkex.time_key("") == ""
    assert wkex.day_key("월") == "mon" and wkex.day_key("월요일") == "mon"
    assert wkex.day_key("MON") == "mon" and wkex.day_key("시간") == ""


def test_school_subject_names_are_understood():
    assert wk.parse_text("통합사회 · EBS 수능기출 코어 통합사회 · 10문항")["subject"] == "inquiry1"
    assert wk.parse_text("통과 · 자이스토리 통합과학 · 8문항")["subject"] == "inquiry2"
    assert wk.parse_text("수학 · 마플수능기출 · 20문항")["subject"] == "math"


def test_blank_plan_is_allowed_with_notice():
    def blank_all(wb):
        ws = wb[wkex.SHEET_INPUT]
        for row in range(6, 23):
            for column in range(2, 9):
                cell = ws.cell(row=row, column=column)
                if cell.value and cell.value not in ("VOCA", "점심", "저녁", "인재관"):
                    cell.value = None

    parsed = wkex.parse_plan_workbook(_mutate(wkex.template_bytes(), blank_all))
    assert parsed["ok"] and parsed["count"] == 0
    assert any("모두 비워" in notice for notice in parsed["notices"])


def test_week_can_come_from_the_sheet_name():
    def rename(wb):
        wb[wkex.SHEET_INPUT].title = "학습플랜 2026-12-21"

    parsed = wkex.parse_plan_workbook(_mutate(wkex.template_bytes(), rename))
    assert parsed["week_start"] == date(2026, 12, 21)


# ── 견주기(무엇이 바뀌는지) ──────────────────────────────────────────
def test_diff_cells_counts_added_changed_removed():
    before = wk.set_cell({}, "mon", "09:00", "math", "마플수능기출", "30문항", 30, "문항")
    before = wk.set_cell(before, "mon", "10:00", "korean", "마더텅", "10문항", 10, "문항")
    after = wk.set_cell({}, "mon", "09:00", "math", "마플수능기출", "40문항", 40, "문항")
    after = wk.set_cell(after, "tue", "09:00", "english", "천일문", "2강", 2, "강")
    diff = wkex.diff_cells(before, after)
    assert (diff["added"], diff["changed"], diff["removed"]) == (1, 1, 1)
    assert diff["added_keys"] == ["화 AM 9"]
    assert diff["changed_keys"] == ["월 AM 9"]
    assert diff["removed_keys"] == ["월 AM 10"]
    assert "새로 1" in wkex.diff_text(diff)


# ── 적용: 저장·교재 병 ──────────────────────────────────────────────
def test_applied_plan_is_saved_and_opens_bottles(store, two_students):
    student, _ = two_students
    parsed = wkex.parse_plan_workbook(wkex.template_bytes(_cells(), TODAY))
    plan = ps.normalize_plan({})
    plan["weekly"] = {"status": wk.STATUS_DRAFT, "confirmed_at": "",
                      "cells": parsed["cells"], "links": {}}
    store.save_plan(student["id"], TODAY, plan)
    kept = store.get_plan_full(student["id"], TODAY)
    assert wk.cell_text(kept["weekly"]["cells"]["mon"]["09:00"]) == "수학 · 마플수능기출 · 30문항"
    result = wk.ensure_bottles(store, student["id"], kept["weekly"]["cells"])
    assert {b["textbook"] for b in result["created"]} == {"마플수능기출", "자이스토리 영어 독해 기본",
                                                          "마더텅 수능기출"}


# ── 학생 화면 ────────────────────────────────────────────────────────
@pytest.fixture()
def app_env(tmp_path, monkeypatch):
    data_dir = tmp_path / "excel-data"
    monkeypatch.setenv("INJAE_DATA_DIR", str(data_dir))
    monkeypatch.setenv("APP_PASSWORD", "2580")
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-14T08:50:00")
    sys.path.insert(0, str(ROOT))
    from storage import Store

    store = Store(data_dir=str(data_dir))
    store.upsert_students([{"name": "홍길동", "school": "횡성고", "grade": "고1",
                            "class_no": "1-3", "phone4": "1234"}])
    return {"store": store, "student": store.find_student("홍길동", "1234")}


def _app():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.run()
    return at


def _login(at):
    at.text_input(key="login_name").set_value("홍길동")
    at.text_input(key="login_last4").set_value("1234")
    at.button(key="login_submit").click()
    at.run()
    return at


def _texts(at) -> str:
    parts = [m.value or "" for m in at.markdown]
    parts += [s.value or "" for s in at.success]
    parts += [w.value or "" for w in at.warning]
    parts += [e.value or "" for e in at.error]
    return " ".join(parts)


def _upload(at, data: bytes, name: str = "학습플랜.xlsx"):
    at.file_uploader(key=f"wk_xlsx_up_{WEEK}_0").set_value(
        (name, data, wkex.MIME_XLSX))
    at.run()
    return at


def test_student_screen_has_excel_download_and_upload(app_env):
    at = _login(_app())
    assert not at.exception
    assert "학습플랜 엑셀" in _texts(at)
    assert any("학습플랜 엑셀 양식 다운로드" in (b.label or "") for b in at.download_button)
    assert [u.label for u in at.file_uploader]
    assert [u.label for u in at.file_uploader] == ["작성한 학습플랜 엑셀(.xlsx) 올리기"]


def test_student_uploads_plan_and_applies_it(app_env):
    at = _login(_app())
    at = _upload(at, wkex.template_bytes(_cells(), TODAY))
    assert not at.exception
    texts = _texts(at)
    assert "올린 엑셀 미리보기" in texts
    assert "읽은 학습 칸" in " ".join(m.label or "" for m in at.metric)
    # 적용 전에는 저장되지 않는다
    assert app_env["store"].get_plan(app_env["student"]["id"], WEEK) is None
    at.button(key=f"wk_xlsx_apply_{WEEK}_0").click().run()
    assert not at.exception
    saved = app_env["store"].get_plan(app_env["student"]["id"], WEEK)
    assert saved["weekly"]["status"] == wk.STATUS_DRAFT
    assert saved["weekly"]["cells"]["mon"]["09:00"]["textbook"] == "마플수능기출"
    assert saved["weekly"]["cells"]["sat"]["10:00"]["qty"] == 20
    assert "엑셀 계획을 적용했습니다" in _texts(at)
    # 적용 뒤에는 업로더가 비워져 같은 파일이 다시 돌지 않는다
    assert at.file_uploader(key=f"wk_xlsx_up_{WEEK}_1")


def test_applying_to_a_confirmed_week_asks_for_reconfirm(app_env):
    store, student = app_env["store"], app_env["student"]
    cells = wk.set_cell({}, "mon", "09:00", "math", "마플수능기출", "30문항", 30, "문항")
    plan = ps.normalize_plan({})
    result = wk.ensure_bottles(store, student["id"], cells)
    plan["weekly"] = {"status": wk.STATUS_CONFIRMED, "confirmed_at": "2026-12-13T10:00:00",
                      "cells": cells, "links": result["links"]}
    store.save_plan(student["id"], WEEK, plan)

    at = _login(_app())
    at = _upload(at, wkex.template_bytes(_cells(), TODAY))
    at.button(key=f"wk_xlsx_apply_{WEEK}_0").click().run()
    assert not at.exception
    saved = store.get_plan(student["id"], WEEK)
    assert saved["weekly"]["status"] == wk.STATUS_DRAFT
    assert saved["weekly"]["confirmed_at"] == ""
    assert "확정이 풀렸습니다" in _texts(at)
    assert len(store.list_bottles(student["id"])) == 1        # 병은 그대로 남아 있다


def test_upload_of_a_wrong_sheet_shows_the_reason(app_env):
    wb = openpyxl.load_workbook(io.BytesIO(wkex.template_bytes()))
    wb[wkex.SHEET_INPUT].title = "표1"
    out = io.BytesIO()
    wb.save(out)
    at = _login(_app())
    at = _upload(at, out.getvalue())
    assert not at.exception
    assert "학습플랜_입력" in _texts(at)
    assert not any("wk_xlsx_apply" in (b.key or "") for b in at.button)


def test_upload_of_broken_bytes_is_reported(app_env):
    at = _login(_app())
    at = _upload(at, b"broken", name="명부.xlsx")
    assert not at.exception
    assert "엑셀 파일을 열 수 없습니다" in _texts(at)


def test_student_can_apply_to_the_week_written_in_the_excel(app_env):
    at = _login(_app())
    at = _upload(at, wkex.template_bytes(_cells(), date(2026, 12, 21)))
    checkbox = at.checkbox(key=f"wk_xlsx_week_{WEEK}_0")
    assert "2026" not in checkbox.label              # 사람이 읽는 표기
    checkbox.set_value(True).run()
    assert not at.exception
    at.button(key=f"wk_xlsx_apply_{WEEK}_0").click().run()
    assert not at.exception
    saved = app_env["store"].get_plan(app_env["student"]["id"], NEXT_WEEK)
    assert saved["weekly"]["cells"]["mon"]["09:00"]["textbook"] == "마플수능기출"
    assert app_env["store"].get_plan(app_env["student"]["id"], WEEK) is None


# ── 원장 화면 ────────────────────────────────────────────────────────
def _admin(at, password="2580"):
    at.query_params["mode"] = "admin"
    at.run()
    at.text_input(key="study_admin_pw").set_value(password)
    at.button(key="FormSubmitter:study_admin_gate-🔐 관리자 화면 열기").click().run()
    return at


def test_admin_can_download_and_replace_a_student_plan(app_env):
    at = _admin(_app())
    assert not at.exception
    assert any("학습플랜 엑셀 내려받기" in (b.label or "") for b in at.download_button)
    assert at.file_uploader(key="adm_xlsx_up_0")
    at.file_uploader(key="adm_xlsx_up_0").set_value(
        ("학습플랜.xlsx", wkex.template_bytes(_cells(), TODAY), wkex.MIME_XLSX))
    at.run()
    assert not at.exception
    store, student = app_env["store"], app_env["student"]
    assert store.get_plan(student["id"], WEEK) is None       # 아직 저장 전
    at.checkbox(key="adm_xlsx_confirm_0").set_value(True).run()
    at.button(key="adm_xlsx_apply_0").click().run()
    assert not at.exception
    saved = store.get_plan(student["id"], WEEK)
    assert saved["weekly"]["status"] == wk.STATUS_DRAFT
    assert saved["weekly"]["cells"]["tue"]["13:00"]["textbook"] == "자이스토리 영어 독해 기본"
    assert "바꿨습니다" in _texts(at)
