"""9to10 v2 공통 도우미 — 날짜·시간·과목·계획(plan) 정규화.

v2의 계획(plan, JSON 저장) 구조
{
  "version": 2,
  "timetable": {
      "week":  {"mon": {"1": {"subject": "math", "textbook": "마플", "memo": ""}, ...}, ...},
      "fixed": {"from": "2026-12-14", "until": "2027-02-28",
                "weeks": {...위와 같은 모양...}, "pinned_at": "..."}   # 없으면 None
  },
  "slots": {"2026-12-14": [
      {"start": "09:00", "end": "10:30", "subject": "math",
       "textbook": "마플 수1", "goal": "1회"}, ...]}
}

- `timetable.week` = 그 주 반별·주간 교과시간, `timetable.fixed` = 📌 고정한 주간 일정
  (2027-02-28까지 매주 같은 일정, 공휴일·명절·국경일은 자동 휴관).
- `slots` = 30분 단위 학습 플랜(시작~종료를 30분 칸으로 고르고 블록으로 묶을 수 있다).

계산은 순수 함수로 두고(Streamlit 비의존) 화면은 views가 맡는다.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Mapping

import clock

# ── 과목 ─────────────────────────────────────────────────────────────
SUBJECTS: tuple[tuple[str, str, str], ...] = (
    ("korean", "국어", "#4f83ff"),
    ("math", "수학", "#f97316"),
    ("english", "영어", "#22c55e"),
    ("history", "한국사", "#a855f7"),
    ("inquiry1", "탐구1", "#06b6d4"),
    ("inquiry2", "탐구2", "#ef4444"),
)
SUBJECT_IDS = tuple(s[0] for s in SUBJECTS)
SUBJECT_LABELS = {sid: label for sid, label, _ in SUBJECTS}
SUBJECT_COLORS = {sid: color for sid, _, color in SUBJECTS}
SUBJECT_NAMES = {label: sid for sid, label, _ in SUBJECTS}

# 교재 병의 단위(교재마다 다르다). '회'는 모의고사·문제집 1회분.
UNITS = ("문항", "페이지", "단어", "강", "분", "회", "지문", "세트")
DEFAULT_UNIT = "문항"

DAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DAY_LABELS = ("월", "화", "수", "목", "금", "토", "일")
DAY_KEY_TO_LABEL = dict(zip(DAY_KEYS, DAY_LABELS))
LABEL_TO_DAY_KEY = {label: key for key, label in DAY_KEY_TO_LABEL.items()}

PLAN_VERSION = 2
SLOT_UNIT_MIN = 30
MAX_SLOT_TEXT = 40


# ── 날짜·시간 도우미 ─────────────────────────────────────────────────
def parse_date(value: Any, default: date | None = None) -> date | None:
    """date·datetime·'YYYY-MM-DD'·'YYYY/MM/DD'를 date로. 실패하면 default."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip().replace("/", "-").replace(".", "-")
    if not text:
        return default
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return default


def date_key(value: Any) -> str:
    d = parse_date(value)
    return d.isoformat() if d else ""


def week_start(value: Any) -> date | None:
    """그 주의 월요일."""
    d = parse_date(value)
    return None if d is None else d - timedelta(days=d.weekday())


def week_start_key(value: Any) -> str:
    ws = week_start(value)
    return ws.isoformat() if ws else ""


def week_days(value: Any) -> list[date]:
    ws = week_start(value)
    if ws is None:
        return []
    return [ws + timedelta(days=i) for i in range(7)]


def week_label(value: Any) -> str:
    days = week_days(value)
    if not days:
        return ""
    return f"{days[0].month}/{days[0].day} ~ {days[-1].month}/{days[-1].day}"


def day_key(value: Any) -> str:
    d = parse_date(value)
    return DAY_KEYS[d.weekday()] if d else "mon"


def day_label(value: Any) -> str:
    d = parse_date(value)
    return DAY_LABELS[d.weekday()] if d else ""


def month_label(value: Any) -> str:
    d = parse_date(value)
    return f"{d.year}년 {d.month}월" if d else ""


def month_start(value: Any) -> date | None:
    d = parse_date(value)
    return d.replace(day=1) if d else None


def add_months(value: Any, delta: int) -> date:
    """월 더하기(1일 기준). 12월 +1 → 다음 해 1월."""
    d = month_start(value) or clock.today().replace(day=1)
    index = d.year * 12 + (d.month - 1) + int(delta)
    return date(index // 12, index % 12 + 1, 1)


def parse_time(value: Any, default: int = 0) -> int:
    """'21:30' → 1290(분). 형식이 틀리면 default."""
    text = str(value or "").strip()
    if not text:
        return default
    parts = text.split(":")
    if len(parts) < 2:
        return default
    try:
        hour, minute = int(parts[0]), int(parts[1])
    except (TypeError, ValueError):
        return default
    if not (0 <= hour <= 24 and 0 <= minute <= 59):
        return default
    if hour == 24 and minute:
        return default
    return hour * 60 + minute


def format_time(minutes: Any) -> str:
    try:
        total = int(minutes)
    except (TypeError, ValueError):
        return "00:00"
    total = max(0, min(total, 24 * 60))
    return f"{total // 60:02d}:{total % 60:02d}"


def duration(start: int, end: int) -> int:
    return max(0, int(end) - int(start))


def overlap(a_start: int, a_end: int, b_start: int, b_end: int) -> int:
    return max(0, min(a_end, b_end) - max(a_start, b_start))


def minutes_label(minutes: Any) -> str:
    """320 → '5시간 20분'."""
    try:
        total = max(0, int(minutes))
    except (TypeError, ValueError):
        return "0분"
    hours, rest = divmod(total, 60)
    if hours and rest:
        return f"{hours}시간 {rest}분"
    if hours:
        return f"{hours}시간"
    return f"{rest}분"


# ── plan 정규화 ──────────────────────────────────────────────────────
def _clean_text(value: Any, limit: int = MAX_SLOT_TEXT) -> str:
    return str(value or "").strip()[:limit]


def clean_hours_block(raw: Any) -> dict:
    """한 교시의 교과·교재. 과목이 비었으면 '비어 있음'으로 둔다."""
    if not isinstance(raw, Mapping):
        return {"subject": "", "textbook": "", "memo": ""}
    subject = str(raw.get("subject") or "").strip()
    if subject not in SUBJECT_IDS:
        subject = ""
    return {"subject": subject, "textbook": _clean_text(raw.get("textbook")),
            "memo": _clean_text(raw.get("memo"), 60)}


def normalize_hours(raw: Any) -> dict[str, dict]:
    """{교시id: {subject, textbook, memo}} — 모르는 교시는 버린다."""
    from timetable import PERIOD_IDS

    out: dict[str, dict] = {}
    if not isinstance(raw, Mapping):
        return out
    for pid, value in raw.items():
        key = str(pid)
        if key not in PERIOD_IDS or not isinstance(value, Mapping):
            continue
        block = clean_hours_block(value)
        if block["subject"] or block["textbook"]:
            out[key] = block
    return out


def normalize_hours_week(raw: Any) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if not isinstance(raw, Mapping):
        return out
    for dkey in DAY_KEYS:
        rows = normalize_hours(raw.get(dkey))
        if rows:
            out[dkey] = rows
    return out


def normalize_slots(raw: Any) -> dict[str, list[dict]]:
    """{날짜: [블록, ...]} — 시간 형식·과목을 검사하고 겹치는 블록은 버린다."""
    out: dict[str, list[dict]] = {}
    if not isinstance(raw, Mapping):
        return out
    for dkey, rows in raw.items():
        iso = date_key(dkey)
        if not iso or not isinstance(rows, list):
            continue
        clean: list[dict] = []
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            start = parse_time(row.get("start"), -1)
            end = parse_time(row.get("end"), -1)
            subject = str(row.get("subject") or "").strip()
            if start < 0 or end <= start or subject not in SUBJECT_IDS:
                continue
            block = {"start": format_time(start), "end": format_time(end),
                     "subject": subject, "textbook": _clean_text(row.get("textbook")),
                     "goal": _clean_text(row.get("goal"))}
            if any(overlap(start, end, parse_time(b["start"]), parse_time(b["end"])) for b in clean):
                continue
            clean.append(block)
        if clean:
            clean.sort(key=lambda b: parse_time(b["start"]))
            out[iso] = clean
    return out


def normalize_fixed(raw: Any) -> dict | None:
    if not isinstance(raw, Mapping):
        return None
    start = date_key(raw.get("from"))
    end = date_key(raw.get("until"))
    weeks = normalize_hours_week(raw.get("weeks"))
    if not start or not end or not weeks:
        return None
    return {"from": start, "until": end, "weeks": weeks,
            "pinned_at": _clean_text(raw.get("pinned_at"), 40)}


def default_plan() -> dict:
    from weekly import default_weekly

    return {"version": PLAN_VERSION, "timetable": {"week": {}, "fixed": None}, "slots": {},
            "weekly": default_weekly()}


def normalize_plan(plan: Any) -> dict:
    """오래된·일부만 저장된 plan도 화면에서 안전하게 쓸 수 있게 채운다."""
    from weekly import default_weekly, normalize_weekly

    if not isinstance(plan, Mapping):
        return default_plan()
    timetable = plan.get("timetable") if isinstance(plan.get("timetable"), Mapping) else {}
    weekly = plan.get("weekly")
    return {
        "version": PLAN_VERSION,
        "timetable": {
            "week": normalize_hours_week(timetable.get("week")),
            "fixed": normalize_fixed(timetable.get("fixed")),
        },
        "slots": normalize_slots(plan.get("slots")),
        "weekly": normalize_weekly(weekly) if isinstance(weekly, Mapping) else default_weekly(),
    }


# ── 비율 ─────────────────────────────────────────────────────────────
def pct(done: Any, target: Any) -> float | None:
    """목표 대비 비율(%). 목표가 0이면 None. 100을 넘을 수 있다."""
    try:
        done_f, target_f = float(done or 0), float(target or 0)
    except (TypeError, ValueError):
        return None
    if target_f <= 0:
        return None
    return max(0.0, done_f) / target_f * 100.0


def water_level(value: Any) -> float:
    """병에 그릴 높이 0.0~1.0 — 100%에서 멈춘다."""
    ratio = pct(value, 100)
    if ratio is None:
        return 0.0
    return max(0.0, min(1.0, ratio / 100.0))
