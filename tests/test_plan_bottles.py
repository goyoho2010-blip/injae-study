"""v3.8 — 원장님 학습플랜 표에서 칸을 누르면 교재 병 변화상이 보인다.

- `plan_bottles.match_cells`: 칸 ↔ 병 매칭(교재명 일치 우선 → 같은 과목), 잔량 배지,
  최근 20건 차감 이력, 고정·빈 칸 처리.
- `render_html.interactive_weekly_grid_html`: iframe용 완전한 HTML 문서(JS 포함),
  학생 입력 글자 이스케이프·`</script>` 차단, 기존 `weekly_grid_html` 하위 호환.

시험 자료는 모두 가명·더미다(실제 학생 정보 없음).
"""

from __future__ import annotations

import json
import re
from datetime import date

import plan_bottles as pb
import render_html as rh
import weekly as wk

WEEK = date(2026, 12, 14)          # 월요일
TODAY = date(2026, 12, 16)         # 수요일


def _bottle(bid: str, subject: str, textbook: str, total: int, deducted: int = 0,
            unit: str = "문항", **extra) -> dict:
    row = {
        "id": bid, "subject": subject, "textbook": textbook, "unit": unit,
        "total": total, "deducted": deducted, "remaining": max(0, total - deducted),
        "status": {"kind": "ok", "label": "진행 중"}, "created_at": f"2026-12-14T0{len(bid)}:00:00",
    }
    row.update(extra)
    return row


def _log(bid: str, day: str, amount: int, memo: str = "마감 정산",
         created_at: str = "") -> dict:
    return {"id": f"{bid}-{day}-{amount}", "bottle_id": bid, "date": day,
            "amount": amount, "memo": memo,
            "created_at": created_at or f"{day}T22:50:00"}


def _cells() -> dict:
    cells = wk.default_cells()
    cells = wk.set_cell(cells, "mon", "09:00", "math", "마플 수1", "30문항", 30, "문항")
    cells = wk.set_cell(cells, "mon", "10:00", "english", "워드마스터", "40단어", 40, "단어")
    cells = wk.set_cell(cells, "tue", "09:00", "math", "기출의 미래", "20문항", 20, "문항")
    cells = wk.set_cell(cells, "wed", "19:00", "history", "큰별 한국사", "5페이지", 5, "페이지")
    return cells


# ── 교재명 정규화·일치 ────────────────────────────────────────────────
def test_normalize_name_ignores_case_and_spaces():
    assert pb.normalize_name("  Ma플  수1 ") == "ma플수1"
    assert pb.normalize_name(None) == ""


def test_textbook_matches_equal_or_partial_ignoring_spaces_and_case():
    assert pb.textbook_matches("마플 수1", "마플수1")
    assert pb.textbook_matches("워드마스터", "워드마스터 수능2000")      # 한쪽 포함
    assert pb.textbook_matches("EBS 리딩", "ebs리딩")
    assert not pb.textbook_matches("마플 수1", "개념원리")
    assert not pb.textbook_matches("", "마플 수1")                        # 빈 이름은 불일치
    assert not pb.textbook_matches("마플 수1", "")


# ── 매칭 우선순위 ─────────────────────────────────────────────────────
def test_textbook_match_wins_over_same_subject_bottles():
    cell = wk.set_cell(wk.default_cells(), "mon", "09:00", "math", "마플 수1", "30문항", 30, "문항")["mon"]["09:00"]
    bottles = [_bottle("b1", "math", "마플수1", 600, 240),
               _bottle("b2", "math", "개념원리", 400, 100)]
    views, mode = pb.match_bottles_for_cell(cell, bottles, [])
    assert mode == pb.MATCH_TEXTBOOK
    assert [v["id"] for v in views] == ["b1"]        # 교재명이 맞는 병만
    assert views[0]["remaining"] == 360
    assert views[0]["remaining_pct"] == 60


def test_falls_back_to_same_subject_when_no_textbook_matches():
    cell = wk.set_cell(wk.default_cells(), "mon", "09:00", "math", "기출의 미래", "20문항", 20, "문항")["mon"]["09:00"]
    bottles = [_bottle("done", "math", "개념원리", 300, 300),      # 완독
               _bottle("live", "math", "마플 수1", 600, 300),
               _bottle("eng", "english", "워드마스터", 400, 100)]
    views, mode = pb.match_bottles_for_cell(cell, bottles, [])
    assert mode == pb.MATCH_SUBJECT
    assert [v["id"] for v in views] == ["live", "done"]   # 진행 중 먼저, 완독은 뒤
    assert views[0]["complete"] is False
    assert views[1]["complete"] is True
    assert views[1]["complete_label"] == "완독 (남은 0%)"
    assert views[1]["remaining_pct"] == 0


def test_no_match_returns_empty():
    cell = wk.set_cell(wk.default_cells(), "mon", "09:00", "history", "한국사", "5페이지", 5, "페이지")["mon"]["09:00"]
    bottles = [_bottle("b1", "math", "마플 수1", 600, 100)]
    views, mode = pb.match_bottles_for_cell(cell, bottles, [])
    assert views == [] and mode == ""


def test_fixed_and_empty_cells_are_not_matched():
    cell = wk.set_cell(wk.default_cells(), "mon", "09:00", "english", "VOCA", "10단어", 10, "단어")["mon"]["09:00"]
    # 고정 칸처럼 kind를 바꿔 끼워도 병을 매칭하지 않는다
    voca = dict(cell, kind=wk.KIND_VOCA)
    bottles = [_bottle("b1", "english", "VOCA", 100, 10)]
    assert pb.match_bottles_for_cell(voca, bottles, []) == ([], "")
    assert pb.match_bottles_for_cell(None, bottles, []) == ([], "")


# ── 잔량 배지(합산) ───────────────────────────────────────────────────
def test_badge_single_bottle_and_combined_multiple_bottles():
    one = pb.remaining_summary([pb.bottle_view(_bottle("b1", "math", "마플 수1", 600, 228), [])])
    assert one["badge"] == "남은 62%"

    views = [pb.bottle_view(_bottle("a", "math", "A", 600, 300), []),      # 남은 300/600
             pb.bottle_view(_bottle("b", "math", "B", 400, 300), [])]      # 남은 100/400
    combined = pb.remaining_summary(views)                                # 400/1000 = 40%
    assert combined["remaining"] == 400 and combined["total"] == 1000
    assert combined["badge"] == "남은 40%"


def test_completed_only_match_shows_zero_left_badge():
    cell = wk.set_cell(wk.default_cells(), "mon", "09:00", "math", "개념원리", "20문항", 20, "문항")["mon"]["09:00"]
    bottles = [_bottle("done", "math", "개념원리", 300, 300)]
    matches = pb.match_cells({"mon": {"09:00": cell}}, bottles, [])
    info = matches["mon|09:00"]
    assert info["matched"] is True
    assert info["badge"] == "남은 0%"
    assert info["bottles"][0]["complete_label"] == "완독 (남은 0%)"


# ── 차감 이력 ─────────────────────────────────────────────────────────
def test_history_keeps_latest_20_newest_first_with_remaining_after_each():
    bottle = _bottle("b1", "math", "마플 수1", 600, 25 * 10)
    logs = [_log("b1", f"2026-11-{(i % 28) + 1:02d}", 10, f"메모{i}",
                 created_at=f"2026-11-{(i % 28) + 1:02d}T22:{i:02d}:00") for i in range(25)]
    logs += [_log("other", "2026-12-15", 40, "다른 병")]
    view = pb.bottle_view(bottle, logs)
    assert view["history_total"] == 25
    assert len(view["history"]) == 20
    # 최근 것이 위 — 마지막(25번째) 기록의 남은 양 = 600 - 250 = 350
    assert view["history"][0]["amount"] == 10
    assert view["history"][0]["remaining"] == 350
    assert view["history"][-1]["remaining"] == 350 + 19 * 10
    assert all(h["memo"].startswith("메모") for h in view["history"])
    assert all(h["date"] for h in view["history"])
    # 날짜 + created_at 순서(같은 날은 시각, created_at)로 정렬된다
    ordered = sorted([row for row in logs if row["bottle_id"] == "b1"],
                     key=lambda r: (r["date"], r["created_at"]))
    assert view["history"][0]["created_at"] == ordered[-1]["created_at"]


def test_history_counts_deduction_without_deducted_field():
    bottle = {"id": "b1", "subject": "english", "textbook": "워드마스터",
              "unit": "단어", "total": 400}
    logs = [_log("b1", "2026-12-15", 40), _log("b1", "2026-12-16", 20, "복습")]
    view = pb.bottle_view(bottle, logs)
    assert view["deducted"] == 60 and view["remaining"] == 340
    assert view["history"][0] == {"date": "2026-12-16", "amount": 20, "remaining": 340,
                                  "memo": "복습", "created_at": "2026-12-16T22:50:00"}
    assert view["history"][1]["remaining"] == 360


# ── 표 전체 매칭 ──────────────────────────────────────────────────────
def test_match_cells_covers_every_day_and_time_slot():
    cells = _cells()
    bottles = [_bottle("m", "math", "마플 수1", 600, 240),
               _bottle("e", "english", "워드마스터", 400, 160),
               _bottle("h", "history", "한국사 자이스토리", 60, 0)]
    logs = [_log("m", "2026-12-15", 40)]
    matches = pb.match_cells(cells, bottles, logs)
    assert len(matches) == len(wk.DAY_KEYS) * len(wk.ROWS)

    mon = matches["mon|09:00"]                       # 교재명 일치
    assert mon["kind"] == pb.KIND_STUDY and mon["match"] == pb.MATCH_TEXTBOOK
    assert mon["badge"] == "남은 60%" and len(mon["bottles"]) == 1
    assert mon["bottles"][0]["history"][0]["amount"] == 40

    tue = matches["tue|09:00"]                       # 교재명 불일치 → 같은 과목(math) 병
    assert tue["match"] == pb.MATCH_SUBJECT and tue["badge"] == "남은 60%"

    assert matches["mon|10:00"]["match"] == pb.MATCH_TEXTBOOK
    assert matches["mon|10:00"]["badge"] == "남은 60%"

    hist = matches["wed|19:00"]                      # 과목 일치 병, 차감 0
    assert hist["match"] == pb.MATCH_SUBJECT and hist["badge"] == "남은 100%"
    assert hist["bottles"][0]["history"] == []

    empty = matches["sun|22:00"]
    assert empty["kind"] == pb.KIND_EMPTY and empty["bottles"] == [] and empty["badge"] == ""

    voca = matches["mon|08:00"]                      # 고정 칸 — 과목이 english여도 병 매칭 없음
    assert voca["kind"] == wk.KIND_VOCA and voca["bottles"] == []
    assert "VOCA" in voca["note"] and "고정" in voca["note"]
    meal = matches["tue|12:00"]
    assert meal["kind"] == wk.KIND_MEAL and "점심" in meal["note"]
    injae = matches["mon|18:00"]
    assert injae["kind"] == wk.KIND_INJAE and "인재관" in injae["note"]


def test_study_matches_lists_only_connected_study_cells():
    cells = _cells()
    bottles = [_bottle("m", "math", "마플 수1", 600, 240)]
    connected = pb.study_matches(pb.match_cells(cells, bottles, []))
    keys = {item["key"] for item in connected}
    assert keys == {"mon|09:00", "tue|09:00"}       # 교재명 일치·같은 과목(math) 두 칸
    assert all(item["kind"] == pb.KIND_STUDY for item in connected)


# ── HTML: 클릭 위젯 ───────────────────────────────────────────────────
def _interactive_html(cells, bottles, logs):
    return rh.interactive_weekly_grid_html(cells, WEEK, TODAY, True, bottles=bottles,
                                           all_logs=logs)


def test_interactive_html_is_a_complete_document_with_script_and_clickable_cells():
    cells = _cells()
    bottles = [_bottle("m", "math", "마플 수1", 600, 240),
               _bottle("e", "english", "워드마스터", 400, 160),
               _bottle("h", "history", "큰별 한국사", 60, 0)]
    logs = [_log("m", "2026-12-15", 40)]
    html = _interactive_html(cells, bottles, logs)
    assert html.startswith("<!DOCTYPE html>")
    assert html.rstrip().endswith("</html>")
    # 칸마다 data-key·data-kind
    assert "data-key='mon|09:00' data-kind='study'" in html
    assert "data-key='mon|08:00' data-kind='voca'" in html
    assert "data-key='tue|12:00' data-kind='meal'" in html
    assert "data-key='sun|22:00' data-kind='empty'" in html
    # 잔량 배지
    assert "<span class='wk-cell-badge'>남은 60%</span>" in html
    assert "wkc-study has-badge" in html
    # 패널·JS·기본 디자인 요소
    assert "<div id='plan-detail' class='wk-detail' hidden></div>" in html
    assert "window.__PLAN_BOTTLES__=" in html
    assert "addEventListener('click'" in html
    assert "연결된 교재 병이 아직 없습니다" in html
    assert "학습 내용 없음" in html
    assert "고정 시간" in html
    assert "자기주도 학습 플랜" in html and "하루 권장 학습 시간" in html
    assert "data:image/png;base64," in html          # 두 로고는 data URI로 그대로 들어간다
    # 스크립트 태그는 우리 것 하나뿐 — 데이터 안에 `</script>`가 없어야 한다
    assert html.count("<script") == 1
    assert html.count("</script>") == 1


def test_interactive_html_json_payload_round_trips_and_matches_python():
    cells = _cells()
    bottles = [_bottle("m", "math", "마플 수1", 600, 240)]
    logs = [_log("m", "2026-12-15", 40)]
    html = _interactive_html(cells, bottles, logs)
    match = re.search(r"window\.__PLAN_BOTTLES__=(\{.*?\});\s*\(function", html, re.S)
    assert match, "JSON 페이로드를 찾지 못했습니다"
    payload = json.loads(match.group(1))
    assert payload["mon|09:00"]["badge"] == "남은 60%"
    assert payload["mon|09:00"]["bottles"][0]["textbook"] == "마플 수1"
    assert payload["mon|09:00"]["bottles"][0]["history"][0]["amount"] == 40
    assert payload["mon|08:00"]["kind"] == "voca"


def test_interactive_html_escapes_student_text_and_blocks_script_breakout():
    cells = wk.default_cells()
    cells = wk.set_cell(cells, "mon", "09:00", "math",
                        "<img src=x onerror=alert(1)>", "<script>alert('g')</script>", 5, "문항")
    bottles = [{
        "id": "x1", "subject": "math", "textbook": "\"><script>alert('b')</script>",
        "unit": "문항", "total": 100, "deducted": 10, "remaining": 90,
        "status": {"kind": "ok", "label": "<b>진행</b>"}, "created_at": "2026-12-14T00:00:00",
    }]
    logs = [_log("x1", "2026-12-15", 10, "</script><script>alert('m')</script>")]
    html = _interactive_html(cells, bottles, logs)

    # 정적 HTML(스크립트 앞)은 html.escape — 태그로 살아 있지 않다
    static_part = html.split("<script>")[0]
    assert "<img src=x" not in static_part
    assert "<script>alert" not in static_part
    assert "&lt;img src=x onerror=alert(1)&gt;" in static_part
    assert "&lt;script&gt;alert(&#x27;g&#x27;)&lt;/script&gt;" in static_part
    # `</`는 JSON 안에서도 `<\/`로 막혀 </script> 탈출이 불가능하다
    assert html.count("</script>") == 1
    assert "<\\/script>" in html

    payload = json.loads(re.search(r"window\.__PLAN_BOTTLES__=(\{.*?\});\s*\(function",
                                   html, re.S).group(1))
    cell = payload["mon|09:00"]
    assert cell["textbook"] == "<img src=x onerror=alert(1)>"
    assert cell["goal"] == "<script>alert('g')</script>"
    assert cell["bottles"][0]["status_label"] == "<b>진행</b>"
    assert cell["bottles"][0]["history"][0]["memo"] == "</script><script>alert('m')</script>"


def test_interactive_html_accepts_precomputed_matches():
    cells = _cells()
    bottles = [_bottle("m", "math", "마플 수1", 600, 240)]
    matches = pb.match_cells(cells, bottles, [])
    html = rh.interactive_weekly_grid_html(cells, WEEK, TODAY, False, matches=matches)
    assert "남은 60%" in html
    assert "작성 중" in html


def test_weekly_grid_html_stays_backward_compatible_without_script():
    cells = _cells()
    plain = rh.weekly_grid_html(cells, WEEK, TODAY, True)   # 기존 시그니처 그대로
    assert "class='wk'" in plain and "자기주도 학습 플랜" in plain
    assert "wkc wkc-study" in plain and "wkc-voca" in plain
    assert "data-key" not in plain and "<script" not in plain
    assert rh.weekly_grid_html(cells).startswith("<div class='wk'>")


def test_iframe_fallback_height_is_generous():
    height = rh.weekly_grid_iframe_height()
    assert isinstance(height, int) and 600 <= height <= 1200


# ── 원장님 화면의 iframe 렌더 헬퍼 ──────────────────────────────────
def test_interactive_frame_uses_st_iframe_content_height(monkeypatch):
    import admin_view

    calls = {}

    class FakeSt:
        def iframe(self, html, **kwargs):
            calls["iframe"] = (html, kwargs)

        def markdown(self, *args, **kwargs):
            calls["markdown"] = (args, kwargs)

    monkeypatch.setattr(admin_view, "st", FakeSt())
    admin_view._interactive_frame("<html></html>", 800)
    assert calls["iframe"][0] == "<html></html>"
    assert calls["iframe"][1] == {"width": "stretch", "height": "content"}
    assert "markdown" not in calls          # st.markdown을 쓰면 <script>가 지워진다


def test_interactive_frame_falls_back_to_components_html(monkeypatch):
    import streamlit.components.v1 as components

    import admin_view

    calls = {}

    class OldSt:
        pass

    monkeypatch.setattr(admin_view, "st", OldSt())
    monkeypatch.setattr(components, "html",
                        lambda html, **kwargs: calls.setdefault("html", (html, kwargs)))
    admin_view._interactive_frame("<html></html>", 790)
    assert calls["html"][0] == "<html></html>"
    assert calls["html"][1]["height"] == 790
    assert calls["html"][1]["scrolling"] is True
