"""자기주도 학습 플랜(엑셀형) — 표 구조·칸 정규화·목표 병·주간 확정 + 화면 스모크."""

from __future__ import annotations

import os
import sys
from datetime import date
from pathlib import Path

import pytest

import plan_service as ps
import weekly as wk

ROOT = Path(__file__).resolve().parents[1]

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest

TODAY = date(2026, 12, 14)          # 월요일
WEEK = "2026-12-14"


# ── 표 구조 ──────────────────────────────────────────────────────────
def test_rows_cover_am8_to_pm12():
    assert len(wk.ROWS) == 17
    assert wk.ROWS[0]["key"] == "08:00" and wk.ROWS[0]["label"] == "AM 8"
    assert [r["label"] for r in wk.ROWS[4:6]] == ["AM 12(낮)", "PM 1"]
    assert wk.ROWS[-1]["key"] == "24:00" and wk.ROWS[-1]["label"] == "PM 12(밤)"
    assert wk.ROWS[10]["label"] == "PM 6"                 # 18:00~19:00
    assert wk.time_label(11) == "AM 11" and wk.time_label(23) == "PM 11"
    assert wk.ROWS[0]["start"] == 480 and wk.ROWS[-1]["end"] == 25 * 60


def test_fixed_cells_match_the_excel_sheet():
    # 월·화·금 AM 8 VOCA (v3.1까지는 07:00)
    for day in ("mon", "tue", "fri"):
        assert wk.cell_text(wk.FIXED_CELLS[(day, "08:00")]) == "VOCA"
    assert ("wed", "08:00") not in wk.FIXED_CELLS
    assert ("mon", "07:00") not in wk.FIXED_CELLS
    # 평일 점심·저녁
    for day in ("mon", "tue", "wed", "thu", "fri"):
        assert wk.cell_text(wk.FIXED_CELLS[(day, "12:00")]) == "점심"
        assert wk.cell_text(wk.FIXED_CELLS[(day, "17:00")]) == "저녁"
    # 월·화·목 18:00~22:00 인재관(4칸)
    for day in ("mon", "tue", "thu"):
        for row in ("18:00", "19:00", "20:00", "21:00"):
            assert wk.FIXED_CELLS[(day, row)]["kind"] == wk.KIND_INJAE
    assert ("mon", "22:00") not in wk.FIXED_CELLS


def test_normalize_cells_restores_fixed_and_drops_bad_values():
    cells = wk.normalize_cells({
        "mon": {"09:00": {"kind": "custom", "subject": "없는과목", "textbook": "마플", "qty": 10},
                "25:00": {"subject": "math"},
                "10:00": {"subject": "", "textbook": "", "goal": "", "qty": 0}},
        "화": {"09:00": {"subject": "math"}},
    })
    # 고정 칸은 다시 살아난다
    assert wk.cell_text(cells["mon"]["08:00"]) == "VOCA"
    # 모르는 과목은 과목만 비고 교재는 남는다
    assert cells["mon"]["09:00"]["subject"] == "" and cells["mon"]["09:00"]["textbook"] == "마플"
    assert "25:00" not in cells["mon"]
    assert "11:00" not in cells["mon"]          # 빈 칸은 저장하지 않는다
    assert set(cells) <= set(wk.DAY_KEYS)


def test_legacy_0700_cells_move_to_am8():
    """v3.1까지 저장된 07:00 칸 — 표에서 줄을 뺐어도 잃지 않고 AM 8로 옮겨 읽는다."""
    cells = wk.normalize_cells({
        "wed": {"07:00": {"kind": "custom", "subject": "english",
                           "textbook": "천일문", "qty": 20, "unit": "단어"}},
        "thu": {"07:00": {"subject": "math", "textbook": "가짜"},
                "08:00": {"subject": "korean", "textbook": "매3문"}},
        "mon": {"07:00": {"subject": "math", "textbook": "가짜"}},
    })
    assert cells["wed"]["08:00"]["textbook"] == "천일문"          # AM 8로 옮겨 살아남는다
    assert cells["thu"]["08:00"]["textbook"] == "매3문"            # 이미 있던 AM 8이 이긴다
    assert wk.cell_text(cells["mon"]["08:00"]) == "VOCA"        # 고정 칸이 이긴다


def test_set_cell_and_clear_and_fixed_guard():
    cells = wk.set_cell({}, "mon", "09:00", "math", "마플수능기출", "30문항", 30, "문항")
    assert cells["mon"]["09:00"]["qty"] == 30
    assert wk.cell_text(cells["mon"]["09:00"]) == "수학 · 마플수능기출 · 30문항"
    cells = wk.clear_cell(cells, "mon", "09:00")
    assert "09:00" not in cells["mon"]                    # 채운 칸만 지운다
    assert wk.cell_text(cells["mon"]["08:00"]) == "VOCA"  # 고정 칸은 그대로
    with pytest.raises(ValueError):
        wk.set_cell({}, "mon", "08:00", "math", "마플", "10문항", 10, "문항")
    with pytest.raises(ValueError):
        wk.set_cell({}, "mon", "07:00", "math", "마플", "10문항", 10, "문항")
    with pytest.raises(ValueError):
        wk.set_cell({}, "mon", "99:00", "math", "마플", "10문항", 10, "문항")


def test_parse_text_and_cell_text_roundtrip():
    parsed = wk.parse_text("수학 · 마플수능기출 · 30문항")
    assert parsed["subject"] == "math" and parsed["textbook"] == "마플수능기출"
    assert parsed["qty"] == 30 and parsed["unit"] == "문항"
    parsed = wk.parse_text("영어/워드마스터 수능2000/40단어")
    assert parsed["subject"] == "english" and parsed["unit"] == "단어" and parsed["qty"] == 40
    parsed = wk.parse_text("국어 · 마더텅 수능기출")
    assert parsed["subject"] == "korean" and parsed["textbook"] == "마더텅 수능기출"
    assert parsed["qty"] == 0
    parsed = wk.parse_text("마플 수1 30문항")
    assert parsed["textbook"] == "마플 수1" and parsed["qty"] == 30
    assert wk.parse_text("") is None
    # 글자 → 칸 → 글자
    cell = wk.parse_text("통합사회 · 자이스토리 통합사회 · 20페이지")
    assert wk.parse_text(wk.cell_text(cell))["qty"] == 20


def test_matrix_and_apply_matrix_protect_fixed_cells():
    grid = wk.matrix(wk.default_cells())
    assert grid["header"] == ["월", "화", "수", "목", "금", "토", "일"]
    assert len(grid["rows"]) == 17
    assert grid["rows"][0]["texts"][0] == "VOCA"
    texts = [list(row["texts"]) for row in grid["rows"]]
    texts[1][0] = "수학 · 마플수능기출 · 30문항"       # 월 AM 9
    texts[0][0] = "국어로 바꿈"                        # 월 AM 8 = 고정 칸
    texts[1][2] = "국어 · 마더텅 수능기출 · 2지문"      # 수 AM 9
    cells, fixed_changed = wk.apply_matrix(wk.default_cells(), texts)
    assert cells["mon"]["09:00"]["subject"] == "math"
    assert cells["wed"]["09:00"]["subject"] == "korean"
    assert wk.cell_text(cells["mon"]["08:00"]) == "VOCA"
    assert fixed_changed and "월" in fixed_changed[0]
    # 빈칸으로 지우기
    texts[1][0] = ""
    cleared, _ = wk.apply_matrix(cells, texts)
    assert "09:00" not in cleared.get("mon", {})


def test_editor_frame_keeps_mon_voca_and_restores_it_when_blanked():
    """폰에서 월 AM 8 VOCA가 빈칸으로 보이던 문제 — 표 데이터는 언제나 VOCA이고,
    고친 칸(빈칸)은 저장할 때 원래대로 되돌아간다."""
    cells = wk.default_cells()
    frame = wk.editor_frame(cells)
    assert list(frame.index)[0] == "AM 8" and list(frame.index)[-1] == "PM 12(밤)"
    assert frame.loc["AM 8", "월"] == "VOCA"            # 첫 데이터 칸부터 값이 있다
    assert frame.loc["AM 8", "화"] == "VOCA"
    assert frame.loc["AM 8", "수"] == ""
    assert wk.is_time_order(frame)

    blanked = frame.copy()
    blanked.loc["AM 8", "월"] = ""
    restored, changed = wk.apply_frame(cells, blanked)
    assert wk.cell_text(restored["mon"]["08:00"]) == "VOCA"
    assert changed == ["월 AM 8"]


def test_editor_column_config_pins_the_time_column():
    pytest.importorskip("streamlit")
    config = wk.editor_column_config()
    assert set(config) == {"월", "화", "수", "목", "금", "토", "일", "_index"}
    assert config["_index"]["label"] == "시간"
    assert config["_index"]["pinned"] is True


def test_apply_frame_follows_labels_when_table_is_sorted():
    """엑셀처럼 행·열을 정렬해도(위치가 바뀌어도) 칸이 엇갈리지 않는다."""
    cells = wk.set_cell({}, "mon", "09:00", "math", "마플수능기출", "30문항", 30, "문항")
    cells = wk.set_cell(cells, "wed", "08:00", "korean", "매3문", "2지문", 2, "지문")
    frame = wk.editor_frame(cells)
    shuffled = frame.sort_index(ascending=False)[["수", "월", "화", "목", "금", "토", "일"]]
    saved, _ = wk.apply_frame(cells, shuffled)
    assert saved["mon"]["09:00"]["textbook"] == "마플수능기출"
    assert saved["wed"]["08:00"]["textbook"] == "매3문"
    assert "09:00" not in saved.get("wed", {})


def test_summary_and_goal_bottles():
    cells = wk.set_cell({}, "mon", "09:00", "math", "마플수능기출", "30문항", 30, "문항")
    cells = wk.set_cell(cells, "tue", "09:00", "math", "마플수능기출", "20문항", 20, "문항")
    cells = wk.set_cell(cells, "wed", "20:00", "english", "워드마스터 수능2000", "40단어", 40, "단어")
    summary = wk.summary(cells)
    # 고정 칸(VOCA 3 + 인재관 12)도 학습 시간에 들어간다
    assert summary["minutes"] == (3 + 12 + 3) * 60
    assert summary["per_subject"]["math"] == 120
    goals = {g["textbook"]: g for g in summary["goal_bottles"]}
    assert goals["마플수능기출"]["qty"] == 50          # 같은 교재는 주간 목표로 합친다
    assert goals["워드마스터 수능2000"]["unit"] == "단어"
    assert goals["마플수능기출"]["days"] == ["월", "화"]
    assert [g["textbook"] for g in wk.day_goals(cells, "mon")] == ["마플수능기출"]


def test_ensure_bottles_creates_then_reuses(store, two_students):
    student, _ = two_students
    cells = wk.set_cell({}, "mon", "09:00", "math", "마플수능기출", "30문항", 30, "문항")
    first = wk.ensure_bottles(store, student["id"], cells)
    assert len(first["created"]) == 1
    bottle = first["created"][0]
    assert bottle["textbook"] == "마플수능기출" and bottle["total"] == 30
    assert first["links"][wk.link_key("math", "마플수능기출")] == bottle["id"]
    # 같은 계획을 다시 확정해도 병이 늘지 않는다
    again = wk.ensure_bottles(store, student["id"], cells, first["links"])
    assert again["created"] == [] and len(again["links"]) == 1
    # 지난주 병이 있으면 그 병에 이어 쓴다(새 병을 만들지 않는다)
    other = wk.set_cell({}, "mon", "10:00", "math", "마플수능기출", "10문항", 10, "문항")
    third = wk.ensure_bottles(store, student["id"], other)
    assert third["created"] == [] and third["reused"][0]["id"] == bottle["id"]
    assert len(store.list_bottles(student["id"])) == 1


def test_normalize_plan_keeps_weekly_block():
    cells = wk.set_cell({}, "mon", "09:00", "math", "마플수능기출", "30문항", 30, "문항")
    plan = ps.normalize_plan({"weekly": {"status": "confirmed", "confirmed_at": "2026-12-12T10:00:00",
                                         "cells": cells,
                                         "links": {"math|마플수능기출": "b1"}}})
    assert plan["weekly"]["status"] == "confirmed"
    assert plan["weekly"]["confirmed_at"] == "2026-12-12T10:00:00"
    assert plan["weekly"]["cells"]["mon"]["09:00"]["qty"] == 30
    assert plan["weekly"]["links"] == {"math|마플수능기출": "b1"}
    # weekly가 없는 예전 plan도 고정 칸이 있는 빈 표로 열린다
    old = ps.normalize_plan({"slots": {}})
    assert old["weekly"]["status"] == "draft"
    assert wk.cell_text(old["weekly"]["cells"]["mon"]["08:00"]) == "VOCA"


# ── 화면(AppTest) ────────────────────────────────────────────────────
@pytest.fixture()
def app_env(tmp_path, monkeypatch):
    data_dir = tmp_path / "weekly-data"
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
    student = store.find_student("홍길동", "1234")
    return {"store": store, "student": student}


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
    return " ".join(m.value or "" for m in at.markdown)


def test_weekly_tab_fill_and_confirm_opens_today_bottles(app_env):
    at = _login(_app())
    assert not at.exception
    texts = _texts(at)
    assert "자기주도 학습플랜 작성" in texts
    assert "완성된 학습플랜" in texts
    assert "VOCA" in texts and "인재관" in texts
    # 참고 자료 카드(자기주도 학습표·추천 교재·팁·권장 시간)
    assert "학습플랜 작성의 팁" in texts and "3월 모의평가는 연습이 아니다" in texts
    assert "마더텅 수능기출" in texts and "워드마스터 수능2000" in texts
    # 엑셀형 표(편집기)의 첫 칸에도 VOCA가 보인다(폰에서 빈칸으로 보이던 문제)
    editor = at.data_editor[0].value
    assert editor.loc["AM 8", "월"] == "VOCA"

    at.selectbox(key=f"fill_day_{WEEK}").set_value("mon")
    at.selectbox(key=f"fill_row_{WEEK}").set_value("09:00")
    at.selectbox(key=f"fill_subject_{WEEK}").set_value("math")
    at.text_input(key=f"fill_manual_{WEEK}").set_value("마플수능기출")
    at.number_input(key=f"fill_qty_{WEEK}").set_value(40)
    at.button(key=f"fill_apply_{WEEK}").click().run()
    assert not at.exception
    plan = app_env["store"].get_plan(app_env["student"]["id"], WEEK)
    assert plan["weekly"]["cells"]["mon"]["09:00"]["textbook"] == "마플수능기출"
    assert plan["weekly"]["status"] == "draft"

    at.button(key=f"wk_confirm_{WEEK}").click().run()
    assert not at.exception
    plan = app_env["store"].get_plan(app_env["student"]["id"], WEEK)
    assert plan["weekly"]["status"] == "confirmed"
    assert plan["weekly"]["confirmed_at"]
    bottles = app_env["store"].list_bottles(app_env["student"]["id"])
    assert len(bottles) == 1 and bottles[0]["textbook"] == "마플수능기출"
    assert bottles[0]["total"] == 40
    # 오늘 화면: 오늘 계획 + 목표량만큼 가득 찬 교과 병
    texts = _texts(at)
    assert "마플수능기출" in texts and "오늘 목표 40문항" in texts
    assert "확정되었습니다" in texts


def test_fixed_cell_cannot_be_filled_from_the_picker(app_env):
    """고정 칸을 고르면 화면이 알려 주고, 교재 버튼·넣기 버튼은 잠긴다."""
    at = _login(_app())
    at.selectbox(key=f"fill_day_{WEEK}").set_value("mon")
    at.selectbox(key=f"fill_row_{WEEK}").set_value("08:00")
    at.run()
    assert not at.exception
    assert "고정 칸" in _texts(at)
    from streamlit.testing.v1.errors import AppTestError
    with pytest.raises(AppTestError):                       # 넣기 버튼이 잠겨 있다
        at.button(key=f"fill_apply_{WEEK}").click()
    plan = app_env["store"].get_plan(app_env["student"]["id"], WEEK)
    assert plan is None or plan["weekly"]["cells"]["mon"]["08:00"]["kind"] == "voca"


def test_next_week_copies_last_week_plan(app_env):
    store, student = app_env["store"], app_env["student"]
    cells = wk.set_cell({}, "mon", "09:00", "math", "마플수능기출", "30문항", 30, "문항")
    plan = ps.normalize_plan({})
    plan["weekly"] = {"status": "confirmed", "confirmed_at": "2026-12-13T10:00:00",
                      "cells": cells, "links": {}}
    store.save_plan(student["id"], WEEK, plan)

    at = _login(_app())
    at.selectbox(key="plan_week_week_select").set_value(date(2026, 12, 21))
    at.run()
    assert not at.exception
    texts = _texts(at)
    assert "지난주 계획표를 그대로 불러왔습니다" in texts
    assert "마플수능기출" in texts
    # 지난주 계획을 그대로 확정할 수 있다
    at.button(key="wk_confirm_2026-12-21").click().run()
    assert not at.exception
    saved = store.get_plan(student["id"], "2026-12-21")
    assert saved["weekly"]["status"] == "confirmed"
    assert saved["weekly"]["cells"]["mon"]["09:00"]["textbook"] == "마플수능기출"


def test_start_and_close_popups_show_time_and_plan(app_env, monkeypatch):
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-14T09:18:00")
    store, student = app_env["store"], app_env["student"]
    cells = wk.set_cell({}, "mon", "09:00", "math", "마플수능기출", "30문항", 30, "문항")
    plan = ps.normalize_plan({})
    result = wk.ensure_bottles(store, student["id"], cells)
    plan["weekly"] = {"status": "confirmed", "confirmed_at": "2026-12-13T10:00:00",
                      "cells": cells, "links": result["links"]}
    store.save_plan(student["id"], WEEK, plan)

    at = _login(_app())
    at.button(key="today_start").click().run()
    assert not at.exception
    texts = _texts(at)
    assert "지금" in texts and "09:18" in texts
    assert "18분 늦음" in texts
    assert "오늘 목표 — 수학 마플수능기출 30문항" in texts

    bottle = store.list_bottles(student["id"])[0]
    at.checkbox(key="close_chk_math|마플수능기출").check().run()
    assert not at.exception
    at.button(key="FormSubmitter:close_day_form-■ 오늘 마감하고 차감 정산").click().run()
    assert not at.exception
    texts = _texts(at)
    assert "완성도" in texts and "−30" in texts
    session = store.get_session(student["id"], TODAY)
    assert session["closed_at"] == "09:18"
    logs = store.list_bottle_logs(student["id"], TODAY, TODAY)
    assert [(row["bottle_id"], row["amount"]) for row in logs] == [(bottle["id"], 30)]


def test_bottles_show_before_start_and_reflect_close(app_env):
    """앱을 열면 시작 전에도 오늘 목표량 병이 보이고, 마감 셀프 확인만큼 줄어든다."""
    store, student = app_env["store"], app_env["student"]
    cells = wk.set_cell({}, "mon", "09:00", "math", "마플수능기출", "30문항", 30, "문항")
    plan = ps.normalize_plan({})
    result = wk.ensure_bottles(store, student["id"], cells)
    plan["weekly"] = {"status": "confirmed", "confirmed_at": "2026-12-13T10:00:00",
                      "cells": cells, "links": result["links"]}
    store.save_plan(student["id"], WEEK, plan)

    at = _login(_app())          # 시작 전(08:50)
    texts = _texts(at)
    assert "오늘의 학습량" in texts
    assert "오늘 목표 30문항" in texts            # 병이 목표량 그대로 보인다
    assert "오늘 시작을 누르면 오늘의 교재 병" not in texts  # 접어 두지 않는다

    at.button(key="today_start").click().run()
    assert not at.exception
    assert "오늘 목표 30문항" in _texts(at)       # 시작해도 목표량이 보인다

    at.checkbox(key="close_chk_math|마플수능기출").check().run()
    at.button(key="FormSubmitter:close_day_form-■ 오늘 마감하고 차감 정산").click().run()
    assert not at.exception
    texts = _texts(at)
    assert "오늘 목표 달성" in texts               # 마감 뒤 = 차감 적용된 병
    assert "오늘 마감을 마쳤습니다" in texts


def test_recommended_book_button_fills_the_chosen_cell(app_env):
    """추천 교재 버튼을 누르면 고른 칸에 자동으로 들어간다."""
    store, student = app_env["store"], app_env["student"]
    at = _login(_app())
    at.selectbox(key=f"fill_day_{WEEK}").set_value("tue")
    at.selectbox(key=f"fill_row_{WEEK}").set_value("10:00")
    at.selectbox(key=f"fill_subject_{WEEK}").set_value("math")
    at.run()
    books = list(wk.books_for("math"))
    at.button(key=f"fill_book_{WEEK}_{books.index('마플수능기출')}").click().run()
    assert not at.exception
    saved = store.get_plan(student["id"], WEEK)
    cell = saved["weekly"]["cells"]["tue"]["10:00"]
    assert cell["textbook"] == "마플수능기출" and cell["subject"] == "math"
    assert cell["qty"] == 30 and cell["goal"] == "30문항"
    # 고른 칸 표시·완성 표 모두에 반영된다
    assert "마플수능기출" in _texts(at)
