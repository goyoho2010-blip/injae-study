"""자기주도 학습플랜 엑셀 양식 — 생성(다운로드)과 업로드 읽기.

앱의 `📥 학습플랜 엑셀 양식 다운로드` 버튼과 학생에게 건네는 실물 파일(.xlsx)이
모두 이 파일의 `template_bytes()` 하나에서 나온다. 업로드는 `parse_plan_workbook()`.

시트 4장
  1) `학습플랜_입력` — 프로그램이 실제로 읽는 표. 시간 17줄(AM 8 ~ PM 12(밤)) × 월~일 7열.
     고정 칸(VOCA·점심·저녁·인재관)은 음영으로 표시하고, 나머지 칸에 샘플 계획이 들어 있다.
     학생은 이 시트의 칸 글자만 고쳐서 올리면 된다.
  2) `안내문_주의사항` — 9 to 10 운영 기준·작성 원칙·업로드 주의사항.
  3) `참고_교재목록` — 앱의 추천 교재 전체를 과목·교과 범위·교재·분류·권장 단위로 정리.
  4) `샘플시간표` — 고1·고2(균형형) / 고3(수능 집중형) 완성 예시 두 장.

읽을 때의 약속
  - 칸 글자는 앱과 같은 표기(`수학 · 마플수능기출 · 20문항`)를 `weekly.parse_text`로 읽는다.
  - 고정 칸은 지우거나 바꿔도 앱 규칙대로 되살리고, 무엇을 되돌렸는지 알려 준다.
  - 시트·시간 줄·요일 열이 모자라면 적용하지 않고 이유를 돌려준다(errors).
"""

from __future__ import annotations

import io
import math
import re
from datetime import date, datetime
from typing import Any, Mapping

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.page import PageMargins
from openpyxl.worksheet.properties import PageSetupProperties

import plan_service as ps
import weekly as wk

# ── 시트 이름 ────────────────────────────────────────────────────────
SHEET_INPUT = "학습플랜_입력"
SHEET_GUIDE = "안내문_주의사항"
SHEET_BOOKS = "참고_교재목록"
SHEET_SAMPLE = "샘플시간표"
SHEET_NAMES = (SHEET_INPUT, SHEET_GUIDE, SHEET_BOOKS, SHEET_SAMPLE)

# 예전 이름·학생이 이름을 바꾼 경우까지 받아 준다
INPUT_SHEET_ALIASES = ("학습플랜_입력", "학습플랜입력", "학습플랜", "학습 플랜", "입력", "플랜",
                       "자기주도학습플랜", "자기주도 학습플랜", "sheet1")

FONT_NAME = "맑은 고딕"

C_HEAD = "0F172A"        # 표 머리(시간·요일)
C_TITLE = "1D4ED8"       # 제목 띠
C_SUB = "475569"         # 설명 글자
C_LINE = "CBD5E1"        # 테두리
C_TIME = "E2E8F0"        # 시간 열
C_VOCA = "DBEAFE"        # VOCA(고정)
C_MEAL = "F1F5F9"        # 점심·저녁(고정)
C_INJAE = "FEF9C3"       # 인재관(고정)
C_SAT = "0369A1"         # 토요일 머리(흰 글자)
C_SUN = "B91C1C"         # 일요일 머리(흰 글자)
C_NOTE = "FEF3C7"        # 주의 띠
C_GUIDE_HEAD = "EFF6FF"

MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# ── 샘플 계획 ────────────────────────────────────────────────────────
# (요일, 시간) → 칸 글자. 앱과 같은 표기 '과목 · 교재 · 목표량'.
SAMPLE_BALANCED: dict[tuple[str, str], str] = {
    ("mon", "09:00"): "수학 · 마플수능기출 · 20문항",
    ("mon", "10:00"): "수학 · 마플수능기출 · 20문항",
    ("mon", "11:00"): "국어 · 마더텅 수능기출 · 15문항",
    ("mon", "13:00"): "영어 · 자이스토리 영어 독해 기본 · 4지문",
    ("mon", "14:00"): "통합사회 · EBS 수능기출 코어 통합사회 · 10문항",
    ("mon", "15:00"): "국어 · EBS 나비효과 문학 · 20페이지",
    ("mon", "16:00"): "영어 · 천일문 · 2강",
    ("mon", "22:00"): "수학 · 오답 정리 · 5문항",
    ("tue", "09:00"): "영어 · 워드마스터 수능2000 · 80단어",
    ("tue", "10:00"): "수학 · 마플수능기출 · 20문항",
    ("tue", "11:00"): "국어 · EBS 나비효과 독서 · 20페이지",
    ("tue", "13:00"): "한국사 · EBS 수능기출 코어 한국사 · 10문항",
    ("tue", "14:00"): "수학 · 마플수능기출 · 20문항",
    ("tue", "15:00"): "영어 · 천일문 · 2강",
    ("tue", "16:00"): "통합과학 · 자이스토리 통합과학 · 10문항",
    ("tue", "22:00"): "영어 · 오답 정리 · 3지문",
    ("wed", "09:00"): "수학 · 개념원리 · 15문항",
    ("wed", "10:00"): "국어 · 마더텅 수능기출 · 15문항",
    ("wed", "11:00"): "영어 · 자이스토리 영어 독해 기본 · 4지문",
    ("wed", "13:00"): "통합과학 · EBS 수능기출 코어 통합과학 · 10문항",
    ("wed", "14:00"): "수학 · 마플수능기출 · 20문항",
    ("wed", "15:00"): "국어 · EBS 나비효과 문법 · 15페이지",
    ("wed", "16:00"): "영어 · 워드마스터 수능2000 · 80단어",
    ("thu", "09:00"): "영어 · 천일문 · 2강",
    ("thu", "10:00"): "수학 · 마플수능기출 · 20문항",
    ("thu", "11:00"): "국어 · EBS 나비효과 문학 · 20페이지",
    ("thu", "13:00"): "통합사회 · 자이스토리 통합사회 · 10문항",
    ("thu", "14:00"): "영어 · 자이스토리 영어 독해 완성 · 3지문",
    ("thu", "15:00"): "수학 · 개념원리 · 15문항",
    ("thu", "16:00"): "한국사 · 자이스토리 한국사 · 10문항",
    ("thu", "22:00"): "국어 · 오답 정리 · 5문항",
    ("fri", "09:00"): "수학 · 마플수능기출 · 20문항",
    ("fri", "10:00"): "영어 · 워드마스터 수능2000 · 80단어",
    ("fri", "11:00"): "국어 · 마더텅 수능기출 · 15문항",
    ("fri", "13:00"): "수학 · 오답 정리 · 10문항",
    ("fri", "18:00"): "통합과학 · 자이스토리 통합과학 · 10문항",
    ("fri", "19:00"): "영어 · 자이스토리 영어 독해 완성 · 3지문",
    ("sat", "09:00"): "수학 · 마더텅 수능기출 · 30문항",
    ("sat", "10:00"): "국어 · 마더텅 수능기출 · 20문항",
    ("sat", "11:00"): "영어 · 자이스토리 영어 독해 완성 · 4지문",
    ("sat", "13:00"): "통합사회 · EBS 수능기출 코어 통합사회 · 10문항",
    ("sat", "14:00"): "수학 · 주간 오답 정리 · 10문항",
}

SAMPLE_SENIOR: dict[tuple[str, str], str] = {
    ("mon", "09:00"): "수학 · 마플수능기출 · 25문항",
    ("mon", "10:00"): "수학 · 마플수능기출 · 25문항",
    ("mon", "11:00"): "국어 · 마더텅 수능기출 · 20문항",
    ("mon", "13:00"): "영어 · 자이스토리 영어 독해 완성 · 4지문",
    ("mon", "14:00"): "수학 · 마플수능기출 · 20문항",
    ("mon", "15:00"): "국어 · EBS 나비효과 독서 · 20페이지",
    ("mon", "16:00"): "영어 · 천일문 · 2강",
    ("mon", "22:00"): "수학 · 오답 정리 · 10문항",
    ("tue", "09:00"): "영어 · 워드마스터 수능2000 · 100단어",
    ("tue", "10:00"): "수학 · 마플수능기출 · 25문항",
    ("tue", "11:00"): "국어 · EBS 나비효과 문학 · 25페이지",
    ("tue", "13:00"): "영어 · 천일문 · 3강",
    ("tue", "14:00"): "수학 · 마플수능기출 · 20문항",
    ("tue", "15:00"): "국어 · 마더텅 수능기출 · 20문항",
    ("tue", "16:00"): "한국사 · EBS 수능기출 코어 한국사 · 15문항",
    ("tue", "22:00"): "영어 · 오답 정리 · 4지문",
    ("wed", "09:00"): "국어 · 마더텅 수능기출 · 20문항",
    ("wed", "10:00"): "수학 · 마플수능기출 · 25문항",
    ("wed", "11:00"): "영어 · 자이스토리 영어 독해 완성 · 4지문",
    ("wed", "13:00"): "통합과학 · EBS 수능기출 코어 통합과학 · 10문항",
    ("wed", "14:00"): "수학 · 개념원리 · 20문항",
    ("wed", "15:00"): "국어 · EBS 나비효과 문법 · 15페이지",
    ("wed", "16:00"): "영어 · 워드마스터 수능2000 · 100단어",
    ("thu", "09:00"): "영어 · 천일문 · 3강",
    ("thu", "10:00"): "수학 · 마플수능기출 · 25문항",
    ("thu", "11:00"): "국어 · EBS 나비효과 문학 · 25페이지",
    ("thu", "13:00"): "통합사회 · EBS 수능기출 코어 통합사회 · 10문항",
    ("thu", "14:00"): "영어 · 자이스토리 영어 독해 완성 · 4지문",
    ("thu", "15:00"): "수학 · 마플수능기출 · 20문항",
    ("thu", "16:00"): "국어 · 마더텅 수능기출 · 20문항",
    ("thu", "22:00"): "국어 · 오답 정리 · 5문항",
    ("fri", "09:00"): "수학 · 마플수능기출 · 25문항",
    ("fri", "10:00"): "영어 · 워드마스터 수능2000 · 100단어",
    ("fri", "11:00"): "국어 · 마더텅 수능기출 · 20문항",
    ("fri", "13:00"): "수학 · 오답 정리 · 10문항",
    ("fri", "14:00"): "영어 · 천일문 · 3강",
    ("fri", "15:00"): "국어 · EBS 나비효과 독서 · 20페이지",
    ("sat", "09:00"): "수학 · 마더텅 수능기출 · 30문항",
    ("sat", "10:00"): "국어 · 마더텅 수능기출 · 20문항",
    ("sat", "11:00"): "영어 · 자이스토리 영어 독해 완성 · 4지문",
    ("sat", "13:00"): "수학 · 오답 정리 · 15문항",
    ("sat", "14:00"): "국어 · 오답 정리 · 10문항",
}

def sample_cells(senior: bool = False) -> dict:
    """샘플 계획을 앱의 칸(dict)으로 — 양식에 채우고, 같은지 견줄 때 쓴다."""
    spec = SAMPLE_SENIOR if senior else SAMPLE_BALANCED
    cells: dict[str, dict[str, dict]] = {}
    for (day, row), text in spec.items():
        parsed = wk.parse_text(text)
        if parsed:
            cells.setdefault(day, {})[row] = parsed
    return wk.normalize_cells(cells)


# ── 글자 폭 계산(칸 너비에 맞춰 줄 높이를 잡는다) ─────────────────────
def _display_width(text: Any) -> int:
    total = 0
    for ch in str(text or ""):
        total += 2 if ord(ch) > 0x2000 else 1
    return total


def _row_height(text: str, column_width: float, base: float = 15.0, pad: float = 6.0) -> float:
    return _row_height_width(_display_width(text), column_width, base, pad)


def _row_height_width(width: float, column_width: float, base: float = 15.0,
                      pad: float = 6.0) -> float:
    usable = max(4.0, float(column_width) - 1.2)
    lines = max(1, math.ceil(float(width or 0) / usable))
    return max(base + pad, base * lines + pad)


# ── 공통 스타일 ──────────────────────────────────────────────────────
def _side() -> Side:
    return Side(style="thin", color=C_LINE)


def _border() -> Border:
    thin = _side()
    return Border(left=thin, right=thin, top=thin, bottom=thin)


def _fill(color: str) -> PatternFill:
    return PatternFill("solid", start_color=color)


def _font(size: float = 10, bold: bool = False, color: str = "1F2937") -> Font:
    return Font(name=FONT_NAME, size=size, bold=bold, color=color)


CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)
TOP_LEFT = Alignment(horizontal="left", vertical="top", wrap_text=True)


def _title_band(ws, text: str, last_col: int, row: int = 1, color: str = C_TITLE) -> None:
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=last_col)
    cell = ws.cell(row=row, column=1, value=text)
    cell.font = _font(14, True, "FFFFFF")
    cell.fill = _fill(color)
    cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[row].height = 28


def _note_row(ws, text: str, last_col: int, row: int, fill: str = C_NOTE,
              color: str = "92400E", bold: bool = False, width: float = 100) -> None:
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=last_col)
    cell = ws.cell(row=row, column=1, value=text)
    cell.font = _font(9.5, bold, color)
    cell.fill = _fill(fill)
    cell.alignment = LEFT
    ws.row_dimensions[row].height = _row_height(text, width, 12.5, 6)


# ── 시트 1: 학습플랜_입력 ────────────────────────────────────────────
DAY_COL_WIDTH = 28
TIME_COL_WIDTH = 14
INPUT_HEADER_ROW = 5
INPUT_FIRST_ROW = 6
INPUT_LAST_ROW = INPUT_FIRST_ROW + len(wk.ROWS) - 1


def _fill_input_sheet(ws, cells: Mapping, week: date | None, sample_used: bool) -> None:
    ws.sheet_properties.tabColor = "1D4ED8"
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = TIME_COL_WIDTH
    for i in range(len(wk.DAY_KEYS)):
        ws.column_dimensions[get_column_letter(2 + i)].width = DAY_COL_WIDTH
    last_col = 1 + len(wk.DAY_KEYS)

    _title_band(ws, "🫙 [횡성인재육성관 · 9 to 10] 자기주도 학습플랜 — 입력 시트", last_col)
    _note_row(ws, "① 이 시트의 칸 글자만 고치면 됩니다. 시간(AM 8 ~ PM 12) 17줄과 월~일 7열은 그대로 두세요. "
                  "② 다 적었으면 앱의 [자기주도 학습플랜 작성] 탭에서 이 파일을 올리고 [적용]을 누릅니다.",
              last_col, 2, fill="EFF6FF", color=C_SUB, width=DAY_COL_WIDTH * 7)

    ws.cell(row=3, column=1, value="적용 주 (월요일)").font = _font(10, True, "1F2937")
    ws.cell(row=3, column=1).alignment = Alignment(horizontal="right", vertical="center")
    week_cell = ws.cell(row=3, column=2)
    if week:
        week_cell.value = datetime(week.year, week.month, week.day)
        week_cell.number_format = "yyyy-mm-dd (aaa)"
    week_cell.font = _font(10.5, True, "1D4ED8")
    week_cell.fill = _fill("DBEAFE")
    week_cell.alignment = CENTER
    week_cell.border = _border()
    ws.merge_cells(start_row=3, start_column=3, end_row=3, end_column=last_col)
    hint = ws.cell(row=3, column=3,
                   value="← 이 주의 계획으로 들어갑니다. 비워 두면 앱에서 보고 있는 주에 들어갑니다."
                         + (f"  (지금: {ps.week_label(week)})" if week else ""))
    hint.font = _font(9.5, False, C_SUB)
    hint.alignment = LEFT
    ws.row_dimensions[3].height = 22

    sample_note = ("이 양식에는 예시(샘플) 계획이 채워져 있습니다 — 내 계획으로 고쳐서 올리세요. "
                   "빈 표로 시작하려면 예시 글자만 지우면 됩니다(고정 칸은 그대로)."
                   if sample_used else
                   "지금 작성해 둔 계획이 그대로 들어 있습니다 — 고칠 칸만 고쳐서 올리세요.")
    _note_row(ws, "③ " + sample_note, last_col, 4, fill="F1F5F9", color="334155",
              width=DAY_COL_WIDTH * 7)

    # 머리글
    head = ws.cell(row=INPUT_HEADER_ROW, column=1, value="시간")
    head.font = _font(10.5, True, "FFFFFF")
    head.fill = _fill(C_HEAD)
    head.alignment = CENTER
    head.border = _border()
    for i, label in enumerate(wk.DAY_LABELS):
        cell = ws.cell(row=INPUT_HEADER_ROW, column=2 + i, value=label)
        cell.font = _font(10.5, True, "FFFFFF")
        cell.fill = _fill(C_SAT if label == "토" else C_SUN if label == "일" else C_HEAD)
        cell.alignment = CENTER
        cell.border = _border()
    ws.row_dimensions[INPUT_HEADER_ROW].height = 24
    ws.freeze_panes = f"B{INPUT_FIRST_ROW}"

    clean = wk.normalize_cells(cells)
    longest = {row["key"]: 0 for row in wk.ROWS}
    for i, row_spec in enumerate(wk.ROWS):
        r = INPUT_FIRST_ROW + i
        row_key = row_spec["key"]
        time_cell = ws.cell(row=r, column=1, value=row_spec["label"])
        time_cell.font = _font(9.5, True, "334155")
        time_cell.fill = _fill(C_TIME)
        time_cell.alignment = CENTER
        time_cell.border = _border()
        for j, day in enumerate(wk.DAY_KEYS):
            cell = ws.cell(row=r, column=2 + j)
            cell.border = _border()
            cell.alignment = LEFT
            if wk.is_fixed(day, row_key):
                fixed = wk.FIXED_CELLS[(day, row_key)]
                text = wk.cell_text(fixed)
                cell.value = text
                color = {wk.KIND_VOCA: C_VOCA, wk.KIND_MEAL: C_MEAL,
                         wk.KIND_INJAE: C_INJAE}.get(fixed.get("kind"), C_MEAL)
                cell.fill = _fill(color)
                cell.font = _font(9.5, True, "475569")
                cell.alignment = CENTER
                longest[row_key] = max(longest[row_key], _display_width(text))
                continue
            text = wk.cell_text(clean.get(day, {}).get(row_key))
            cell.value = text or None
            cell.font = _font(9.5)
            longest[row_key] = max(longest[row_key], _display_width(text))
        ws.row_dimensions[r].height = max(24.0, min(72.0, _row_height_width(
            longest[row_key], DAY_COL_WIDTH, 13.0, 6)))

    # 인쇄
    ws.print_area = f"A1:{get_column_letter(last_col)}{INPUT_LAST_ROW}"
    ws.print_title_rows = f"{INPUT_HEADER_ROW}:{INPUT_HEADER_ROW}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = 9          # A4
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_margins = PageMargins(left=0.4, right=0.4, top=0.5, bottom=0.5)


# ── 시트 2: 안내문_주의사항 ──────────────────────────────────────────
GUIDE_SECTIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("9 to 10 운영 기준", (
        "정규 운영: 2027-02-28까지 · 정규 시간표 09:00 ~ 22:50 (📌 고정 주간 일정도 2027-02-28까지 반복).",
        "대한민국 공휴일·명절·국경일은 자동 휴관입니다 — 그날은 계획·미실행 판정에서 빠집니다.",
        "희망자 선택: 오전 자율학습(1~3교시), 사과탐 특강(수·금 18:00~). 전원 의무: 특강 국영수(월·화·목 14:00~17:00), 정규수업(월·화·목 18:00~22:50).",
        "하루 시작 09:00 · 마감 22:50이 기본 기준입니다(학생이 자기 화면에서 바꿀 수 있습니다). 기준을 넘겨 누르면 '지각'으로 기록됩니다.",
    )),
    ("자기주도 학습플랜 작성 원칙", (
        "1일 자기주도 학습 5시간 이상을 기본으로 잡습니다.",
        "국/영/수는 2시간 이상, 탐구는 1.5시간 이상 — 과목이 한쪽으로 몰리지 않게 합니다.",
        "학습 비중은 내신 30 + 수능 70. 3월 모의평가는 연습이 아닙니다.",
        "선택한 교재는 1회독 완독을 목표로 잡고, 수능 최저 목표를 함께 적어 둡니다.",
        "한 칸(1시간)에는 교재 하나·목표량 하나만 적습니다. 같은 교재를 여러 칸에 나눠 적으면 주간 목표량이 합쳐져 교재 병 하나가 됩니다.",
    )),
    ("고정 칸 (프로그램이 지키는 칸)", (
        "월·화·금 AM 8 (08:00~09:00): VOCA — 파란 음영.",
        "월~금 AM 12(낮) 12:00~13:00: 점심 / PM 5 17:00~18:00: 저녁 — 회색 음영.",
        "월·화·목 PM 6~PM 9 (18:00~22:00): 인재관 정규수업 — 노란 음영.",
        "고정 칸은 지우거나 다른 글자를 넣어도 프로그램이 원래대로 되살립니다(업로드할 때 무엇을 되돌렸는지 알려 줍니다).",
    )),
    ("엑셀 작성 주의사항", (
        "시트 이름 '학습플랜_입력'과 시간 열(AM 8 ~ PM 12(밤))·요일 열(월~일) 이름을 바꾸지 마세요. 이름을 바꾸면 읽지 못합니다.",
        "셀 병합을 하지 마세요. 병합한 칸은 읽을 수 없습니다.",
        "줄을 지우거나 더하지 마세요 — 시간 17줄 × 요일 7열 그대로여야 합니다.",
        "한 칸 표기: '과목 · 교재 · 목표량' (예: 수학 · 마플수능기출 · 20문항). 가운데점(·)이나 / , > 로 나눠도 됩니다.",
        "과목 이름: 국어 · 수학 · 영어 · 한국사 · 탐구1(통합사회) · 탐구2(통합과학). '통합사회', '통합과학', '통사', '통과'로 적어도 알아봅니다.",
        "목표량 단위: 문항 · 페이지 · 단어 · 강 · 분 · 회 · 지문 · 세트. 단위를 빼고 숫자만 적으면 '문항'으로 봅니다.",
        "한 칸 글자는 40자 안쪽으로 적으세요(넘으면 잘립니다). 교재 이름이 길면 줄임말을 써도 됩니다.",
        "빈칸은 비워 두세요 — 빈칸은 '계획 없음'입니다. 지우개로 지우면 됩니다.",
        "파일은 .xlsx 로 저장하세요(.xls·.csv·구글 시트는 읽지 않습니다).",
        "샘플(예시) 글자가 남아 있으면 그대로 내 계획이 됩니다 — 올리기 전에 지우거나 내 계획으로 고치세요.",
        "여러 주를 한 파일에 담지 않습니다. 한 파일 = 한 주입니다.",
    )),
    ("매일 운영 · 알림 규칙", (
        "미실행: 마지막 차감 뒤 휴관일을 뺀 2일이 지나도 차감이 없으면 '주의', 3일이면 '경고'가 뜹니다.",
        "보류: 사정이 있으면 ⏸️ 보류를 2~5일 골라 두세요. 그동안은 미실행 경고에서 빠지고 '보류 중 (D-N)'으로 보입니다.",
        "완독: 잔량이 0이 된 교재는 진행 중 목록에서 빠져 🏆 완독 트로피 선반에 남습니다.",
        "🔥 연속 정시: 휴관일·일요일을 뺀 학습일에 정시 시작 + 정시 마감을 이어간 날 수입니다. 하루 지각하면 끊깁니다.",
        "📝 1줄 메모: 마감할 때 남긴 한 줄이 다음 학습일 화면 위에 '복습'으로 떠오릅니다.",
    )),
    ("올린 뒤 확인", (
        "업로드하면 표 미리보기와 함께 '무엇이 바뀌는지'(새로 넣음·고침·지움)를 먼저 보여 줍니다.",
        "[이 플랜을 ○○ 주에 적용하기]를 눌러야 저장됩니다. 적용 전에는 아무것도 바뀌지 않습니다.",
        "이미 확정한 주에 적용하면 확정이 풀립니다 — 표를 확인하고 [주간 계획 확정]을 다시 누르면 교재 병이 새 계획으로 다시 맞춰집니다.",
        "적용한 계획은 수파베이스에 저장되어 앱을 닫았다 열어도 그대로 남습니다.",
    )),
)


def _fill_guide_sheet(ws) -> None:
    ws.sheet_properties.tabColor = "0F766E"
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 4
    ws.column_dimensions["B"].width = 112
    _title_band(ws, "📖 9 to 10 자기주도 학습플랜 — 안내문 · 주의사항", 2, color="0F766E")
    row = 2
    _note_row(ws, "이 시트는 읽기만 하세요. 실제로 올리는 표는 '학습플랜_입력' 시트입니다.", 2, row,
              fill="EFF6FF", color=C_SUB, width=116)
    row += 2
    for title, lines in GUIDE_SECTIONS:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=2)
        cell = ws.cell(row=row, column=1, value=f"■ {title}")
        cell.font = _font(11.5, True, "0F172A")
        cell.fill = _fill(C_GUIDE_HEAD)
        cell.alignment = Alignment(horizontal="left", vertical="center")
        ws.row_dimensions[row].height = 24
        row += 1
        for index, line in enumerate(lines, start=1):
            num = ws.cell(row=row, column=1, value=f"{index}")
            num.font = _font(9, False, "64748B")
            num.alignment = Alignment(horizontal="center", vertical="top")
            body = ws.cell(row=row, column=2, value=line)
            body.font = _font(10)
            body.alignment = TOP_LEFT
            ws.row_dimensions[row].height = _row_height("  " + line, 112, 14.0, 5)
            row += 1
        row += 1
    ws.page_setup.orientation = "portrait"
    ws.page_setup.paperSize = 9
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0


# ── 시트 3: 참고_교재목록 ────────────────────────────────────────────
BOOK_NOTES: dict[str, tuple[str, str, str]] = {
    # 교재명: (분류, 권장 단위, 한 줄 설명)
    "마더텅 수능기출": ("기출 문항집", "문항", "기출을 넓게 풀어 약점을 찾기 좋습니다. 오답 정리와 함께."),
    "EBS 나비효과 문학": ("개념+기출", "페이지", "문학 개념과 기출 작품을 함께 정리합니다."),
    "EBS 나비효과 독서": ("개념+기출", "페이지", "독서 지문 유형을 개념과 함께 익힙니다."),
    "EBS 나비효과 문법": ("개념+기출", "페이지", "화법과 언어(문법) 개념을 정리합니다."),
    "28 수능대비 자이스토리 화법": ("기출 문제집", "문항", "화법과 언어 기출을 유형별로 풉니다."),
    "28 수능대비 자이스토리 독서": ("기출 문제집", "문항", "독서 기출을 유형별로 풉니다."),
    "28 수능대비 자이스토리 문학": ("기출 문제집", "문항", "문학 기출을 갈래별로 풉니다."),
    "수학의 바이블": ("개념서", "페이지", "개념 설명이 자세해 처음 배우는 단원에 적합합니다."),
    "개념원리": ("개념서", "페이지", "개념과 기본 문제 중심 — 내신 기본기를 잡습니다."),
    "센": ("유형 문제집", "문항", "기본 유형을 반복해 손에 익히는 문제집입니다."),
    "마플수능기출": ("기출 문제집", "문항", "기출 문항 수가 많아 반복 학습에 적합합니다."),
    "자이스토리": ("기출 문제집", "문항", "수학 기출을 단원·난이도별로 풉니다."),
    "마더텅": ("기출 문제집", "문항", "수학 기출을 단원별로 넓게 풉니다."),
    "EBS 수능기출 코어 통합사회": ("기출 문항집", "문항", "통합사회 기출을 개념과 함께 정리합니다."),
    "자이스토리 통합사회": ("기출 문제집", "문항", "통합사회 기출을 단원별로 풉니다."),
    "EBSi RE:BOOT 통합사회": ("개념 정리", "페이지", "통합사회 개념을 압축해 정리합니다."),
    "EBS 수능기출 코어 통합과학": ("기출 문항집", "문항", "통합과학 기출을 개념과 함께 정리합니다."),
    "자이스토리 통합과학": ("기출 문제집", "문항", "통합과학 기출을 단원별로 풉니다."),
    "EBSi RE:BOOT 통합과학": ("개념 정리", "페이지", "통합과학 개념을 압축해 정리합니다."),
    "워드마스터 수능2000": ("어휘집", "단어", "하루 80~100단어씩 반복 — VOCA 칸과 함께 쓰기 좋습니다."),
    "천일문": ("구문서", "강", "문장 해석(구문) 훈련 — 하루 2~3강씩."),
    "EBS 수능 스타트 영어": ("개념+기출", "페이지", "영어 기본기를 다지는 입문 교재입니다."),
    "자이스토리 영어 독해 기본": ("독해 문제집", "지문", "지문 수로 목표량을 잡기 좋습니다."),
    "자이스토리 영어 독해 완성": ("독해 문제집", "지문", "완성 단계 독해 — 지문 수로 목표량을 잡습니다."),
    "EBS 수능기출 코어 한국사": ("기출 문항집", "문항", "한국사 기출을 개념과 함께 정리합니다."),
    "자이스토리 한국사": ("기출 문제집", "문항", "한국사 기출을 시대별로 풉니다."),
}

BOOK_HEADERS = ("과목", "교과 범위", "교재명", "분류", "권장 단위", "이럴 때 · 한 줄 설명")
BOOK_WIDTHS = (10, 24, 26, 14, 10, 52)


def _fill_books_sheet(ws) -> None:
    ws.sheet_properties.tabColor = "7C3AED"
    ws.sheet_view.showGridLines = False
    last_col = len(BOOK_HEADERS)
    for i, width in enumerate(BOOK_WIDTHS, start=1):
        ws.column_dimensions[get_column_letter(i)].width = width
    _title_band(ws, "📚 9 to 10 추천 교재 목록 (앱의 '추천 교재로 칸 채우기'와 같은 목록)", last_col,
                color="7C3AED")
    _note_row(ws, "교재는 예시입니다 — 학원·학교에서 쓰는 교재가 있으면 그 교재명을 그대로 적어도 됩니다. "
                  "권장 단위는 목표량을 셀 때 쓰기 좋은 단위입니다.", last_col, 2,
              fill="F5F3FF", color="5B21B6", width=sum(BOOK_WIDTHS))
    head_row = 4
    for i, header in enumerate(BOOK_HEADERS, start=1):
        cell = ws.cell(row=head_row, column=i, value=header)
        cell.font = _font(10.5, True, "FFFFFF")
        cell.fill = _fill("4C1D95")
        cell.alignment = CENTER
        cell.border = _border()
    ws.row_dimensions[head_row].height = 24
    ws.freeze_panes = f"A{head_row + 1}"
    row = head_row + 1
    for subject_id, info in wk.RECOMMENDED.items():
        books = info.get("books") or ()
        for index, book in enumerate(books):
            kind, unit, note = BOOK_NOTES.get(book, ("", "", ""))
            values = (ps.SUBJECT_LABELS.get(subject_id, subject_id) if index == 0 else "",
                      info.get("scope", "") if index == 0 else "",
                      book, kind, unit or ps.DEFAULT_UNIT, note)
            for col, value in enumerate(values, start=1):
                cell = ws.cell(row=row, column=col, value=value or None)
                cell.font = _font(9.5, col == 3)
                cell.alignment = CENTER if col in (1, 4, 5) else LEFT
                cell.border = _border()
            ws.row_dimensions[row].height = _row_height(note, BOOK_WIDTHS[-1], 13.0, 5)
            row += 1
        row += 0
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = 9
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = f"{head_row}:{head_row}"


# ── 시트 4: 샘플시간표 ───────────────────────────────────────────────
def _draw_sample_block(ws, start_row: int, title: str, cells: Mapping, memo: str,
                       last_col: int) -> int:
    """샘플 표 한 장(제목·요약·17줄)을 그린다. 다음에 그릴 행 번호를 돌려준다."""
    ws.merge_cells(start_row=start_row, start_column=1, end_row=start_row, end_column=last_col)
    cell = ws.cell(row=start_row, column=1, value=title)
    cell.font = _font(12, True, "FFFFFF")
    cell.fill = _fill("0F766E")
    cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[start_row].height = 24

    ws.merge_cells(start_row=start_row + 1, start_column=1, end_row=start_row + 1, end_column=last_col)
    memo_cell = ws.cell(row=start_row + 1, column=1, value=memo)
    memo_cell.font = _font(9.5, False, "0F766E")
    memo_cell.fill = _fill("ECFDF5")
    memo_cell.alignment = LEFT
    ws.row_dimensions[start_row + 1].height = _row_height(memo, DAY_COL_WIDTH * 7, 12.5, 5)

    head_row = start_row + 2
    head = ws.cell(row=head_row, column=1, value="시간")
    head.font = _font(10, True, "FFFFFF")
    head.fill = _fill(C_HEAD)
    head.alignment = CENTER
    head.border = _border()
    for i, label in enumerate(wk.DAY_LABELS):
        day_cell = ws.cell(row=head_row, column=2 + i, value=label)
        day_cell.font = _font(10, True, "FFFFFF")
        day_cell.fill = _fill(C_SAT if label == "토" else C_SUN if label == "일" else C_HEAD)
        day_cell.alignment = CENTER
        day_cell.border = _border()
    ws.row_dimensions[head_row].height = 22

    clean = wk.normalize_cells(cells)
    row = head_row + 1
    for row_spec in wk.ROWS:
        row_key = row_spec["key"]
        time_cell = ws.cell(row=row, column=1, value=row_spec["label"])
        time_cell.font = _font(9, True, "334155")
        time_cell.fill = _fill(C_TIME)
        time_cell.alignment = CENTER
        time_cell.border = _border()
        longest = 0
        for j, day in enumerate(wk.DAY_KEYS):
            item = clean.get(day, {}).get(row_key)
            text = wk.cell_text(item)
            cell = ws.cell(row=row, column=2 + j, value=text or None)
            cell.border = _border()
            cell.font = _font(9)
            cell.alignment = LEFT
            if item and item.get("kind") in wk.FIXED_KINDS:
                color = {wk.KIND_VOCA: C_VOCA, wk.KIND_MEAL: C_MEAL,
                         wk.KIND_INJAE: C_INJAE}.get(item.get("kind"), C_MEAL)
                cell.fill = _fill(color)
                cell.font = _font(9, True, "475569")
                cell.alignment = CENTER
            longest = max(longest, _display_width(text))
        ws.row_dimensions[row].height = max(22.0, _row_height_width(
            longest, DAY_COL_WIDTH, 12.5, 5))
        row += 1

    # 요일별 학습 시간 요약
    summary = wk.summary(cells)
    row += 1
    ws.cell(row=row, column=1, value="학습 시간").font = _font(9.5, True, "0F766E")
    ws.cell(row=row, column=1).fill = _fill("ECFDF5")
    ws.cell(row=row, column=1).border = _border()
    for i, day in enumerate(wk.DAY_KEYS):
        minutes = summary["per_day"].get(day, 0)
        cell = ws.cell(row=row, column=2 + i, value=f"{minutes // 60}시간" if minutes else "—")
        cell.font = _font(9, True, "0F766E")
        cell.fill = _fill("ECFDF5")
        cell.alignment = CENTER
        cell.border = _border()
    row += 1
    total = ps.minutes_label(summary["minutes"])
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=last_col)
    total_cell = ws.cell(row=row, column=1,
                         value=f"주간 자기주도 학습 {total} · 학습 칸 {summary['custom_count']}개 · "
                               f"과목별: " + ", ".join(
                                   f"{ps.SUBJECT_LABELS[sid]} {ps.minutes_label(minutes)}"
                                   for sid, minutes in summary["per_subject"].items() if minutes))
    total_cell.font = _font(9.5, True, "334155")
    total_cell.fill = _fill("F1F5F9")
    total_cell.alignment = LEFT
    ws.row_dimensions[row].height = _row_height(total_cell.value, DAY_COL_WIDTH * 7, 13.0, 5)
    return row + 2


def _fill_sample_sheet(ws) -> None:
    ws.sheet_properties.tabColor = "0F766E"
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = TIME_COL_WIDTH
    for i in range(len(wk.DAY_KEYS)):
        ws.column_dimensions[get_column_letter(2 + i)].width = DAY_COL_WIDTH
    last_col = 1 + len(wk.DAY_KEYS)
    _title_band(ws, "🧭 샘플 시간표 — 이렇게 적으면 됩니다(그대로 올려도 됩니다)", last_col,
                color="0F766E")
    _note_row(ws, "샘플은 참고용입니다. 내 계획은 '학습플랜_입력' 시트에 적어 올리세요. "
                  "고정 칸(파랑 VOCA · 회색 식사 · 노랑 인재관)은 프로그램이 지키는 칸입니다.",
              last_col, 2, fill="ECFDF5", color="0F766E", width=DAY_COL_WIDTH * 7)
    start = 4
    start = _draw_sample_block(
        ws, start, "① 고1·고2 — 내신·수능 균형형 (주 5일 + 토 보충, 일요일 휴식)",
        sample_cells(False),
        "오전에 수학·국어·영어를 고르게 두고, 오후에 탐구와 오답 정리. 평일 인재관(노랑) 시간은 그대로 둡니다.",
        last_col)
    _draw_sample_block(
        ws, start, "② 고3 — 수능 집중형 (국·수·영 비중 확대, 탐구 최소)",
        sample_cells(True),
        "국·수·영을 하루 2시간 이상씩, 탐구는 1과목 1시간. 밤 10시 칸은 오답 정리에 씁니다.",
        last_col)
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = 9
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0


# ── 양식 만들기 ──────────────────────────────────────────────────────
def file_name(week: Any = None) -> str:
    start = ps.week_start(week)
    tail = f"_{start.isoformat()}" if start else ""
    return f"인재관_9to10_학습플랜{tail}.xlsx"


def template_bytes(cells: Any = None, week: Any = None) -> bytes:
    """업로드용 엑셀(.xlsx) 한 벌을 만든다.

    cells 를 주면 그 계획을 입력 시트에 채운다(앱에서 '내 계획 내려받기').
    주지 않으면 샘플 계획이 채워진 빈 양식이 된다(앱과 실물 파일 모두 이 함수).
    """
    start = ps.week_start(week)
    sample_used = True
    clean: Mapping = {}
    if cells is not None and wk.has_custom(cells):
        clean = wk.normalize_cells(cells)
        sample_used = False
    else:
        clean = sample_cells(False)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = SHEET_INPUT
    _fill_input_sheet(ws, clean, start, sample_used)
    _fill_guide_sheet(wb.create_sheet(SHEET_GUIDE))
    _fill_books_sheet(wb.create_sheet(SHEET_BOOKS))
    _fill_sample_sheet(wb.create_sheet(SHEET_SAMPLE))
    wb.active = 0
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ── 읽기 ────────────────────────────────────────────────────────────
DAY_ALIASES: dict[str, str] = {
    "월": "mon", "화": "tue", "수": "wed", "목": "thu", "금": "fri", "토": "sat", "일": "sun",
    "월요일": "mon", "화요일": "tue", "수요일": "wed", "목요일": "thu", "금요일": "fri",
    "토요일": "sat", "일요일": "sun", "mon": "mon", "tue": "tue", "wed": "wed", "thu": "thu",
    "fri": "fri", "sat": "sat", "sun": "sun", "monday": "mon", "tuesday": "tue",
    "wednesday": "wed", "thursday": "thu", "friday": "fri", "saturday": "sat", "sunday": "sun",
}

_TIME_HHMM = re.compile(r"(\d{1,2})\s*:\s*(\d{1,2})")
_AMPM = re.compile(r"(am|pm|오전|오후)\s*(\d{1,2})")


def _norm(text: Any) -> str:
    return re.sub(r"\s+", "", str(text or "")).lower()


def time_key(text: Any) -> str:
    """'AM 8' · 'am8' · '08:00' · '오전 8시' · '8:00~9:00' → '08:00' (표의 줄 키)."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    norm = _norm(raw)
    for label, key in wk.ROW_BY_LABEL.items():
        if _norm(label) == norm:
            return key
    match = _TIME_HHMM.search(raw)
    if match:
        hour = int(match.group(1))
        if hour in (0, 1) and int(match.group(2)) == 0:
            hour = 24
        key = f"{hour:02d}:00"
        return key if key in wk.ROW_BY_KEY else ""
    match = _AMPM.search(norm)
    if match:
        number = int(match.group(2))
        evening = match.group(1) in ("pm", "오후")
        hour = (number % 12) + (12 if evening else 0)
        if not evening and number == 12:
            hour = 12
        if evening and number == 12:
            hour = 24
        key = f"{hour:02d}:00"
        return key if key in wk.ROW_BY_KEY else ""
    match = re.fullmatch(r"(\d{1,2})(?:시|:00)?", norm)
    if match:
        key = f"{int(match.group(1)):02d}:00"
        return key if key in wk.ROW_BY_KEY else ""
    return ""


def day_key(text: Any) -> str:
    return DAY_ALIASES.get(_norm(text), "")


def _cell_str(value: Any) -> str:
    """칸 값을 글자로 — 숫자 30.0은 '30', 날짜는 ISO로."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat() if not (value.hour or value.minute) else value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _find_sheet(wb):
    """입력 시트 찾기 — 이름이 조금 달라도('학습플랜 12-21' 등) 알아본다."""
    for name in INPUT_SHEET_ALIASES:
        for sheet_name in wb.sheetnames:
            if _norm(sheet_name) == _norm(name):
                return wb[sheet_name]
    for sheet_name in wb.sheetnames:
        norm = _norm(sheet_name)
        if "학습플랜" in norm or "자기주도" in norm:
            return wb[sheet_name]
    return None


def _scan_grid(ws) -> dict:
    """표의 머리글 행·요일 열·시간 줄을 찾는다."""
    day_cols: dict[str, int] = {}
    header_row = 0
    max_row = min(ws.max_row, 20)
    max_col = min(ws.max_column, 16)
    for r in range(1, max_row + 1):
        found: dict[str, int] = {}
        for c in range(1, max_col + 1):
            key = day_key(ws.cell(row=r, column=c).value)
            if key and key not in found:
                found[key] = c
        if len(found) >= 5:
            day_cols, header_row = found, r
            break
    row_map: dict[str, int] = {}
    if header_row:
        for r in range(header_row + 1, min(ws.max_row, header_row + 30) + 1):
            for c in range(1, max_col + 1):
                if c in day_cols.values():
                    continue
                key = time_key(ws.cell(row=r, column=c).value)
                if key and key not in row_map:
                    row_map[key] = r
                    break
    return {"header_row": header_row, "day_cols": day_cols, "row_map": row_map}


def _find_week(ws) -> date | None:
    """'적용 주 (월요일)' 옆의 날짜."""
    for r in range(1, min(ws.max_row, 8) + 1):
        for c in range(1, min(ws.max_column, 6) + 1):
            label = _norm(ws.cell(row=r, column=c).value)
            if not label or ("적용주" not in label and "주시작" not in label):
                continue
            for cc in range(c + 1, min(c + 4, ws.max_column) + 1):
                raw = ws.cell(row=r, column=cc).value
                parsed = ps.parse_date(raw)
                if parsed:
                    return parsed
    return None


def _week_from_sheet_name(name: str) -> date | None:
    match = re.search(r"(\d{4})[-._](\d{2})[-._](\d{2})", str(name or ""))
    if not match:
        return None
    return ps.parse_date(f"{match.group(1)}-{match.group(2)}-{match.group(3)}")


def _custom_only(cells: Any) -> dict[str, dict[str, str]]:
    clean = wk.normalize_cells(cells)
    out: dict[str, dict[str, str]] = {}
    for day, rows in clean.items():
        for row, cell in rows.items():
            if cell.get("kind") == wk.KIND_CUSTOM:
                out.setdefault(day, {})[row] = wk.cell_text(cell)
    return out


def diff_cells(old: Any, new: Any) -> dict:
    """적용하면 무엇이 바뀌는지 — 새로 넣음·고침·지움·그대로."""
    before, after = _custom_only(old), _custom_only(new)

    def flat(data: dict[str, dict[str, str]]) -> dict[str, str]:
        return {f"{day}|{row}": text for day, rows in data.items() for row, text in rows.items()}

    a, b = flat(before), flat(after)
    added = [key for key in b if key not in a]
    removed = [key for key in a if key not in b]
    changed = [key for key in a if key in b and a[key] != b[key]]

    def label(key: str) -> str:
        day, row = key.split("|", 1)
        return f"{ps.DAY_KEY_TO_LABEL.get(day, day)} {wk.ROW_BY_KEY[row]['label']}"

    return {"added": len(added), "changed": len(changed), "removed": len(removed),
            "same": len(a) - len(changed) - len(removed), "total": len(b),
            "added_keys": [label(k) for k in added], "changed_keys": [label(k) for k in changed],
            "removed_keys": [label(k) for k in removed]}


def diff_text(diff: Mapping) -> str:
    """'칸 12개 반영 — 새로 3 · 고침 5 · 지움 4 · 그대로 0'."""
    parts = [f"새로 {diff.get('added', 0)}", f"고침 {diff.get('changed', 0)}",
             f"지움 {diff.get('removed', 0)}", f"그대로 {diff.get('same', 0)}"]
    return f"칸 {diff.get('total', 0)}개 — " + " · ".join(parts)


def _parse_result() -> dict:
    return {"ok": False, "cells": None, "errors": [], "notices": [], "sheet": "",
            "week_start": None, "summary": {}, "sample_left": False, "fixed_changed": [],
            "count": 0}


def parse_plan_workbook(data: bytes) -> dict:
    """업로드한 학습플랜 엑셀을 읽는다.

    돌려주는 값
      ok          적용할 수 있는가(errors가 없고 cells가 있을 때 True)
      cells       앱의 칸(dict) — 고정 칸을 되살린 상태
      errors      적용을 막는 문제(시트 없음·요일 열 빠짐·시간 줄 빠짐 등)
      notices     알려 줄 것(고정 칸을 되돌림·글자 잘림·빈 계획 등)
      week_start  엑셀에 적힌 주(월요일) 또는 None
      summary     주간 학습 시간·칸 수 등
      sample_left 엑셀의 샘플이 그대로인가
    """
    result = _parse_result()
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    except Exception as exc:  # noqa: BLE001 - 깨진 파일·다른 형식
        result["errors"].append(f"엑셀 파일을 열 수 없습니다(.xlsx인지 확인해 주세요): {exc}")
        return result

    ws = _find_sheet(wb)
    if ws is None:
        result["errors"].append(
            f"'{SHEET_INPUT}' 시트를 찾지 못했습니다. 시트 이름을 바꾸지 말고 양식을 그대로 쓰세요"
            f"(지금 시트: {', '.join(wb.sheetnames)}).")
        return result
    return _parse_plan_sheet(ws)


def _parse_plan_sheet(ws) -> dict:
    """표 한 장(시트)을 읽는다 — 단일 업로드와 여러 학생 일괄 업로드가 같은 코드를 쓴다."""
    result = _parse_result()
    result["sheet"] = ws.title

    grid = _scan_grid(ws)
    missing_days = [label for label, key in zip(wk.DAY_LABELS, wk.DAY_KEYS)
                    if key not in grid["day_cols"]]
    if grid["header_row"] == 0:
        result["errors"].append("월~일 요일 머리글을 찾지 못했습니다. 표의 첫 줄(시간·월~일)을 지우지 마세요.")
        return result
    if missing_days:
        result["errors"].append("요일 열이 빠졌습니다: " + ", ".join(missing_days) +
                                " — 월~일 7열이 그대로 있어야 합니다.")
    missing_rows = [row["label"] for row in wk.ROWS if row["key"] not in grid["row_map"]]
    if missing_rows:
        result["errors"].append("시간 줄이 빠졌습니다: " + ", ".join(missing_rows) +
                                " — 17줄(AM 8 ~ PM 12)이 그대로 있어야 합니다.")
    if result["errors"]:
        return result

    week = _find_week(ws) or _week_from_sheet_name(ws.title)
    result["week_start"] = ps.week_start(week) if week else None

    cells: dict[str, dict[str, dict]] = {}
    fixed_changed: list[str] = []
    long_cells: list[str] = []
    for row_spec in wk.ROWS:
        r = grid["row_map"][row_spec["key"]]
        for day in wk.DAY_KEYS:
            raw = ws.cell(row=r, column=grid["day_cols"][day]).value
            text = " ".join(_cell_str(raw).split())
            if wk.is_fixed(day, row_spec["key"]):
                expected = wk.cell_text(wk.FIXED_CELLS[(day, row_spec["key"])])
                if text and _norm(text) != _norm(expected):
                    fixed_changed.append(f"{ps.DAY_KEY_TO_LABEL[day]} {row_spec['label']}")
                continue
            if not text:
                continue
            if len(text) > 40:
                long_cells.append(f"{ps.DAY_KEY_TO_LABEL[day]} {row_spec['label']}")
            parsed = wk.parse_text(text)
            if parsed:
                cells.setdefault(day, {})[row_spec["key"]] = parsed

    cells = wk.normalize_cells(cells)
    count = wk.custom_count(cells)
    result["cells"] = cells
    result["count"] = count
    result["fixed_changed"] = fixed_changed
    result["summary"] = wk.summary(cells)
    result["sample_left"] = _custom_only(cells) == _custom_only(sample_cells(False))

    if fixed_changed:
        shown = ", ".join(fixed_changed[:6])
        more = "" if len(fixed_changed) <= 6 else f" 외 {len(fixed_changed) - 6}칸"
        result["notices"].append(
            f"고정 칸(VOCA·점심·저녁·인재관)에 다른 글자가 있어 원래대로 두었습니다: {shown}{more}.")
    if long_cells:
        result["notices"].append("40자보다 긴 칸은 잘라서 저장합니다: " + ", ".join(long_cells[:6]))
    if not count:
        result["notices"].append(
            "채운 학습 칸이 없습니다. 이대로 적용하면 이번 주 학습 칸이 모두 비워집니다(고정 칸은 그대로).")
    if result["sample_left"]:
        result["notices"].append(
            "내려받은 양식의 샘플이 그대로입니다. 내 계획으로 고쳐 올렸는지 한 번 더 확인하세요.")
    result["ok"] = not result["errors"]
    return result


# ── 여러 학생 일괄 업로드 — 시트 하나 = 학생 한 명 ───────────────────────
BULK_APPLY = "apply"
BULK_SKIP = "skip"
BULK_CHECK = "check"
BULK_LABELS = {BULK_APPLY: "적용 예정", BULK_SKIP: "건너뜀", BULK_CHECK: "확인 필요"}

_SHEET_NOISE = re.compile(r"[\s_\-–—()\[\]{}·.]+")
_TEMPLATE_KEYS = {_SHEET_NOISE.sub("", str(n)).lower()
                  for n in (*SHEET_NAMES, *INPUT_SHEET_ALIASES)}
_TEMPLATE_PREFIXES = ("학습플랜입력", "안내문", "참고교재", "샘플시간표")


def sheet_key(text: Any) -> str:
    """시트 이름·학생 이름을 견줄 열쇠 — 공백·밑줄·괄호·가운뎃점을 지우고 소문자로."""
    return _SHEET_NOISE.sub("", str(text or "")).lower()


def is_template_sheet(name: Any) -> bool:
    """양식 기본 시트(학습플랜_입력·안내문_주의사항·참고_교재목록·샘플시간표)인가."""
    key = sheet_key(name)
    if not key:
        return False
    return (key in _TEMPLATE_KEYS
            or key.startswith(tuple(sheet_key(p) for p in _TEMPLATE_PREFIXES)))


def _sheet_is_empty(ws) -> bool:
    for row in ws.iter_rows(values_only=True):
        for value in row:
            if value is not None and str(value).strip():
                return False
    return True


def _school_forms(school: Any) -> set[str]:
    """학교 이름의 견줄 열쇠들 — '횡성고'와 '횡성고등학교'를 같은 학교로 본다."""
    base = sheet_key(school)
    if not base:
        return set()
    forms = {base}
    if base.endswith("등학교") and len(base) > 3:
        forms.add(base[:-3])
    elif base.endswith("학교") and len(base) > 2:
        forms.add(base[:-2])
    for short in list(forms):
        if not short.endswith("학교"):
            forms.add(short + "등학교")
            forms.add(short + "학교")
    return forms


def _student_name_key(student: Mapping) -> str:
    return sheet_key(student.get("name"))


def _student_full_keys(student: Mapping) -> set[str]:
    name = _student_name_key(student)
    if not name:
        return set()
    return {name + form for form in _school_forms(student.get("school"))}


_PAREN = re.compile(r"[\(\[]\s*(.*?)\s*[\)\]]")


def split_sheet_name(name: Any) -> tuple[str, str]:
    """'이름_학교' · '이름(학교)' · '이름 학교' → (이름, 학교 힌트). 없으면 (시트명, '')."""
    text = str(name or "").strip()
    match = _PAREN.search(text)
    if match:
        hint = match.group(1).strip()
        base = (text[: match.start()] + " " + text[match.end():]).strip().strip(" _-")
        if base:
            inner_name, inner_hint = split_sheet_name(base)
            return inner_name, (inner_hint or hint)
    if "_" in text:
        parts = [part.strip() for part in text.split("_") if part.strip()]
        if len(parts) >= 2:
            return parts[0], " ".join(parts[1:])
    tokens = text.split()
    if len(tokens) >= 2:
        return tokens[0], " ".join(tokens[1:])
    return text, ""


def match_sheet_student(sheet_name: str, students: list[Mapping]) -> dict:
    """시트 이름으로 명부 학생을 찾는다 — 임의로 고르지 않는다.

    돌려주는 값: {"status": "matched"|"check"|"unknown", "student": dict|None, "reason": str}
    - 이름만, 또는 이름+학교(이름_학교 · 이름(학교) · 이름 학교) 완전 일치를 먼저 본다.
    - 이름이 여러 명과 맞거나, 학교가 명부와 다르면 'check'(확인 필요).
    - 숨김(active=False) 학생에게만 맞아도 'check'.
    """
    key = sheet_key(sheet_name)
    active = [s for s in students or [] if s.get("active", True)]
    hidden = [s for s in students or [] if not s.get("active", True)]
    if not key:
        return {"status": "unknown", "student": None, "reason": "시트 이름이 비어 있습니다."}

    hits: list[Mapping] = []
    for student in active:
        if key == _student_name_key(student) or key in _student_full_keys(student):
            if student not in hits:
                hits.append(student)
    if len(hits) == 1:
        return {"status": "matched", "student": dict(hits[0]), "reason": ""}
    if len(hits) > 1:
        who = ", ".join(f"{s.get('name', '')}({s.get('school') or '학교 미기재'})" for s in hits)
        return {"status": "check", "student": None,
                "reason": f"명부에 같은 이름이 {len(hits)}명입니다({who}) — 시트 이름을 '이름_학교'로 적어 주세요."}

    cand_name, hint = split_sheet_name(sheet_name)
    name_key = sheet_key(cand_name)
    named = [s for s in active if name_key and name_key == _student_name_key(s)]
    if named:
        if hint:
            hint_key = sheet_key(hint)
            narrowed = [s for s in named if hint_key in _school_forms(s.get("school"))]
            if len(narrowed) == 1:
                return {"status": "matched", "student": dict(narrowed[0]), "reason": ""}
            if not narrowed:
                schools = ", ".join(sorted({(s.get("school") or "학교 미기재") for s in named}))
                return {"status": "check", "student": None,
                        "reason": f"'{cand_name}' 이름은 명부에 있지만 시트의 '{hint}'이(가) "
                                  f"명부 학교({schools})와 다릅니다."}
            who = ", ".join(f"{s.get('name', '')}({s.get('school') or '학교 미기재'})" for s in narrowed)
            return {"status": "check", "student": None,
                    "reason": f"'{cand_name}' 이름·'{hint}' 학교에 맞는 학생이 {len(narrowed)}명입니다({who})."}
        if len(named) == 1:
            return {"status": "matched", "student": dict(named[0]), "reason": ""}
        who = ", ".join(f"{s.get('name', '')}({s.get('school') or '학교 미기재'})" for s in named)
        return {"status": "check", "student": None,
                "reason": f"명부에 같은 이름이 {len(named)}명입니다({who}) — 시트 이름을 '이름_학교'로 적어 주세요."}

    hidden_hit = next((s for s in hidden
                       if key == _student_name_key(s) or key in _student_full_keys(s)), None)
    if hidden_hit is None and name_key:
        hidden_hit = next((s for s in hidden if name_key == _student_name_key(s)), None)
    if hidden_hit is not None:
        return {"status": "check", "student": None,
                "reason": f"명부에서 숨김 처리된 학생입니다({hidden_hit.get('name', '')}) — "
                          "'명부 관리'에서 사용 중으로 바꾸거나 시트를 빼 주세요."}
    return {"status": "unknown", "student": None, "reason": "명부에 없는 이름입니다."}


def _student_label(student: Mapping) -> str:
    where = " · ".join(x for x in (str(student.get("school") or "").strip(),
                                   str(student.get("grade") or "").strip()) if x)
    name = str(student.get("name") or "").strip()
    return f"{name} · {where}" if where else name


def parse_bulk_workbook(data: bytes, students: list[Mapping], default_week: Any = None) -> dict:
    """여러 학생 학습플랜 한 파일을 읽는다 — 시트 하나가 학생 한 명.

    시트 이름으로 명부 학생을 찾아(match_sheet_student) 각 시트를 `_parse_plan_sheet`(단일 업로드와
    같은 코드)로 읽는다. 양식 기본 시트와 빈 시트는 학생 시트로 보지 않는다.

    돌려주는 값
      ok          파일을 열었는가 (시트별 판정은 sheets[].status)
      error       파일을 열지 못한 이유
      sheets      시트별 결과 목록(시트 순서 그대로)
      skipped_templates  양식 기본 시트라 건너뛴 시트 이름들
      counts      {"apply": n, "skip": n, "check": n, "total": n}
      default_week  시트에 적용 주가 없을 때 쓴 주
    """
    default = ps.week_start(default_week) if default_week else None
    result = {"ok": False, "error": "", "sheets": [], "skipped_templates": [],
              "counts": {"apply": 0, "skip": 0, "check": 0, "total": 0},
              "default_week": default}
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    except Exception as exc:  # noqa: BLE001 - 깨진 파일·다른 형식
        result["error"] = f"엑셀 파일을 열 수 없습니다(.xlsx인지 확인해 주세요): {exc}"
        return result
    result["ok"] = True

    rows: list[dict] = []
    for ws in wb.worksheets:
        title = ws.title
        if is_template_sheet(title):
            result["skipped_templates"].append(title)
            continue
        row = {"sheet": title, "status": BULK_SKIP, "reason": "", "student": None,
               "student_id": "", "student_label": "—", "count": 0, "minutes": 0,
               "week_start": None, "week_label": "—", "week_from_sheet": False,
               "cells": None, "notices": [], "errors": [], "sample_left": False,
               "fixed_changed": [], "ok": False}
        if _sheet_is_empty(ws):
            row["reason"] = "빈 시트"
            rows.append(row)
            continue

        parsed = _parse_plan_sheet(ws)
        match = match_sheet_student(title, students)
        week = parsed.get("week_start") or default
        week = ps.week_start(week) if week else None
        row.update({
            "count": parsed.get("count", 0),
            "minutes": (parsed.get("summary") or {}).get("minutes", 0),
            "week_start": week,
            "week_label": ps.week_label(week) if week else "—",
            "week_from_sheet": bool(parsed.get("week_start")),
            "cells": parsed.get("cells"),
            "notices": list(parsed.get("notices") or []),
            "errors": list(parsed.get("errors") or []),
            "sample_left": bool(parsed.get("sample_left")),
            "fixed_changed": list(parsed.get("fixed_changed") or []),
        })

        student = match.get("student")
        if match["status"] == "matched" and student:
            row.update({"student": student, "student_id": str(student.get("id") or ""),
                        "student_label": _student_label(student)})
            if row["errors"]:
                row["status"] = BULK_CHECK
                row["reason"] = "양식 오류: " + " / ".join(row["errors"])
            elif not week:
                row["status"] = BULK_CHECK
                row["reason"] = ("적용 주를 알 수 없습니다 — 시트 3행의 '적용 주 (월요일)'을 적거나 "
                                 "화면에서 주를 골라 주세요.")
            elif row["sample_left"]:
                row["status"] = BULK_CHECK
                row["reason"] = "양식의 샘플 계획이 그대로입니다 — 학생이 고친 계획인지 확인해 주세요."
            elif not row["count"]:
                row["status"] = BULK_CHECK
                row["reason"] = "채운 학습 칸이 없습니다 — 이대로 적용하면 그 주 학습 칸이 모두 비워집니다."
            else:
                row["status"] = BULK_APPLY
                row["ok"] = True
        elif match["status"] == "check":
            row["status"] = BULK_CHECK
            row["reason"] = match.get("reason") or "확인이 필요합니다."
        else:
            row["status"] = BULK_SKIP
            row["reason"] = match.get("reason") or "명부에 없는 이름입니다."
        rows.append(row)

    # 같은 학생에게 두 장 이상 걸리면 어느 쪽이 맞는지 모르므로 모두 적용하지 않는다.
    groups: dict[str, list[dict]] = {}
    for row in rows:
        if row.get("student_id"):
            groups.setdefault(row["student_id"], []).append(row)
    for group in groups.values():
        if len(group) < 2:
            continue
        titles = ", ".join(r["sheet"] for r in group)
        message = (f"같은 학생에게 시트가 {len(group)}장 걸립니다({titles}) — "
                   "한 장만 남기고 다시 올려 주세요.")
        for row in group:
            if row["status"] == BULK_APPLY:
                row["status"] = BULK_CHECK
                row["ok"] = False
                row["reason"] = message
            elif row.get("reason"):
                row["reason"] = row["reason"] + " " + message

    counts = {"apply": 0, "skip": 0, "check": 0, "total": len(rows)}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    result["sheets"] = rows
    result["counts"] = counts
    return result


def bulk_preview(rows: list[Mapping], existing: Mapping | None = None) -> list[dict]:
    """미리보기 표에 쓸 변경점·확정 해제 여부를 채운다.

    existing: {(학생 id, 주 시작 iso): plan} — 없으면 '지금 계획 없음'으로 견준다.
    """
    plans = existing or {}
    out: list[dict] = []
    for row in rows or []:
        item = dict(row)
        item["diff"] = None
        item["diff_text"] = ""
        item["was_confirmed"] = False
        if item.get("status") == BULK_APPLY and item.get("student_id") and item.get("week_start"):
            key = (str(item["student_id"]), ps.week_start_key(item["week_start"]))
            plan = plans.get(key)
            current_cells = ((plan or {}).get("weekly") or {}).get("cells") if plan else None
            current_cells = current_cells if isinstance(current_cells, Mapping) else wk.default_cells()
            diff = diff_cells(current_cells, item.get("cells"))
            item["diff"] = diff
            item["diff_text"] = diff_text(diff)
            item["was_confirmed"] = bool(plan and plan["weekly"].get("status") == wk.STATUS_CONFIRMED)
        out.append(item)
    return out


def apply_bulk_plan(store, rows: list[Mapping], existing: Mapping | None = None) -> dict:
    """'적용 예정' 시트만 학생 계획에 넣는다 — 기존 '대신 올리기'와 같은 규칙.

    - 원장이 올린 계획은 **작성 중(draft)** 으로만 저장하고, 확정은 학생 화면에서 한다.
    - 그 주 plan의 다른 부분(정규 시간표·📌 고정·30분 플랜·교재 연결)은 그대로 둔다.
    - 미리보기에서 읽은 existing({(학생 id, 주): plan})을 그대로 넘기면 다시 읽지 않는다.
    """
    apply_rows = [r for r in (rows or []) if r.get("status") == BULK_APPLY
                  and r.get("student_id") and r.get("week_start")]
    if not apply_rows:
        return {"applied": 0, "failed": []}

    if existing is None:
        ids = list({str(r["student_id"]) for r in apply_rows})
        existing = store.plans_bulk(ids, [r["week_start"] for r in apply_rows])

    entries = []
    for row in apply_rows:
        sid = str(row["student_id"])
        week = ps.week_start(row["week_start"])
        key = (sid, ps.week_start_key(week))
        base = (existing or {}).get(key)
        if base is None:
            base = store.get_plan_full(sid, week)
        plan = dict(base)
        weekly_plan = dict(plan.get("weekly") or {})
        weekly_plan["cells"] = row.get("cells") or wk.default_cells()
        weekly_plan["status"] = wk.STATUS_DRAFT
        weekly_plan["confirmed_at"] = ""
        plan["weekly"] = weekly_plan
        entries.append((sid, week, plan))

    try:
        store.save_plans(entries)
    except Exception as exc:  # noqa: BLE001 - 저장 실패는 화면에 돌려준다
        return {"applied": 0, "failed": [f"저장하지 못했습니다: {exc}"]}
    return {"applied": len(entries), "failed": []}
