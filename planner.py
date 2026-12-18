"""30분 단위 학습 플랜 — 주간 플래너 + 월간 플래너.

자율학습 시간대(예: 09:00~12:00)를 30분 칸으로 쪼개고, 학생이 **과목·교재·목표 분량**을
블록으로 적는다. 시작~종료를 30분 단위로 고르며, 여러 칸을 붙여 한 블록(예: 09:00~10:30)으로
묶을 수 있다. 블록이 겹치거나 자율학습 시간 밖이면 저장하지 않고 이유를 알려 준다.
"""

from __future__ import annotations

import calendar
from datetime import date
from typing import Any, Iterable, Mapping

import clock
import plan_service as ps
import timetable as tt

SLOT_MIN = ps.SLOT_UNIT_MIN
WEEK_ROWS = 7


# ── 30분 칸 ──────────────────────────────────────────────────────────
def _window_boundaries(start: int, end: int) -> list[int]:
    out, cursor = [start], start
    while cursor < end:
        cursor = min(cursor + SLOT_MIN, end)
        out.append(cursor)
    return out


def boundaries(day: Any) -> list[int]:
    """그날 블록의 시작·종료로 고를 수 있는 시각(분)."""
    out: list[int] = []
    for start, end in tt.self_study_windows(day):
        out.extend(_window_boundaries(start, end))
    return sorted(set(out))


def boundary_labels(day: Any) -> list[str]:
    return [ps.format_time(m) for m in boundaries(day)]


def slot_pairs(day: Any) -> list[dict]:
    """30분 칸 목록 [{'start','end','label'}]."""
    out = []
    for start, end in tt.self_study_windows(day):
        for left, right in zip(_window_boundaries(start, end), _window_boundaries(start, end)[1:]):
            out.append({"start": ps.format_time(left), "end": ps.format_time(right),
                        "label": f"{ps.format_time(left)}~{ps.format_time(right)}"})
    return out


def day_blocks(plan: Any, day: Any) -> list[dict]:
    plan = ps.normalize_plan(plan)
    return [dict(b) for b in plan["slots"].get(ps.date_key(day), [])]


def week_blocks(plan: Any, week: Any) -> dict[str, list[dict]]:
    plan = ps.normalize_plan(plan)
    return {d.isoformat(): day_blocks(plan, d) for d in ps.week_days(week)}


def add_block(plan: Any, day: Any, start: Any, end: Any, subject: str,
              textbook: str = "", goal: str = "") -> dict:
    """30분 칸 블록 하나 추가. 잘못된 값이면 ValueError(이유 포함)."""
    plan = ps.normalize_plan(plan)
    iso = ps.date_key(day)
    s, e = ps.parse_time(start, -1), ps.parse_time(end, -1)
    if not iso:
        raise ValueError("날짜가 필요합니다.")
    if s < 0 or e <= s:
        raise ValueError("시작과 종료 시각을 골라 주세요(종료가 시작보다 뒤여야 합니다).")
    if subject not in ps.SUBJECT_IDS:
        raise ValueError("과목을 골라 주세요.")
    windows = tt.self_study_windows(day)
    if not windows:
        raise ValueError("이 날은 자율학습 시간이 없습니다(휴관·일요일).")
    window = next(((a, b) for a, b in windows if a <= s < e <= b), None)
    if window is None:
        raise ValueError("자율학습 시간 안에서 시작~종료를 골라 주세요.")
    marks = _window_boundaries(*window)
    if s not in marks or e not in marks:
        raise ValueError("시작·종료는 30분 단위로 골라 주세요.")
    for block in plan["slots"].get(iso, []):
        if ps.overlap(s, e, ps.parse_time(block["start"]), ps.parse_time(block["end"])) > 0:
            raise ValueError(f"{block['start']}~{block['end']} 블록과 겹칩니다. "
                             "그 시간을 고치거나 다른 칸을 골라 주세요.")
    entry = {"start": ps.format_time(s), "end": ps.format_time(e), "subject": subject,
             "textbook": ps._clean_text(textbook), "goal": ps._clean_text(goal)}
    plan["slots"].setdefault(iso, []).append(entry)
    plan["slots"][iso].sort(key=lambda b: ps.parse_time(b["start"]))
    return plan


def remove_block(plan: Any, day: Any, index: int) -> dict:
    """그날 블록 하나 지우기(0부터)."""
    plan = ps.normalize_plan(plan)
    iso = ps.date_key(day)
    rows = plan["slots"].get(iso) or []
    if 0 <= int(index) < len(rows):
        rows.pop(int(index))
    if not rows:
        plan["slots"].pop(iso, None)
    return plan


def clear_day(plan: Any, day: Any) -> dict:
    plan = ps.normalize_plan(plan)
    plan["slots"].pop(ps.date_key(day), None)
    return plan


def copy_week(plan: Any, source_week: Any, target_week: Any) -> dict:
    """지난주 30분 플랜을 요일 그대로 이번 주로 복사(겨냥 주의 기존 블록은 지운 뒤)."""
    plan = ps.normalize_plan(plan)
    src = ps.week_days(source_week)
    dst = ps.week_days(target_week)
    if len(src) != 7 or len(dst) != 7:
        return plan
    for source_day, target_day in zip(src, dst):
        rows = plan["slots"].get(source_day.isoformat())
        target_iso = target_day.isoformat()
        plan["slots"].pop(target_iso, None)
        if rows and tt.self_study_windows(target_day):
            plan["slots"][target_iso] = [dict(r) for r in rows]
    return plan


def minutes(blocks: Iterable[Mapping]) -> int:
    total = 0
    for block in blocks or []:
        total += ps.duration(ps.parse_time(block.get("start")), ps.parse_time(block.get("end")))
    return total


def subject_minutes(blocks: Iterable[Mapping]) -> dict[str, int]:
    out = {sid: 0 for sid in ps.SUBJECT_IDS}
    for block in blocks or []:
        sid = str(block.get("subject") or "")
        if sid in out:
            out[sid] += ps.duration(ps.parse_time(block.get("start")),
                                    ps.parse_time(block.get("end")))
    return out


def day_summary(plan: Any, day: Any) -> dict:
    plan = ps.normalize_plan(plan)
    info = tt.day_info(plan, day)
    blocks = day_blocks(plan, day)
    return {
        "date": info["date"], "weekday": info["weekday"], "closed": info["closed"],
        "reason": info["reason"], "blocks": blocks, "count": len(blocks),
        "minutes": minutes(blocks), "subjects": subject_minutes(blocks),
        "self_study_minutes": tt.self_study_minutes(day),
        "fixed": info["fixed"],
    }


def week_summary(plan: Any, week: Any) -> dict:
    days = [day_summary(plan, d) for d in ps.week_days(week)]
    total = sum(d["minutes"] for d in days)
    per_subject = {sid: sum(d["subjects"].get(sid, 0) for d in days) for sid in ps.SUBJECT_IDS}
    return {"week_start": ps.week_start_key(week), "label": ps.week_label(week),
            "days": days, "total_minutes": total, "subjects": per_subject,
            "planned_days": sum(1 for d in days if d["count"]),
            "closed_days": sum(1 for d in days if d["closed"])}


# ── 월간 플래너 ──────────────────────────────────────────────────────
def month_cells(plan: Any, year: int, month: int, today: Any = None) -> list[list[dict | None]]:
    """월간 달력(월요일 시작) — 이번 달이 아닌 칸은 None."""
    plan = ps.normalize_plan(plan)
    today_iso = ps.date_key(today)
    rows: list[list[dict | None]] = []
    for week in calendar.Calendar(firstweekday=0).monthdatescalendar(int(year), int(month)):
        row: list[dict | None] = []
        for d in week:
            if d.month != int(month):
                row.append(None)
                continue
            info = tt.day_info(plan, d)
            blocks = day_blocks(plan, d)
            row.append({
                "date": d.isoformat(), "day": d.day, "weekday": ps.day_label(d),
                "weekend": d.weekday() >= 5,
                "closed": info["closed"], "reason": info["reason"],
                "holiday": info["holiday"],
                "minutes": minutes(blocks), "count": len(blocks),
                "fixed": info["fixed"], "is_today": d.isoformat() == today_iso,
            })
        rows.append(row)
    return rows


def month_summary(plan: Any, year: int, month: int, today: Any = None) -> dict:
    rows = month_cells(plan, year, month, today)
    cells = [c for row in rows for c in row if c]
    return {
        "year": int(year), "month": int(month),
        "total_minutes": sum(c["minutes"] for c in cells),
        "planned_days": sum(1 for c in cells if c["count"]),
        "closed_days": sum(1 for c in cells if c["closed"]),
        "days": len(cells),
    }


def month_options(anchor: Any = None, back: int = 6, forward: int = 6) -> list[date]:
    base = ps.month_start(anchor) or ps.month_start(clock.today())
    return [ps.add_months(base, i) for i in range(-back, forward + 1)]
