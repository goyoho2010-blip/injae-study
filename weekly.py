"""자기주도 학습 플랜(엑셀형 주간표) — 모델·계산·참고 자료.

첨부한 엑셀 '자기주도 학습 플랜' 표를 그대로 앱으로 옮긴다.

  시간(1시간) × 월~일 7열, AM 8 부터 PM 12(밤 12시~01:00) 까지 17줄.
  시간 표기는 12시간제 — `AM 8` … `AM 12(낮)` · `PM 1` … `PM 12(밤)`.
  기본 고정 칸: 월·화·금 AM 8(08:00) VOCA · 평일 12:00 점심 · 평일 17:00 저녁 ·
                월·화·목 18:00~22:00 인재관(노란 강조).

plan(JSON) 안에는 `weekly` 키로 저장한다(테이블·칸을 새로 만들지 않는다 → 수파베이스
SQL을 다시 실행하지 않아도 된다).

  "weekly": {
      "status": "draft" | "confirmed",
      "confirmed_at": "2026-12-12T13:00:00",
      "cells": {"mon": {"08:00": {"kind": "voca", "subject": "english",
                                  "textbook": "VOCA", "goal": "", "qty": 0,
                                  "unit": "단어", "memo": ""}, ...}, ...},
      "links": {"math|마플 수능기출": "<교재 병 id>", ...}   # 확정 때 만든 병 연결
  }

- `kind`: voca · meal · injae(고정 칸) / custom(학생이 채운 칸)
- 확정하면 custom 칸의 (과목·교재)마다 **주간 목표량 합계**로 교재 병을 만들거나
  이미 있는 병에 연결한다(`ensure_bottles`). 그래야 '오늘의 학습 교과 병'이 목표량만큼
  가득 찬 상태로 보이고, 학습 마감에서 차감 정산이 그대로 이어진다.

계산은 순수 함수(Streamlit 비의존)로 두고 화면은 student_view가 맡는다.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Mapping

import plan_service as ps

# ── 표 구조 ──────────────────────────────────────────────────────────
FIRST_HOUR = 8
LAST_HOUR = 25          # AM 8 … PM 12(밤 12시~01:00)
HOURS = tuple(range(FIRST_HOUR, LAST_HOUR))


def time_label(hour: int) -> str:
    """12시간제 시간표기 — AM 8 … AM 11 · AM 12(낮) · PM 1 … PM 11 · PM 12(밤).

    낮 12시와 밤 12시가 헷갈리지 않게 AM 12(낮) / PM 12(밤)으로 적는다.
    """
    if hour == 12:
        return "AM 12(낮)"
    if hour >= 24:
        return "PM 12(밤)"
    if hour < 12:
        return f"AM {hour}"
    return f"PM {hour - 12}"


def _row(hour: int) -> dict:
    return {"key": f"{hour:02d}:00", "label": time_label(hour), "start": hour * 60,
            "end": (hour + 1) * 60, "hour": hour}


ROWS: tuple[dict, ...] = tuple(_row(h) for h in HOURS)
ROW_KEYS = tuple(r["key"] for r in ROWS)
ROW_BY_KEY = {r["key"]: r for r in ROWS}
ROW_BY_LABEL = {r["label"]: r["key"] for r in ROWS}
SLOT_MINUTES = 60

# v3.1까지 있던 07:00~08:00 줄 — 표에서 뺐지만 예전에 저장된 칸은 잃지 않게 AM 8로 옮겨 읽는다.
LEGACY_ROW_MAP = {"07:00": "08:00", "07:00~08:00": "08:00"}

DAY_KEYS = ps.DAY_KEYS
DAY_LABELS = ps.DAY_LABELS

KIND_VOCA = "voca"
KIND_MEAL = "meal"
KIND_INJAE = "injae"
KIND_CUSTOM = "custom"
FIXED_KINDS = (KIND_VOCA, KIND_MEAL, KIND_INJAE)

VOCA_TEXT = "VOCA"
INJAE_TEXT = "인재관"
MEAL_LUNCH = "점심"
MEAL_DINNER = "저녁"

# 과목 이름의 다른 부름 — 학생이 학교 과목명 그대로 적어도 알아본다(토큰 하나가 통째로 같을 때만).
SUBJECT_ALIASES: dict[str, str] = {
    "통합사회": "inquiry1", "통사": "inquiry1", "탐구1": "inquiry1", "사회탐구": "inquiry1",
    "통합과학": "inquiry2", "통과": "inquiry2", "탐구2": "inquiry2", "과학탐구": "inquiry2",
    "한국사": "history", "국사": "history",
    "영어": "english", "수학": "math", "국어": "korean",
}

STATUS_DRAFT = "draft"
STATUS_CONFIRMED = "confirmed"


def _cell(kind: str, subject: str = "", textbook: str = "", goal: str = "",
          qty: int = 0, unit: str = "") -> dict:
    return {"kind": kind, "subject": subject, "textbook": textbook, "goal": goal,
            "qty": qty, "unit": unit, "memo": ""}


def _build_fixed() -> dict[tuple[str, str], dict]:
    """엑셀 표의 노란/고정 칸 — 학생이 지우거나 바꿀 수 없다."""
    out: dict[tuple[str, str], dict] = {}
    for day in ("mon", "tue", "fri"):
        out[(day, "08:00")] = _cell(KIND_VOCA, "english", VOCA_TEXT)
    for day in ("mon", "tue", "wed", "thu", "fri"):
        out[(day, "12:00")] = _cell(KIND_MEAL, "", MEAL_LUNCH)
        out[(day, "17:00")] = _cell(KIND_MEAL, "", MEAL_DINNER)
    for day in ("mon", "tue", "thu"):
        for row in ("18:00", "19:00", "20:00", "21:00"):
            out[(day, row)] = _cell(KIND_INJAE, "", INJAE_TEXT)
    return out


FIXED_CELLS: dict[tuple[str, str], dict] = _build_fixed()


def is_fixed(day: str, row: str) -> bool:
    return (str(day), str(row)) in FIXED_CELLS


def fixed_note(day: str, row: str) -> str:
    """고정 칸의 뜻 — 화면 안내용."""
    cell = FIXED_CELLS.get((str(day), str(row))) or {}
    kind = cell.get("kind")
    if kind == KIND_VOCA:
        return "VOCA(고정 · 월·화·금 AM 8)"
    if kind == KIND_MEAL:
        return f"{cell.get('textbook') or '식사'}(고정 · 평일)"
    if kind == KIND_INJAE:
        return "인재관(고정 · 월·화·목 18:00~22:00)"
    return ""


# ── 정규화 ───────────────────────────────────────────────────────────
def _text(value: Any, limit: int = 40) -> str:
    return str(value or "").strip()[:limit]


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def clean_cell(raw: Any) -> dict | None:
    """학생이 채운 칸 하나 — 비었으면 None. 고정 칸은 여기서 만들지 않는다."""
    if not isinstance(raw, Mapping):
        return None
    subject = str(raw.get("subject") or "").strip()
    if subject not in ps.SUBJECT_IDS:
        subject = ""
    textbook = _text(raw.get("textbook"))
    goal = _text(raw.get("goal"))
    qty = max(0, min(20000, _int(raw.get("qty"))))
    unit = str(raw.get("unit") or "").strip()
    if unit not in ps.UNITS:
        unit = ps.DEFAULT_UNIT
    memo = _text(raw.get("memo"), 60)
    if not (subject or textbook or goal or qty):
        return None
    return {"kind": KIND_CUSTOM, "subject": subject, "textbook": textbook,
            "goal": goal or (f"{qty}{unit}" if qty else ""), "qty": qty, "unit": unit,
            "memo": memo}


def default_cells() -> dict[str, dict[str, dict]]:
    """고정 칸만 있는 빈 표."""
    return normalize_cells({})


def normalize_cells(raw: Any) -> dict[str, dict[str, dict]]:
    """저장된 칸을 안전하게 읽는다(고정 칸은 언제나 되살린다).

    v3.1까지 저장된 `07:00` 칸은 AM 8(`08:00`) 칸으로 옮겨 읽는다 — 표에서 줄을 뺐어도
    학생이 적어 둔 칸을 잃지 않게. 같은 날 `08:00` 칸이 이미 있으면 그 칸을 그대로 둔다.
    """
    out: dict[str, dict[str, dict]] = {}
    if isinstance(raw, Mapping):
        for day, rows in raw.items():
            key = str(day)
            if key not in DAY_KEYS or not isinstance(rows, Mapping):
                continue
            here: dict[str, dict] = {}
            legacy: dict[str, dict] = {}
            for row_key, value in rows.items():
                row = str(row_key)
                if row in ROW_BY_KEY:
                    if is_fixed(key, row):
                        continue
                    cell = clean_cell(value)
                    if cell:
                        here[row] = cell
                elif row in LEGACY_ROW_MAP:
                    cell = clean_cell(value)
                    if cell:
                        legacy[LEGACY_ROW_MAP[row]] = cell
            for row, cell in legacy.items():
                if row not in here and not is_fixed(key, row):
                    here[row] = cell
            if here:
                out[key] = here
    for (day, row), cell in FIXED_CELLS.items():
        out.setdefault(day, {})[row] = dict(cell)
    return {day: rows for day, rows in out.items() if rows}


def default_weekly() -> dict:
    return {"status": STATUS_DRAFT, "confirmed_at": "", "cells": default_cells(), "links": {}}


def normalize_weekly(raw: Any) -> dict:
    """plan["weekly"] 정규화 — 예전 plan(weekly 없음)도 빈 표로 안전하게 연다."""
    if not isinstance(raw, Mapping):
        return default_weekly()
    status = STATUS_CONFIRMED if str(raw.get("status") or "") == STATUS_CONFIRMED else STATUS_DRAFT
    links: dict[str, str] = {}
    raw_links = raw.get("links")
    if isinstance(raw_links, Mapping):
        for key, value in raw_links.items():
            text = str(value or "").strip()
            if text:
                links[str(key)] = text
    return {
        "status": status,
        "confirmed_at": _text(raw.get("confirmed_at"), 40) if status == STATUS_CONFIRMED else "",
        "cells": normalize_cells(raw.get("cells")),
        "links": links,
    }


def is_confirmed(weekly: Any) -> bool:
    return normalize_weekly(weekly)["status"] == STATUS_CONFIRMED


def has_custom(cells: Any) -> bool:
    """학생이 직접 채운 칸이 하나라도 있는가(고정 칸 제외)."""
    for rows in (cells or {}).values():
        for cell in (rows or {}).values():
            if (cell or {}).get("kind") == KIND_CUSTOM:
                return True
    return False


def custom_count(cells: Any) -> int:
    return sum(1 for rows in (cells or {}).values() for cell in (rows or {}).values()
               if (cell or {}).get("kind") == KIND_CUSTOM)


# ── 칸 글자 ↔ 칸 ─────────────────────────────────────────────────────
_NUM_UNIT = re.compile(r"(\d[\d,]{0,5})\s*(문항|페이지|쪽|단어|강|분|회|지문|세트|개)?")
_SPLIT = re.compile(r"[·/|,>]+")


def cell_text(cell: Any) -> str:
    """칸 하나를 엑셀처럼 한 줄 글자로 — '수학 · 마플 수능기출 · 30문항'."""
    if not isinstance(cell, Mapping) or not cell:
        return ""
    kind = cell.get("kind")
    if kind == KIND_MEAL:
        return str(cell.get("textbook") or "식사")
    if kind in (KIND_VOCA, KIND_INJAE):
        return str(cell.get("textbook") or (VOCA_TEXT if kind == KIND_VOCA else INJAE_TEXT))
    parts = []
    subject = cell.get("subject")
    if subject:
        parts.append(ps.SUBJECT_LABELS.get(subject, subject))
    if cell.get("textbook"):
        parts.append(str(cell["textbook"]))
    if cell.get("goal"):
        parts.append(str(cell["goal"]))
    return " · ".join(parts)


def parse_text(value: Any) -> dict | None:
    """'국어 · 마더텅 수능기출 · 30문항' → {subject, textbook, goal, qty, unit}."""
    raw = str(value or "").strip()
    if not raw:
        return None
    tokens = [t.strip() for t in _SPLIT.split(raw) if t.strip()]
    subject = ""
    rest: list[str] = []
    for token in tokens:
        sid = ps.SUBJECT_NAMES.get(token) or SUBJECT_ALIASES.get(token)
        if sid and not subject:
            subject = sid
            continue
        rest.append(token)
    qty, unit = 0, ps.DEFAULT_UNIT
    goal = ""
    book_parts: list[str] = []
    # 1) 단위가 붙은 숫자(30문항·40단어)를 먼저 찾는다 — 책 이름 속 숫자(수능2000)와 구분한다.
    for token in list(rest):
        matches = [m for m in _NUM_UNIT.finditer(token) if m.group(2) in ps.UNITS]
        if not matches:
            continue
        best = matches[-1]
        qty = _int(best.group(1).replace(",", ""))
        unit = best.group(2)
        goal = token[best.start():].strip()
        head = token[:best.start()].strip(" ·-/")
        if head:
            book_parts.append(head)
        rest.remove(token)
        break
    # 2) 단위가 없으면 숫자만 있는 토큰("30")만 목표량으로 본다.
    if not qty:
        for token in list(rest):
            match = re.fullmatch(r"(\d[\d,]{0,4})\s*(개)?", token)
            if match:
                qty = _int(match.group(1).replace(",", ""))
                goal = f"{qty}{unit}"
                rest.remove(token)
                break
    book_parts.extend(rest)
    textbook = " ".join(book_parts).strip()
    if not textbook and not subject and not qty:
        # 과목도 숫자도 없는 한 덩어리 — 교재 이름으로만 둔다.
        textbook = raw
    if not goal and qty:
        goal = f"{qty}{unit}"
    if not (subject or textbook or qty):
        return None
    return {"kind": KIND_CUSTOM, "subject": subject, "textbook": textbook[:40],
            "goal": goal[:40], "qty": qty, "unit": unit, "memo": ""}


def set_cell(cells: Any, day: str, row: str, subject: str = "", textbook: str = "",
             goal: str = "", qty: Any = 0, unit: str = "", memo: str = "") -> dict:
    """칸 하나 채우기. 고정 칸이면 ValueError."""
    day, row = str(day), str(row)
    if day not in DAY_KEYS:
        raise ValueError("요일을 골라 주세요.")
    if row not in ROW_BY_KEY:
        raise ValueError("시간을 골라 주세요.")
    if is_fixed(day, row):
        raise ValueError(f"{ps.DAY_KEY_TO_LABEL[day]}요일 {ROW_BY_KEY[row]['label']} 칸은 "
                         f"고정 칸({fixed_note(day, row)})이라 바꿀 수 없습니다.")
    out = normalize_cells(cells)
    cell = clean_cell({"subject": subject, "textbook": textbook, "goal": goal,
                       "qty": qty, "unit": unit, "memo": memo})
    if not cell:
        out.get(day, {}).pop(row, None)
        if not out.get(day):
            out.pop(day, None)
        return normalize_cells(out)
    out.setdefault(day, {})[row] = cell
    return normalize_cells(out)


def clear_cell(cells: Any, day: str, row: str) -> dict:
    return set_cell(cells, day, row)


# ── 표(엑셀) 읽기/쓰기 ───────────────────────────────────────────────
def matrix(cells: Any) -> dict:
    """엑셀형 2차원 — {header: [월..일], rows: [{key,label,texts,cells}]}."""
    clean = normalize_cells(cells)
    rows = []
    for row in ROWS:
        row_cells = [clean.get(day, {}).get(row["key"]) for day in DAY_KEYS]
        rows.append({"key": row["key"], "label": row["label"], "cells": row_cells,
                     "texts": [cell_text(c) for c in row_cells]})
    return {"header": list(DAY_LABELS), "rows": rows, "days": list(DAY_KEYS)}


def apply_matrix(cells: Any, texts: Iterable[Iterable[Any]]) -> tuple[dict, list[str]]:
    """엑셀 편집 결과(행=시간, 열=요일 글자)를 칸으로. (칸, 고정 칸에 쓴 값 안내)"""
    base = normalize_cells(cells)
    grid = [list(row) for row in (texts or [])]
    out: dict[str, dict[str, dict]] = {day: dict(rows) for day, rows in base.items()}
    fixed_changed: list[str] = []
    for i, row_spec in enumerate(ROWS):
        if i >= len(grid):
            break
        for j, day in enumerate(DAY_KEYS):
            values = grid[i]
            raw_cell = values[j] if j < len(values) else ""
            text = "" if raw_cell is None else str(raw_cell).strip()
            row_key = row_spec["key"]
            if is_fixed(day, row_key):
                if text and text != cell_text(FIXED_CELLS[(day, row_key)]):
                    fixed_changed.append(f"{ps.DAY_KEY_TO_LABEL[day]} {row_spec['label']}")
                continue
            current = out.get(day, {}).get(row_key)
            if cell_text(current) == text:
                continue
            if not text:
                out.get(day, {}).pop(row_key, None)
            else:
                parsed = parse_text(text)
                if parsed:
                    out.setdefault(day, {})[row_key] = parsed
    return normalize_cells(out), fixed_changed


def editor_frame(cells: Any):
    """엑셀 편집기(st.data_editor)에 넣는 표 — 행=시간, 열=월~일, 칸은 글자 그대로.

    고정 칸(VOCA·점심·저녁·인재관)도 글자로 넣는다. 학생이 고쳐도 apply_frame이
    원래대로 되돌린다(고정 칸은 학생이 바꿀 수 없다).
    """
    import pandas as pd

    grid = matrix(cells)
    return pd.DataFrame(
        {label: [row["texts"][i] for row in grid["rows"]]
         for i, label in enumerate(grid["header"])},
        index=[row["label"] for row in grid["rows"]])


def editor_column_config():
    """`st.data_editor` 열 설정 — 시간(표 머리) 열을 폰에서도 왼쪽에 고정한다.

    표를 옆으로 밀어도 '시간'이 맨 왼쪽에 남아 어느 줄이 몇 시인지 잃지 않는다.
    Streamlit 1.43처럼 `pinned`가 없는 판에서는 글자 열로만 둔다.
    """
    import streamlit as st

    config = {label: st.column_config.TextColumn(label, width="small") for label in DAY_LABELS}
    try:
        pinned = st.column_config.TextColumn("시간", width="small", pinned=True)
    except TypeError:      # pinned를 모르는 예전 판(1.43 등) — 예전처럼 글자 열만 둔다
        return config
    config["_index"] = pinned
    return config


def is_time_order(frame: Any) -> bool:
    """편집기 행이 시간 순서 그대로인가 — 머리글 정렬로 순서가 섞였는지 본다."""
    if frame is None:
        return True
    try:
        labels = [str(value) for value in list(frame.index)]
    except Exception:      # noqa: BLE001 - DataFrame이 아니면 순서를 따지지 않는다
        return True
    expected = [row["label"] for row in ROWS]
    return labels == expected[:len(labels)]


def apply_frame(cells: Any, frame: Any) -> tuple[dict, list[str]]:
    """편집 결과(DataFrame)를 칸으로 — 행은 '시간' 글자, 열은 '월~일' 글자로 찾는다.

    위치가 아닌 이름으로 찾으므로, 엑셀처럼 열을 정렬해도 칸이 엇갈리지 않는다.
    고정 칸을 고쳤으면 원래 글자로 두고 그 목록을 돌려준다.
    """
    base = normalize_cells(cells)
    if frame is None:
        return base, []
    texts: dict[tuple[str, str], str] = {}
    try:
        rows = frame.reset_index().values.tolist()
        columns = [str(column) for column in frame.columns]
    except Exception:  # noqa: BLE001 - DataFrame이 아니면 조용히 넘긴다
        return base, []
    days = [ps.LABEL_TO_DAY_KEY.get(column, "") for column in columns]
    for values in rows:
        if not values:
            continue
        row_key = ROW_BY_LABEL.get(str(values[0]), "")
        if not row_key:
            continue
        for i, day in enumerate(days):
            if not day:
                continue
            raw = values[i + 1] if i + 1 < len(values) else ""
            texts[(day, row_key)] = "" if raw is None else str(raw).strip()
    if not texts:
        return base, []
    out: dict[str, dict[str, dict]] = {day: dict(rows) for day, rows in base.items()}
    fixed_changed: list[str] = []
    for (day, row_key), text in texts.items():
        if is_fixed(day, row_key):
            if text != cell_text(FIXED_CELLS[(day, row_key)]):
                fixed_changed.append(f"{ps.DAY_KEY_TO_LABEL[day]} {ROW_BY_KEY[row_key]['label']}")
            continue
        current = out.get(day, {}).get(row_key)
        if cell_text(current) == text:
            continue
        if not text:
            out.get(day, {}).pop(row_key, None)
        else:
            parsed = parse_text(text)
            if parsed:
                out.setdefault(day, {})[row_key] = parsed
    return normalize_cells(out), fixed_changed


# ── 합계·목표 ────────────────────────────────────────────────────────
def iter_cells(cells: Any) -> Iterable[tuple[str, str, dict]]:
    clean = normalize_cells(cells)
    for day in DAY_KEYS:
        for row in ROW_KEYS:
            cell = clean.get(day, {}).get(row)
            if cell:
                yield day, row, cell


def day_cells(cells: Any, day: str) -> list[dict]:
    """그 요일의 칸 목록(시간순) — 오늘 화면용."""
    clean = normalize_cells(cells)
    rows = clean.get(str(day)) or {}
    return [{"row": row, "label": ROW_BY_KEY[row]["label"], "cell": rows[row]}
            for row in ROW_KEYS if row in rows]


def study_cells(cells: Any) -> list[dict]:
    """학습 칸(식사 제외) — 시간 합계·과목 합계의 바탕."""
    out = []
    for day, row, cell in iter_cells(cells):
        if cell.get("kind") == KIND_MEAL:
            continue
        out.append({"day": day, "row": row, "cell": cell})
    return out


def summary(cells: Any) -> dict:
    """주간 합계 — 학습 시간(칸 수 = 시간)·요일별·과목별·목표 병."""
    rows = study_cells(cells)
    per_day = {day: 0 for day in DAY_KEYS}
    per_subject = {sid: 0 for sid in ps.SUBJECT_IDS}
    for item in rows:
        per_day[item["day"]] += SLOT_MINUTES
        subject = (item["cell"] or {}).get("subject")
        if subject in per_subject:
            per_subject[subject] += SLOT_MINUTES
    return {
        "minutes": sum(per_day.values()),
        "per_day": per_day,
        "per_subject": per_subject,
        "planned_days": sum(1 for value in per_day.values() if value),
        "goal_bottles": goal_bottles(cells),
        "custom_count": custom_count(cells),
    }


def link_key(subject: str, textbook: str) -> str:
    return f"{subject}|{' '.join(str(textbook or '').split())}"


def _aggregate(items: Iterable[dict]) -> list[dict]:
    """(과목·교재·단위)별 목표량 합계 — 교재 병 하나로 묶는다."""
    buckets: dict[tuple[str, str, str], dict] = {}
    for item in items:
        cell = item.get("cell") or {}
        if cell.get("kind") != KIND_CUSTOM:
            continue
        subject = str(cell.get("subject") or "")
        qty = _int(cell.get("qty"))
        if subject not in ps.SUBJECT_IDS or qty <= 0:
            continue
        textbook = str(cell.get("textbook") or "").strip() or ps.SUBJECT_LABELS[subject]
        unit = cell.get("unit") if cell.get("unit") in ps.UNITS else ps.DEFAULT_UNIT
        key = (subject, textbook, unit)
        bucket = buckets.setdefault(key, {"subject": subject, "textbook": textbook,
                                          "unit": unit, "qty": 0, "slots": 0,
                                          "days": [], "link": link_key(subject, textbook)})
        bucket["qty"] += qty
        bucket["slots"] += 1
        label = ps.DAY_KEY_TO_LABEL.get(item.get("day"), "")
        if label and label not in bucket["days"]:
            bucket["days"].append(label)
    order = {sid: i for i, sid in enumerate(ps.SUBJECT_IDS)}
    return sorted(buckets.values(), key=lambda b: (order.get(b["subject"], 99), b["textbook"]))


def goal_bottles(cells: Any) -> list[dict]:
    """주간 목표 병 — 확정할 때 만들 교재 병 목록."""
    return _aggregate(study_cells(cells))


def day_goals(cells: Any, day: str) -> list[dict]:
    """그 요일의 목표 병 — '오늘의 학습 교과 병'."""
    return _aggregate([{"day": day, "cell": item["cell"]}
                       for item in day_cells(cells, day)])


def ensure_bottles(store, student_id: str, cells: Any, links: Mapping | None = None) -> dict:
    """확정할 때 부를 것 — 목표마다 교재 병을 만들거나 이미 있는 병에 연결한다.

    같은 과목·교재 병이 이미 있으면(지난주에 만든 병) 그것을 그대로 쓴다.
    돌려주는 값: {"links": {...}, "created": [병...], "reused": [병...]}
    """
    out = dict(links or {})
    existing = {}
    for bottle in store.list_bottles(student_id) or []:   # 보관(archived)된 병은 새로 만든다
        key = (str(bottle.get("subject") or ""), " ".join(str(bottle.get("textbook") or "").split()))
        existing.setdefault(key, bottle)
    created, reused = [], []
    for goal in goal_bottles(cells):
        key = goal["link"]
        if key in out:
            continue
        name_key = (goal["subject"], " ".join(goal["textbook"].split()))
        bottle = existing.get(name_key)
        if bottle:
            out[key] = bottle["id"]
            reused.append(bottle)
            continue
        bottle = store.add_bottle(student_id, goal["subject"], goal["textbook"],
                                  goal["unit"], goal["qty"])
        out[key] = bottle["id"]
        existing[name_key] = bottle
        created.append(bottle)
    return {"links": out, "created": created, "reused": reused}


def linked_bottle(links: Mapping | None, subject: str, textbook: str) -> str:
    return str((links or {}).get(link_key(subject, textbook)) or "")


# ── 참고 자료 (첨부 사진 원문) ───────────────────────────────────────
TIPS: tuple[str, ...] = (
    "3월 모의평가는 연습이 아니다",
    "학습 비중은 내신30+수능70",
    "선택한 교재는 1회독 목표",
    "수능 최저 목표",
    "1일 자기주도학습 5시간 이상",
    "국/영/수 2시간+탐구는 1.5시간",
)

# 하루 권장 학습 시간 (사진1 오른쪽) — (제목, 설명, 색)
DAILY_GUIDE: tuple[tuple[str, str, str], ...] = (
    ("영어", "어휘, 구문, 듣기", "yellow"),
    ("수학", "취약단원 집중", "yellow"),
    ("국어", "문학, 독서", "yellow"),
    ("통과/통사", "", "yellow"),
    ("수학/국어", "취약 과목", "yellow"),
    ("오늘 학습 복습 / 오답 정리", "복습", "blue"),
    ("개인 추가 학습", "", "red"),
)

# 표 오른쪽에 붙는 위치 — (행 키, 제목, 설명, 색)
DAILY_GUIDE_ROWS: tuple[tuple[str, str, str, str], ...] = (
    ("08:00", "영어", "어휘, 구문, 듣기", "yellow"),
    ("09:00", "수학", "취약단원 집중", "yellow"),
    ("10:00", "국어", "문학, 독서", "yellow"),
    ("13:00", "통과/통사", "", "yellow"),
    ("15:00", "수학/국어", "취약 과목", "yellow"),
    ("18:00", "오늘 학습 복습 / 오답 정리", "복습", "blue"),
    ("22:00", "개인 추가 학습", "", "red"),
)

# 추천 교재 — 과목별 (교과 범위, 교재 목록)
RECOMMENDED: dict[str, dict] = {
    "korean": {
        "scope": "화법과언어 · 독서와작문 · 문학",
        "books": ("마더텅 수능기출", "EBS 나비효과 문학", "EBS 나비효과 독서",
                  "EBS 나비효과 문법", "28 수능대비 자이스토리 화법",
                  "28 수능대비 자이스토리 독서", "28 수능대비 자이스토리 문학"),
    },
    "math": {
        "scope": "대수 · 미적분1 · 확률과 통계",
        "books": ("수학의 바이블", "개념원리", "센", "마플수능기출", "자이스토리", "마더텅"),
    },
    "inquiry1": {
        "scope": "통합사회",
        "books": ("EBS 수능기출 코어 통합사회", "자이스토리 통합사회",
                  "EBSi RE:BOOT 통합사회"),
    },
    "inquiry2": {
        "scope": "통합과학",
        "books": ("EBS 수능기출 코어 통합과학", "자이스토리 통합과학",
                  "EBSi RE:BOOT 통합과학"),
    },
    "english": {
        "scope": "영어",
        "books": ("워드마스터 수능2000", "천일문", "EBS 수능 스타트 영어",
                  "자이스토리 영어 독해 기본", "자이스토리 영어 독해 완성"),
    },
    "history": {
        "scope": "한국사",
        "books": ("EBS 수능기출 코어 한국사", "자이스토리 한국사"),
    },
}


def books_for(subject: str) -> tuple[str, ...]:
    return tuple((RECOMMENDED.get(subject) or {}).get("books") or ())


def all_books() -> tuple[str, ...]:
    out: list[str] = []
    for item in RECOMMENDED.values():
        for book in item["books"]:
            if book not in out:
                out.append(book)
    return tuple(out)


OTHER_BOOK = "직접 입력"


def base_timetable_lines() -> tuple[tuple[str, str], ...]:
    """'자기주도 학습표' 기본 권장 틀 — 참고 카드에 그대로 보여 준다."""
    return (
        ("월·화·금 AM 8 (08:00~09:00)", "VOCA"),
        ("월~금 12:00~13:00 (AM 12~PM 1)", "점심"),
        ("월~금 17:00~18:00 (PM 5~6)", "저녁"),
        ("월·화·목 18:00~22:00 (PM 6~10)", "인재관 (노란 음영)"),
        ("그 밖의 시간", "본인 학습 교과·교재·목표량"),
    )
