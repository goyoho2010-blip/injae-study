"""교재 병(유리병) 시각화 — 남은 분량이 줄어드는 것이 눈에 보이게.

Streamlit은 `st.markdown(..., unsafe_allow_html=True)`에서 SVG 내부 요소를 지워 버리므로
(실서버 확인: `<svg>`는 남고 자식이 사라짐) 병·그래프는 **div + CSS**로 그린다.

v2 병의 뜻: 교재를 등록하면 **가득 찬 병(100% = 총 목표 분량)** 이 생기고,
마감 차감을 할 때마다 **남은 분량만큼 물이 내려간다**. 다 비우면 '완료'.

애니메이션 원리
- 물 높이는 최종값(%)으로 두고(애니메이션이 안 돌아도 결과가 맞다),
- CSS keyframes가 직전 높이 → 지금 높이로 움직인다(차감이면 내려간다).
"""

from __future__ import annotations

import html
from typing import Any, Iterable, Mapping

BOTTLE_BODY_H = 132  # px(안내용, 실제 높이는 CSS)


def esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def _num(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def clamp_level(value: Any) -> float:
    return max(0.0, min(1.0, _num(value, 0.0)))


def _fmt_qty(value: Any) -> str:
    number = _num(value, 0.0)
    return str(int(number)) if abs(number - int(number)) < 1e-9 else f"{number:.1f}"


def _pct(value: Any) -> str:
    return f"{clamp_level(value) * 100:.1f}%"


def bottle_css(uid: str, level: Any, prev_level: Any) -> str:
    """이 병 하나의 애니메이션 규칙(움직일 때만 만든다)."""
    now = clamp_level(level)
    start = 0.0 if prev_level is None else clamp_level(prev_level)
    if abs(start - now) < 0.005:
        return ""
    return ("@keyframes fill_" + uid + "{from{height:" + _pct(start) + "}to{height:" + _pct(now) + "}}"
            f"#w_{uid}{{animation:fill_{uid} 1.2s cubic-bezier(.25,.8,.3,1) .08s both}}")


def bottle_html(uid: str, level: Any, color: str, label: str = "") -> str:
    height = _pct(level)
    return (
        f"<div class='btl' style='--accent:{esc(color)}' role='img' "
        f"aria-label='{esc(label)} 병 남은 {height}'>"
        f"<div class='btl-cap'></div><div class='btl-neck'></div>"
        f"<div class='btl-body'><div class='btl-water' id='w_{uid}' style='height:{height}'></div>"
        f"<div class='btl-shine'></div></div></div>")


def bottle_card(item: Mapping, uid: str = "b0", prev_level: Any = None) -> str:
    """병 하나 + 교재 이름·남은 양·상태."""
    total = _num(item.get("total"))
    remaining = max(0.0, _num(item.get("remaining")))
    deducted = _num(item.get("deducted"))
    unit = esc(item.get("unit") or "")
    color = item.get("color") or "#4f83ff"
    level = item.get("level")
    if level is None:
        level = (remaining / total) if total > 0 else 0.0
    status = item.get("status") or {}
    kind = str(status.get("kind") or "ok")
    if total > 0:
        pct_show = f"{remaining / total * 100:.0f}%"
        caption = f"남은 {_fmt_qty(remaining)} / {_fmt_qty(total)} {unit}"
        if remaining <= 0:
            tail = "<b class='ok'>완료 · 병을 다 비웠습니다</b>"
        elif deducted <= 0:
            tail = "<span class='rest'>아직 차감 없음</span>"
        else:
            tail = f"<span class='rest'>정산 {_fmt_qty(deducted)}{unit}</span>"
    else:
        pct_show, caption, tail = "—", "총량 미설정", "<span class='rest'>교재를 다시 등록해 주세요</span>"
    badge = (f"<span class='bottle-badge b-{esc(kind)}'>{esc(status.get('label') or '')}</span>"
             if status.get("label") else "")
    subject = esc(item.get("label") or "")
    return (
        f"<div class='bottle-card' style='--accent:{esc(color)}'>"
        f"<div class='bottle-name'>{esc(item.get('textbook') or '')}</div>"
        f"<div class='bottle-sub'>{subject}</div>"
        f"{bottle_html(uid, level, color, item.get('textbook') or '')}"
        f"<div class='bottle-pct'>{pct_show}</div>"
        f"<div class='bottle-caption'>{caption}</div>"
        f"<div class='bottle-tail'>{tail}</div>{badge}</div>")


def bottles_html(items: Iterable[Mapping], prev_levels: Mapping[str, float] | None = None) -> str:
    """여러 병을 한 줄(좁으면 자동 줄바꿈)로. prev_levels가 있으면 그 높이에서 움직인다."""
    cards, css = [], []
    for index, item in enumerate(items):
        key = str(item.get("id") or item.get("subject") or f"s{index}")
        uid = f"{key}_{index}".replace("-", "_")
        prev = (prev_levels or {}).get(key) if prev_levels else None
        rule = bottle_css(uid, item.get("level"), prev)
        if rule:
            css.append(rule)
        cards.append(bottle_card(item, uid=uid, prev_level=prev))
    style = f"<style>{''.join(css)}</style>" if css else ""
    return f"{style}<div class='bottle-row'>{''.join(cards)}</div>"


def _date_dots(value: Any) -> str:
    """'2026-12-09' → '2026.12.09'."""
    text = str(value or "")[:10]
    return text.replace("-", ".") if len(text) == 10 else ""


def trophy_card(item: Mapping) -> str:
    """완독한 교재 하나 — 트로피 카드(교재명·과목·총 목표량·완독일)."""
    color = item.get("color") or "#f59e0b"
    subject = item.get("label") or item.get("subject") or ""
    unit = item.get("unit") or ""
    done = _date_dots(item.get("completed_at") or item.get("last_deduct"))
    total = _fmt_qty(item.get("total"))
    return (
        f"<div class='trophy-card' style='--accent:{esc(color)}' "
        f"aria-label='{esc(item.get('textbook') or '')} 완독 트로피'>"
        f"<div class='trophy-cup'>🏆</div>"
        f"<div class='trophy-name'>{esc(item.get('textbook') or '')}</div>"
        f"<div class='trophy-sub'>{esc(subject)} · 총 {total}{esc(unit)}</div>"
        f"<div class='trophy-date'>{esc(done)} 완독</div></div>")


def trophy_shelf_html(items: Iterable[Mapping]) -> str:
    """🏆 완독 트로피 선반 — 잔량 0이 된 교재를 영구 보관해 보여 준다."""
    rows = list(items or [])
    if not rows:
        return ("<div class='trophy-shelf empty'><div class='empty-note'>"
                "아직 완독한 교재가 없습니다. 교재 병을 다 비우면 여기에 트로피가 쌓입니다.</div></div>")
    cards = "".join(trophy_card(item) for item in rows)
    return (f"<div class='trophy-shelf'><div class='trophy-shelf-top'>"
            f"<span class='trophy-count'>🏆 완독 {len(rows)}권</span>"
            f"<span class='trophy-note'>잔량 0이 된 교재는 진행 중 목록에서 빠져 이 선반에 남습니다.</span>"
            f"</div><div class='trophy-row'>{cards}</div>"
            f"<div class='trophy-board'></div></div>")


def progress_bar_html(done: Any, total: Any, color: str = "#4f83ff", label: str = "") -> str:
    try:
        ratio = max(0.0, min(1.0, float(done or 0) / float(total))) if float(total or 0) > 0 else 0.0
    except (TypeError, ValueError):
        ratio = 0.0
    return (f"<div class='gauge'><div class='gauge-fill' style='width:{ratio * 100:.1f}%;"
            f"background:{esc(color)}'></div></div>"
            + (f"<div class='gauge-label'>{esc(label)}</div>" if label else ""))


def trend_chart_html(points: Iterable[Mapping], height: int = 210, color: str = "#fbbf24") -> str:
    """주간 계획 시간 막대(HTML/CSS)."""
    data = list(points or [])
    if not data:
        return "<div class='empty-note'>아직 그릴 기록이 없습니다.</div>"
    ceiling = max([float(p.get("value") or 0) for p in data] + [1.0])
    cols = []
    for point in data:
        value = float(point.get("value") or 0)
        bar = f"<div class='bar' style='height:{value / ceiling * 100:.1f}%;background:{color}'></div>"
        cols.append(f"<div class='col'><div class='bar-area'>"
                    f"<div class='bar-val'>{int(value // 60)}h{int(value % 60):02d}</div>{bar}</div>"
                    f"<div class='bar-lbl'>{esc(point.get('label') or '')}</div></div>")
    return f"<div class='chart' style='height:{height}px'><div class='chart-cols'>{''.join(cols)}</div></div>"


def day_bars_html(days: Iterable[Mapping], height: int = 180, color: str = "#4f83ff") -> str:
    """요일별 계획 시간(분) 막대."""
    data = list(days or [])
    if not data:
        return "<div class='empty-note'>아직 그릴 기록이 없습니다.</div>"
    ceiling = max([float(d.get("minutes") or 0) for d in data] + [1.0])
    cols = []
    for day in data:
        value = float(day.get("minutes") or 0)
        bar = f"<div class='bar' style='height:{value / ceiling * 100:.1f}%;background:{color}'></div>"
        cols.append(f"<div class='col'><div class='bar-area'>"
                    f"<div class='bar-val'>{int(value)}분</div>{bar}</div>"
                    f"<div class='bar-lbl'>{esc(day.get('weekday') or '')}</div></div>")
    return f"<div class='chart day-chart' style='height:{height}px'><div class='chart-cols'>{''.join(cols)}</div></div>"
