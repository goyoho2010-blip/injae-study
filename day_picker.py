"""날짜 고르기 위젯 — 주 선택·월 선택·날짜 칩.

Streamlit은 HTML 달력 칸의 클릭을 직접 받을 수 없어서, 달력 아래에 날짜 칩(pills)을 두고
칸을 누르면 그날 상세가 열리게 한다(휴대폰에서도 한 줄씩 접히지 않고 줄바꿈된다).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Iterable, Mapping

import clock
import plan_service as ps


def week_picker(state_key: str, current: date, key: str, back: int = 10, fwd: int = 18) -> date:
    """주 선택(셀렉트박스 하나) — 방학(~2027-02-28)까지 넉넉히."""
    import streamlit as st

    base = ps.week_start(clock.today()) or clock.today()
    options = [base + timedelta(days=7 * i) for i in range(-back, fwd + 1)]
    if current not in options:
        options = sorted(options + [current])
    labels = {d: ps.week_label(d) + (" · 이번 주" if d == base else "") for d in options}
    index = options.index(ps.week_start(current) or current)
    picked = st.selectbox("주 선택", options, index=index, format_func=lambda d: labels[d],
                          key=f"{key}_week_select")
    picked = ps.week_start(picked) or picked
    if picked != ps.week_start(current):
        st.session_state[state_key] = picked.isoformat()
        st.rerun()
    return picked


def month_picker(state_key: str, current: date, key: str, back: int = 6, fwd: int = 6) -> date:
    """월 선택(셀렉트박스) — 달력은 월 단위로 본다."""
    import streamlit as st

    base = ps.month_start(clock.today())
    options = [ps.add_months(base, i) for i in range(-back, fwd + 1)]
    current = ps.month_start(current) or base
    if current not in options:
        options = sorted(options + [current])
    labels = {d: ps.month_label(d) + (" · 이번 달" if d == base else "") for d in options}
    index = options.index(current)
    picked = st.selectbox("월 선택", options, index=index, format_func=lambda d: labels[d],
                          key=f"{key}_month_select")
    picked = ps.month_start(picked) or picked
    if picked != ps.month_start(current):
        st.session_state[state_key] = picked.isoformat()
        st.rerun()
    return picked


def _day_label(cell: Mapping) -> str:
    iso = str(cell.get("date") or "")
    weekday = cell.get("weekday") or ""
    if cell.get("closed"):
        return f"{int(iso[8:10])}일({weekday}) 휴관"
    if cell.get("count"):
        return f"{int(iso[8:10])}일({weekday}) {ps.minutes_label(cell.get('minutes'))}"
    return f"{int(iso[8:10])}일({weekday})"


def day_pills(cells: Iterable[Mapping], selected: str, key: str) -> str:
    """월간 달력의 날짜 칩. 누른 날짜를 돌려준다."""
    import streamlit as st

    rows = [c for c in cells or [] if c]
    options = [str(c.get("date")) for c in rows]
    if not options:
        return selected
    labels = {str(c.get("date")): _day_label(c) for c in rows}
    picked = st.pills("날짜 — 누르면 그날 상세가 열립니다", options,
                      selection_mode="single", default=selected if selected in options else None,
                      format_func=lambda d: labels.get(d, d), key=f"{key}_day_pills")
    return str(picked or selected)


def save_selection(state_key: str, picked: str) -> None:
    import streamlit as st

    if picked and st.session_state.get(state_key) != picked:
        st.session_state[state_key] = picked
        st.rerun()


def only_open_days(cells: Iterable[Mapping]) -> list[Mapping]:
    """휴관이 아닌 날만(추가 폼의 날짜 후보)."""
    return [c for c in cells or [] if c and not c.get("closed")]


def day_options(plan: Any, month: date) -> list[dict]:
    from planner import month_cells

    return [c for row in month_cells(plan, month.year, month.month) for c in row if c]
