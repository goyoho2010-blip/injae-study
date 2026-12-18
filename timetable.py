"""정규 시간표(09:00~22:50)와 📌 고정 — 횡성인재육성관 고등부 방학 '9 to 10'.

첨부 시간표를 그대로 옮겼다.

  1~3교시 09:00~12:00  월~금 자율학습(희망자 선택) / 토 미니모의·더프 모의고사
  점심     12:00~12:50
  4교시    13:00~14:00  자율학습
  5~7교시  14:00~17:00  월·화·목 특강 국영수(전원 의무) / 수·금 자율학습 / 토 자율학습
  저녁     17:00~17:50
  8~11교시 18:00~22:50  월·화·목 정규수업(전원 의무) / 수·금 사과탐 특강(희망자 선택)
                        / 토 귀가·자율학습

- 희망자 선택: 오전 자율학습, 사과탐 특강
- 전원 의무 수강: 특강 국영수, 정규수업

📌 고정: 학생이 반별·주간 교과시간을 작성하고 `📌 고정`을 누르면 그 주 월요일부터
2027-02-28까지 매주 같은 일정이 적용된다. 공휴일·명절·국경일은 자동 휴관으로 빠진다.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Mapping

import calendar_kr
import clock
import plan_service as ps

# ── 교시 ─────────────────────────────────────────────────────────────
PERIODS: tuple[dict, ...] = (
    {"id": "1", "label": "1교시", "start": "09:00", "end": "10:00"},
    {"id": "2", "label": "2교시", "start": "10:00", "end": "11:00"},
    {"id": "3", "label": "3교시", "start": "11:00", "end": "12:00"},
    {"id": "4", "label": "4교시", "start": "13:00", "end": "14:00"},
    {"id": "5", "label": "5교시", "start": "14:00", "end": "15:00"},
    {"id": "6", "label": "6교시", "start": "15:00", "end": "16:00"},
    {"id": "7", "label": "7교시", "start": "16:00", "end": "17:00"},
    {"id": "8", "label": "8교시", "start": "18:00", "end": "19:00"},
    {"id": "9", "label": "9교시", "start": "19:00", "end": "20:00"},
    {"id": "10", "label": "10교시", "start": "20:00", "end": "21:00"},
    {"id": "11", "label": "11교시", "start": "21:00", "end": "22:50"},
)
PERIOD_IDS = tuple(p["id"] for p in PERIODS)
PERIOD_BY_ID = {p["id"]: p for p in PERIODS}

MEALS: tuple[dict, ...] = (
    {"label": "점심", "start": "12:00", "end": "12:50"},
    {"label": "저녁", "start": "17:00", "end": "17:50"},
)

ACT_SELF = "자율학습"
ACT_DUTY = "특강 국영수"
ACT_CLASS = "정규수업"
ACT_SCI = "사과탐 특강"
ACT_MOCK = "미니모의 / 더프"
ACT_HOME = "귀가 / 자율학습"

MODE_DUTY = "의무"
MODE_OPTIONAL = "선택"

# 화면 CSS 클래스(활동별 색)
ACTIVITY_CLASS = {
    ACT_SELF: "act-self",
    ACT_DUTY: "act-duty",
    ACT_CLASS: "act-class",
    ACT_SCI: "act-sci",
    ACT_MOCK: "act-mock",
    ACT_HOME: "act-home",
}


def _block(periods: str, start: str, end: str, activity: str, mode: str, note: str = "") -> dict:
    return {"periods": periods, "start": start, "end": end,
            "activity": activity, "mode": mode, "note": note}


# 월~금 공통(월·화·목은 특강 국영수, 수·금은 자율 + 사과탐 특강)
_MON_THU = (
    _block("1~3", "09:00", "12:00", ACT_SELF, MODE_OPTIONAL, "희망자 선택"),
    _block("4", "13:00", "14:00", ACT_SELF, MODE_OPTIONAL, "희망자 선택"),
    _block("5~7", "14:00", "17:00", ACT_DUTY, MODE_DUTY, "전원 의무"),
    _block("8~11", "18:00", "22:50", ACT_CLASS, MODE_DUTY, "전원 의무"),
)
_WED_FRI = (
    _block("1~3", "09:00", "12:00", ACT_SELF, MODE_OPTIONAL, "희망자 선택"),
    _block("4", "13:00", "14:00", ACT_SELF, MODE_OPTIONAL, "희망자 선택"),
    _block("5~7", "14:00", "17:00", ACT_SELF, MODE_OPTIONAL, "희망자 선택"),
    _block("8~11", "18:00", "22:50", ACT_SCI, MODE_OPTIONAL, "희망자 선택"),
)
_SAT = (
    _block("1~3", "09:00", "12:00", ACT_MOCK, MODE_OPTIONAL, "변형시간"),
    _block("4", "13:00", "14:00", ACT_SELF, MODE_OPTIONAL, ""),
    _block("5~7", "14:00", "17:00", ACT_SELF, MODE_OPTIONAL, ""),
    _block("8~11", "18:00", "22:50", ACT_HOME, MODE_OPTIONAL, "귀가 또는 자율"),
)

REGULAR_BLOCKS: dict[str, tuple[dict, ...]] = {
    "mon": _MON_THU,
    "tue": _MON_THU,
    "wed": _WED_FRI,
    "thu": _MON_THU,
    "fri": _WED_FRI,
    "sat": _SAT,
    "sun": (),
}

REGULAR_NOTE = ("희망자 선택: 오전 자율학습, 사과탐 특강 · "
                "전원 의무 수강: 특강 국영수, 정규수업")


# ── 교시 계산 ────────────────────────────────────────────────────────
def periods_in(block: Mapping) -> list[str]:
    """'1~3' → ['1','2','3'], '8' → ['8']."""
    text = str(block.get("periods") or "").strip()
    if "~" in text:
        left, _, right = text.partition("~")
        try:
            start, end = int(left), int(right)
        except ValueError:
            return []
        return [str(i) for i in range(start, end + 1) if str(i) in PERIOD_BY_ID]
    return [text] if text in PERIOD_BY_ID else []


def block_minutes(block: Mapping) -> int:
    return ps.duration(ps.parse_time(block.get("start")), ps.parse_time(block.get("end")))


def regular_blocks(day: Any) -> list[dict]:
    """그 요일의 정규 시간표 블록(공휴일과 무관한 '평일 기준')."""
    return [dict(b) for b in REGULAR_BLOCKS.get(ps.day_key(day), ())]


def day_info(plan: Any, day: Any) -> dict:
    """그날의 정규 시간표·휴관 여부·교과시간."""
    plan = ps.normalize_plan(plan)
    d = ps.parse_date(day)
    iso = ps.date_key(d)
    key = ps.day_key(d)
    info = calendar_kr.closure(d)
    blocks = regular_blocks(d)
    off = key == "sun" and not info
    return {
        "date": iso, "weekday": ps.day_label(d), "key": key,
        "closed": bool(info) or off,
        "holiday": info,
        "reason": (info or {}).get("reason") or ("일요일 휴무" if off else ""),
        "blocks": blocks,
        "meals": [dict(m) for m in MEALS],
        "fixed": is_fixed(plan, d),
        "off": off,
        "hours": effective_hours(plan, d),
    }


def week_view(plan: Any, week: Any) -> list[dict]:
    return [day_info(plan, d) for d in ps.week_days(week)]


# ── 자습 시간대(30분 플랜의 바탕) ────────────────────────────────────
def _merge(windows: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(windows):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def self_study_windows(day: Any) -> list[tuple[int, int]]:
    """그날 30분 플랜을 세울 수 있는 시간대(분). 자율학습·귀가/자율·모의 시간.

    공휴일·일요일은 빈 목록. 4교시와 5~7교시처럼 붙어 있는 자율 시간은 하나로 합친다.
    """
    d = ps.parse_date(day)
    if d is None or calendar_kr.is_closed(d) or ps.day_key(d) == "sun":
        return []
    windows = []
    for block in regular_blocks(d):
        if block["activity"] in (ACT_SELF, ACT_HOME, ACT_MOCK):
            windows.append((ps.parse_time(block["start"]), ps.parse_time(block["end"])))
    return _merge(windows)


def self_study_minutes(day: Any) -> int:
    return sum(end - start for start, end in self_study_windows(day))


# ── 교과시간(반별·주간) + 📌 고정 ────────────────────────────────────
def fixed(plan: Any) -> dict | None:
    return ps.normalize_plan(plan)["timetable"]["fixed"]


def is_fixed(plan: Any, day: Any) -> bool:
    """그날이 고정 일정으로 도는가(고정 기간 안이고 휴관이 아닐 때)."""
    item = fixed(plan)
    d = ps.parse_date(day)
    if not item or not d:
        return False
    return item["from"] <= d.isoformat() <= item["until"] and not calendar_kr.is_closed(d)


def fixed_source(plan: Any, day: Any) -> dict[str, dict]:
    """그날 적용할 교과시간 표({교시: {subject,textbook,memo}})."""
    plan = ps.normalize_plan(plan)
    d = ps.parse_date(day)
    if d is None or calendar_kr.is_closed(d):
        return {}
    item = plan["timetable"]["fixed"]
    if item and item["from"] <= d.isoformat() <= item["until"]:
        return dict(item["weeks"].get(ps.day_key(d)) or {})
    return dict(plan["timetable"]["week"].get(ps.day_key(d)) or {})


def effective_hours(plan: Any, day: Any) -> dict[str, dict]:
    """그날 실제로 적용되는 교과시간(휴관이면 빈 값)."""
    return fixed_source(plan, day)


def set_hours(plan: Any, day: Any, period_id: str, subject: str,
              textbook: str = "", memo: str = "", target: str = "auto") -> dict:
    """한 교시의 교과·교재를 적는다.

    target="auto" — 📌 고정 중이면 고정 일정을, 아니면 그 주 일정을 고친다.
    target="week" / "fixed" — 지정한 쪽을 고친다.
    """
    plan = ps.normalize_plan(plan)
    key = ps.day_key(day)
    if period_id not in PERIOD_BY_ID:
        raise ValueError(f"알 수 없는 교시: {period_id}")
    if subject and subject not in ps.SUBJECT_IDS:
        raise ValueError(f"알 수 없는 과목: {subject}")
    use_fixed = target == "fixed" or (target == "auto" and fixed(plan) is not None)
    if use_fixed:
        item = plan["timetable"]["fixed"]
        if not item:
            item = {"from": ps.week_start_key(day), "until": calendar_kr.fixed_until_key(),
                    "weeks": {}, "pinned_at": ""}
            plan["timetable"]["fixed"] = item
        box = item["weeks"].setdefault(key, {})
    else:
        box = plan["timetable"]["week"].setdefault(key, {})
    if not subject and not textbook:
        box.pop(period_id, None)
    else:
        box[period_id] = {"subject": subject, "textbook": ps._clean_text(textbook),
                          "memo": ps._clean_text(memo, 60)}
    return plan


def pin(plan: Any, week: Any, weeks: Mapping | None = None) -> dict:
    """📌 고정 — 그 주 월요일부터 2027-02-28까지 같은 주간 일정을 반복한다.

    weeks를 주지 않으면 plan["timetable"]["week"]를 그대로 고정한다.
    """
    plan = ps.normalize_plan(plan)
    ws = ps.week_start(week)
    if ws is None:
        raise ValueError("고정할 주(월요일)가 필요합니다.")
    schedule = ps.normalize_hours_week(weeks if weeks is not None else plan["timetable"]["week"])
    if not schedule:
        raise ValueError("고정할 교과시간이 없습니다. 먼저 요일별 교과시간을 적어 주세요.")
    plan["timetable"]["fixed"] = {
        "from": ws.isoformat(), "until": calendar_kr.fixed_until_key(),
        "weeks": schedule, "pinned_at": ps.date_key(clock.today()),
    }
    return plan


def unpin(plan: Any) -> dict:
    """고정을 풀되, 고정해 두었던 일정은 이번 주 일정으로 남긴다."""
    plan = ps.normalize_plan(plan)
    item = plan["timetable"].get("fixed")
    if item and item.get("weeks"):
        plan["timetable"]["week"] = {k: dict(v) for k, v in item["weeks"].items()}
    plan["timetable"]["fixed"] = None
    return plan


def fixed_summary(plan: Any) -> str:
    item = fixed(plan)
    if not item:
        return ""
    return f"{item['from']} ~ {item['until']} 매주 같은 일정"


def fixed_weeks(plan: Any) -> list[dict]:
    """고정 기간의 주 목록(주별 휴관일 포함) — 화면 안내용."""
    item = fixed(plan)
    if not item:
        return []
    start = ps.parse_date(item["from"])
    end = ps.parse_date(item["until"])
    out = []
    cursor = ps.week_start(start)
    while cursor and cursor <= end:
        days = []
        for i in range(7):
            d = cursor + timedelta(days=i)
            info = calendar_kr.closure(d)
            days.append({"date": d.isoformat(), "weekday": ps.day_label(d),
                         "closed": bool(info), "reason": (info or {}).get("reason", "")})
        out.append({"week_start": cursor.isoformat(), "label": ps.week_label(cursor), "days": days})
        cursor += timedelta(days=7)
    return out


# ── 시간표 글자 ──────────────────────────────────────────────────────
def hours_label(plan: Any, day: Any, period_id: str, with_textbook: bool = True) -> str:
    block = effective_hours(plan, day).get(str(period_id)) or {}
    subject = block.get("subject") or ""
    if not subject:
        return ""
    label = ps.SUBJECT_LABELS.get(subject, subject)
    textbook = block.get("textbook") or ""
    return f"{label} · {textbook}" if (with_textbook and textbook) else label
