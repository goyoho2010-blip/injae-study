"""자기주도 학습 플랜(엑셀형 주간표) 칸 ↔ 교재 병 매칭 — 순수 함수(v3.8).

원장님·강사 화면의 '자기주도 학습 플랜 (엑셀형)' 표에서 학습 칸 하나를 누르면
그 칸과 연결된 교재 병(남은 양·진행률·상태·날짜별 차감 이력)이 바로 보인다.
그 계산을 Streamlit 없이 여기서 한다(화면은 render_html.interactive_weekly_grid_html).

매칭 우선순위
1. **교재명 일치**: 칸의 `textbook`과 병의 `textbook`을 소문자·공백 제거로 견주어
   같거나 한쪽이 다른 쪽을 포함하면(`마플 수1` ↔ `마플수1`, `워드마스터` ↔ `워드마스터 수능2000`)
   그 병들. 비어 있는 교재명은 일치로 치지 않는다.
2. **같은 과목**: 교재명이 맞는 병이 하나도 없으면 `cell.subject`가 같은 병 전체.
   진행 중(남은 양 > 0) 먼저, 완독(남은 0)은 `완독` 배지로 뒤에 둔다.

- 완독된 병도 매칭되면 `완독 (남은 0%)`로 표시해 변화상이 끊기지 않게 한다.
- 잔량 배지: 매칭된 병이 1권이면 `남은 XX%`, 여러 권이면 합산(남은 합 / 전체 합) `남은 XX%`.
- 날짜별 차감 이력: 병마다 최근 20건(날짜·변화량·그 뒤 남은 양·메모), 최근 것이 위.
- 고정 칸(VOCA·점심·저녁·인재관)과 빈 칸은 병을 매칭하지 않고 안내 문구만 돌려준다.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping

import plan_service as ps
import weekly as wk

HISTORY_LIMIT = 20

# 칸 종류 — 화면(JS)과 시험이 같은 낱말을 쓴다.
KIND_STUDY = "study"
KIND_EMPTY = "empty"
KIND_FIXED = (wk.KIND_VOCA, wk.KIND_MEAL, wk.KIND_INJAE)

MATCH_TEXTBOOK = "textbook"
MATCH_SUBJECT = "subject"


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def normalize_name(value: Any) -> str:
    """교재명 견주기용 — 소문자로 바꾸고 모든 공백을 없앤다."""
    return "".join(str(value if value is not None else "").lower().split())


def textbook_matches(cell_book: Any, bottle_book: Any) -> bool:
    """교재명 일치 — 정규화한 두 글자가 같거나 한쪽이 다른 쪽을 포함(빈 글자는 일치 아님)."""
    left, right = normalize_name(cell_book), normalize_name(bottle_book)
    if not left or not right:
        return False
    return left == right or left in right or right in left


def cell_kind(cell: Mapping | None) -> str:
    """칸 종류 — 'study' | 'voca' | 'meal' | 'injae' | 'empty'."""
    if not isinstance(cell, Mapping) or not cell:
        return KIND_EMPTY
    kind = str(cell.get("kind") or "")
    if kind in KIND_FIXED:
        return kind
    return KIND_STUDY


def _bottle_logs(logs: Iterable[Mapping] | None, bottle_id: str) -> list[dict]:
    """그 병의 차감 기록만 시간순으로."""
    own = [dict(row) for row in (logs or [])
           if str(row.get("bottle_id") or "") == bottle_id]
    own.sort(key=lambda row: (ps.date_key(row.get("date")), str(row.get("created_at") or "")))
    return own


def bottle_view(bottle: Mapping, logs: Iterable[Mapping] | None = None,
                history_limit: int = HISTORY_LIMIT) -> dict:
    """병 하나 → 화면이 그대로 쓰는 모양(남은 양·비율·상태·최근 차감 이력)."""
    bottle_id = str(bottle.get("id") or "")
    own = _bottle_logs(logs, bottle_id)
    total = max(0, _int(bottle.get("total")))
    if bottle.get("deducted") is not None:
        deducted = max(0, _int(bottle.get("deducted")))
    else:
        deducted = sum(max(0, _int(row.get("amount"))) for row in own)
    remaining = max(0, total - deducted) if total > 0 else 0
    complete = total > 0 and remaining == 0
    level = (remaining / total) if total > 0 else 0.0
    remaining_pct = int(round(level * 100)) if total > 0 else 0

    history: list[dict] = []
    left = total
    for row in own:
        amount = max(0, _int(row.get("amount")))
        left = max(0, left - amount)
        history.append({
            "date": ps.date_key(row.get("date")),
            "amount": amount,
            "remaining": left,
            "memo": str(row.get("memo") or ""),
            "created_at": str(row.get("created_at") or ""),
        })
    limit = max(0, _int(history_limit))
    history = list(reversed(history[-limit:])) if limit else []

    status = bottle.get("status") if isinstance(bottle.get("status"), Mapping) else {}
    status_kind = str(status.get("kind") or "")
    status_label = str(status.get("label") or "")
    if complete:
        status_kind, status_label = "done", "완료"
    elif not status_kind:
        status_kind, status_label = "ok", "진행 중"

    subject = str(bottle.get("subject") or "")
    return {
        "id": bottle_id,
        "textbook": str(bottle.get("textbook") or ""),
        "subject": subject,
        "subject_label": ps.SUBJECT_LABELS.get(subject, subject),
        "unit": str(bottle.get("unit") or ""),
        "total": total,
        "deducted": deducted,
        "remaining": remaining,
        "level": level,
        "remaining_pct": remaining_pct,
        "complete": complete,
        "complete_label": ("완독 (남은 0%)" if complete else ""),
        "color": ps.SUBJECT_COLORS.get(subject, "#4f83ff"),
        "status_kind": status_kind,
        "status_label": status_label,
        "completed_at": ps.date_key(bottle.get("completed_at")),
        "history": history,
        "history_total": len(own),
    }


def remaining_summary(views: Iterable[Mapping]) -> dict:
    """매칭된 병 묶음의 잔량 — 1권이면 그 병, 여러 권이면 합산(남은 합 / 전체 합)."""
    rows = list(views or [])
    total = sum(max(0, _int(v.get("total"))) for v in rows)
    remaining = sum(max(0, _int(v.get("remaining"))) for v in rows)
    pct = int(round(remaining / total * 100)) if total > 0 else None
    return {
        "total": total,
        "remaining": remaining,
        "remaining_pct": pct,
        "badge": (f"남은 {pct}%" if pct is not None else ""),
    }


def match_bottles_for_cell(cell: Mapping | None, bottles: Iterable[Mapping] | None,
                           logs: Iterable[Mapping] | None = None,
                           history_limit: int = HISTORY_LIMIT) -> tuple[list[dict], str]:
    """학습 칸 하나에 매칭되는 교재 병들 → (병 목록, 매칭 방식 'textbook'|'subject'|'')."""
    if cell_kind(cell) != KIND_STUDY:
        return [], ""
    rows = [b for b in (bottles or []) if isinstance(b, Mapping)]
    picked = [b for b in rows if textbook_matches(cell.get("textbook"), b.get("textbook"))]
    mode = MATCH_TEXTBOOK if picked else ""
    if not picked:
        subject = str(cell.get("subject") or "")
        if subject:
            picked = [b for b in rows if str(b.get("subject") or "") == subject]
            mode = MATCH_SUBJECT if picked else ""
    if not picked:
        return [], ""
    views = [bottle_view(b, logs, history_limit) for b in picked]
    # 진행 중 먼저, 완독은 뒤에 — 같은 묶음 안에서는 저장 순서(만든 차례)를 지킨다(안정 정렬).
    views.sort(key=lambda view: 1 if view.get("complete") else 0)
    return views, mode


def match_cells(cells: Any, bottles: Iterable[Mapping] | None,
                all_logs: Iterable[Mapping] | None = None,
                history_limit: int = HISTORY_LIMIT) -> dict[str, dict]:
    """주간 표의 모든 칸(요일 × 시간) → 칸별 매칭 결과.

    반환: `{"mon|09:00": {"key","day","day_label","row","time_label","kind","subject",
    "subject_label","textbook","goal","match","matched","badge","remaining_pct",
    "total","remaining","bottles":[...],"note"}}`.
    """
    grid = wk.matrix(cells)
    logs = list(all_logs or [])
    out: dict[str, dict] = {}
    for row in grid["rows"]:
        for day, cell in zip(grid["days"], row["cells"]):
            key = f"{day}|{row['key']}"
            kind = cell_kind(cell)
            source = cell if isinstance(cell, Mapping) else {}
            subject = str(source.get("subject") or "")
            item = {
                "key": key, "day": day,
                "day_label": ps.DAY_KEY_TO_LABEL.get(day, day),
                "row": row["key"], "time_label": row["label"], "kind": kind,
                "subject": subject,
                "subject_label": ps.SUBJECT_LABELS.get(subject, ""),
                "textbook": str(source.get("textbook") or ""),
                "goal": str(source.get("goal") or ""),
                "match": "", "matched": False, "badge": "", "remaining_pct": None,
                "total": 0, "remaining": 0, "bottles": [], "note": "",
            }
            if kind == KIND_STUDY:
                views, mode = match_bottles_for_cell(cell, bottles, logs, history_limit)
                summary = remaining_summary(views)
                item.update({
                    "match": mode, "matched": bool(views),
                    "badge": summary["badge"], "remaining_pct": summary["remaining_pct"],
                    "total": summary["total"], "remaining": summary["remaining"],
                    "bottles": views,
                })
            elif kind != KIND_EMPTY:
                item["note"] = wk.fixed_note(day, row["key"]) or "고정 시간"
            out[key] = item
    return out


def study_matches(matches: Mapping[str, Mapping] | None) -> list[dict]:
    """매칭 결과 중 교재 병이 연결된 학습 칸만(요약·시험용)."""
    return [dict(item) for item in (matches or {}).values()
            if item.get("kind") == KIND_STUDY and item.get("bottles")]
