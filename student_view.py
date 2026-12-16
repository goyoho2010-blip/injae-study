"""학생 화면 v3.4 — 탭 4개(오늘 시작과 마감 · 자기주도 학습플랜 작성 · 정규 시간표 · 교재 병).

학생은 자기 것만 본다: 모든 조회·저장은 세션의 student_id로만 한다(다른 학생 id는 만들지 않는다).
'오늘 시작과 마감'에서 완성된 학습플랜을 일단위/주단위로 보고, 오늘의 학습량(교재 병)은
앱을 열면 시작 전에도 목표량 그대로 보인다 — 시작을 눌러야 병이 열리는 식으로 접지 않는다.

v3.3 — 자기주도 학습플랜 작성 탭에 엑셀 양식 내려받기·올리기(weekly_excel).
"""

from __future__ import annotations

import json
from datetime import date, time, timedelta

import streamlit as st

import access_gate as gate
import bottle as btl
import bottles as bt
import calendar_kr
import clock
import day_picker
import plan_service as ps
import planner
import render_html as rh
import timetable as tt
import weekly as wk
import weekly_excel as wkex
from phone_utils import only_last4

WEEK_ANCHOR = "study_week_anchor"
PLAN_ANCHOR = "study_plan_anchor"
TT_WEEK_ANCHOR = "study_timetable_week_anchor"
MONTH_ANCHOR = "study_month_anchor"
SELECTED_DAY = "study_selected_day"
PREV_LEVELS = "study_prev_levels"
START_MODAL = "study_start_modal"
CLOSE_MODAL = "study_close_modal"
TABS = ["오늘 시작과 마감", "자기주도 학습플랜 작성", "정규 시간표", "교재 병"]
PLAN_VIEW = "study_plan_view"
VIEW_DAY = "일단위"
VIEW_WEEK = "주단위"
EDITOR_GEN = "study_editor_gen"


# ── 공통 ─────────────────────────────────────────────────────────────
def _to_time(text: str, fallback: str = "09:00") -> time:
    minutes = ps.parse_time(text, ps.parse_time(fallback))
    return time(hour=minutes // 60, minute=minutes % 60)


def _from_time(value: time | None, fallback: str = "09:00") -> str:
    if not isinstance(value, time):
        return fallback
    return f"{value.hour:02d}:{value.minute:02d}"


def _week(store, student: dict, anchor_key: str = WEEK_ANCHOR) -> date:
    today = clock.today()
    anchor = st.session_state.get(anchor_key)
    return ps.week_start(anchor or today) or ps.week_start(today) or today


def _month(store, student: dict) -> date:
    anchor = st.session_state.get(MONTH_ANCHOR)
    return ps.month_start(anchor or clock.today()) or ps.month_start(clock.today())


def _save(store, student: dict, day: date, plan: dict) -> None:
    store.save_plan(student["id"], ps.week_start(day), plan)


def _bottles(store, student: dict, settings: dict, today: date) -> list[dict]:
    rows = store.list_bottles(student["id"])
    return bt.decorate(rows, today, settings, closed=calendar_kr.is_closed)


def _habit_cards(store, student: dict, today: date) -> None:
    """오늘 화면 상단 — 🔥 연속 정시 스트릭 + 📝 어제 남긴 복습 메모."""
    sessions = store.list_sessions(student["id"], today - timedelta(days=120), today)
    info = bt.streak(sessions, today, closed=calendar_kr.is_closed)
    memo = bt.review_memo(sessions, today, closed=calendar_kr.is_closed)
    st.markdown(rh.habit_row_html(info, memo), unsafe_allow_html=True)


def _trophy_shelf(rows: list[dict], key_note: str = "") -> None:
    """🏆 완독 트로피 선반 — 잔량 0이 된 교재를 진행 중 목록 대신 보관해 보여 준다."""
    shelf = bt.trophies(rows)
    st.markdown("<div class='section-title'>🏆 완독 트로피 선반</div>", unsafe_allow_html=True)
    if key_note:
        st.caption(key_note)
    st.markdown(btl.trophy_shelf_html(_bottle_items(shelf)), unsafe_allow_html=True)


def _bottle_items(rows: list[dict]) -> list[dict]:
    return [{
        "id": b["id"], "label": ps.SUBJECT_LABELS.get(b["subject"], b["subject"]),
        "textbook": b["textbook"], "remaining": b["remaining"], "total": b["total"],
        "deducted": b.get("deducted", 0), "unit": b["unit"], "level": b["level"],
        "color": ps.SUBJECT_COLORS.get(b["subject"], "#4f83ff"), "status": b["status"],
        "completed_at": b.get("completed_at", ""),
    } for b in rows]


def _merged_month_plan(store, student: dict, month: date) -> dict:
    """월간 달력용 — 그 달이 걸친 주들의 30분 플랜을 합친다."""
    first = month
    last = ps.add_months(month, 1) - timedelta(days=1)
    weeks = []
    cursor = ps.week_start(first)
    while cursor and cursor <= last:
        weeks.append(cursor)
        cursor += timedelta(days=7)
    plans = store.get_plans_full(student["id"], weeks)
    merged = ps.default_plan()
    base = plans.get(weeks[0].isoformat()) if weeks else None
    if base:
        merged["timetable"] = base["timetable"]
    for plan in plans.values():
        merged["slots"].update(plan.get("slots") or {})
        if not merged["timetable"].get("fixed") and plan["timetable"].get("fixed"):
            merged["timetable"]["fixed"] = plan["timetable"]["fixed"]
    return merged


def _today_bits(info: dict) -> str:
    if info.get("closed"):
        return ""
    bits = []
    for block in info["blocks"]:
        mode = "duty" if block["mode"] == tt.MODE_DUTY else "opt"
        bits.append(f"<span class='pill pill-{tt.ACTIVITY_CLASS.get(block['activity'], 'off')}'>"
                    f"{ps.format_time(ps.parse_time(block['start']))}~"
                    f"{ps.format_time(ps.parse_time(block['end']))} {block['activity']}"
                    f"<span class='mode m-{mode}'>{block['mode']}</span></span>")
    return f"<div class='pills'>{''.join(bits)}</div>" if bits else ""


def _start_card(store, student: dict, settings: dict, session: dict | None, today: date) -> None:
    st.markdown("<div class='section-title'>하루 시작 / 마감</div>", unsafe_allow_html=True)
    now = clock.now()
    preview = bt.late_check(now, settings["start_time"])
    st.caption(f"기준 시작 {settings['start_time']} · 기준 마감 {settings['close_time']} · "
               f"지금 {ps.format_time(now.hour * 60 + now.minute)}")
    cols = st.columns([1.1, 1.1, 2.4])
    started = bool(session and session.get("started_at"))
    closed = bool(session and session.get("closed_at"))
    with cols[0]:
        if started:
            late_note = (f"{int(session.get('start_late_min') or 0)}분 지각"
                         if session.get("start_late") else "제시간")
            st.metric("오늘 시작", session["started_at"], delta=late_note,
                      delta_color="inverse" if session.get("start_late") else "normal")
        else:
            if st.button("▶ 학습 시작", key="today_start", type="primary", width="stretch"):
                moment = clock.now()
                notice = bt.start_notice(moment, settings)
                store.save_session(
                    student["id"], today, started_at=ps.format_time(moment.hour * 60 + moment.minute),
                    start_deadline=settings["start_time"], start_late=notice["late"],
                    start_late_min=notice["minutes"])
                st.session_state.pop(PREV_LEVELS, None)
                st.session_state[START_MODAL] = True
                st.rerun()
    with cols[1]:
        st.caption("마감은 아래 '오늘 마감 정산'에서 합니다.")
        if closed:
            st.caption(f"마감 {session['closed_at']}")
            if st.button("마감 다시 하기", key="today_reopen", width="stretch"):
                store.save_session(student["id"], today, closed_at="", close_late=False,
                                   close_late_min=0, close_pct=0)
                st.rerun()
    with cols[2]:
        if not started and preview["late"]:
            st.markdown(rh.status_banner_html(
                "지금 시작하면 지각으로 기록됩니다",
                f"기준 {preview['deadline']} · 지금 {preview['at']} · {preview['minutes']}분 늦음",
                "late"), unsafe_allow_html=True)
        for notice in bt.session_notices(session):
            st.markdown(rh.notice_html(notice), unsafe_allow_html=True)


# ── 오늘의 자기주도 학습 · 학습 시작/마감 팝업 ───────────────────────
def _closed_reason(plan: dict, today: date) -> str:
    info = tt.day_info(plan, today)
    return info["reason"] if info["closed"] else ""


def _plan_goal_bottles(plan: dict, today: date, logs: list[dict]) -> list[dict]:
    """오늘 계획의 교과·교재 병 — 목표량으로 가득 찬 병(마감 차감만큼 줄어든다)."""
    weekly_plan = plan["weekly"]
    links = weekly_plan.get("links") or {}
    items = []
    for goal in wk.day_goals(weekly_plan["cells"], ps.day_key(today)):
        bottle_id = str(links.get(goal["link"]) or "")
        done = sum(max(0, int(row.get("amount") or 0)) for row in logs or []
                   if bottle_id and str(row.get("bottle_id")) == bottle_id)
        total = max(1, int(goal["qty"]))
        done = min(done, total)
        remaining = max(0, total - done)
        items.append({
            "id": f"day-{goal['link']}", "label": ps.SUBJECT_LABELS.get(goal["subject"], ""),
            "textbook": goal["textbook"], "remaining": remaining, "total": total,
            "deducted": done, "unit": goal["unit"], "level": remaining / total,
            "color": ps.SUBJECT_COLORS.get(goal["subject"], "#4f83ff"),
            "status": {"kind": "done" if remaining == 0 else "ok",
                       "label": ("오늘 목표 달성" if remaining == 0
                                 else f"오늘 목표 {total}{goal['unit']}")},
            "completed_at": "", "days": goal["days"], "bottle_id": bottle_id,
            "link": goal["link"], "qty": total,
        })
    return items


def _plan_view_section(plan: dict, week: date, today: date) -> None:
    """완성된 자기주도 학습플랜 — [일단위 | 주단위]를 골라 바로 본다."""
    weekly_plan = plan["weekly"]
    confirmed = weekly_plan["status"] == wk.STATUS_CONFIRMED
    cells = weekly_plan["cells"]
    head = st.columns([1.6, 1.4])
    head[0].markdown("<div class='section-title'>자기주도 학습플랜</div>", unsafe_allow_html=True)
    with head[1]:
        st.radio("보기", [VIEW_DAY, VIEW_WEEK], horizontal=True, key=PLAN_VIEW,
                 label_visibility="collapsed")
    view = st.session_state.get(PLAN_VIEW) or VIEW_DAY
    reason = _closed_reason(plan, today)
    if view == VIEW_WEEK:
        st.markdown(rh.weekly_grid_html(cells, week, today, confirmed), unsafe_allow_html=True)
        st.caption("표가 넓으면 좌우로 넘겨 보세요. 노란 칸(VOCA·점심·저녁·인재관)은 고정 일정입니다.")
    elif reason:
        st.caption(f"{reason} · 오늘은 인재관 수업·자습이 없어 오늘 계획이 없습니다. "
                   "위에서 [주단위]를 고르면 이번 주 표를 볼 수 있습니다.")
    else:
        st.markdown(rh.today_plan_html(cells, ps.day_key(today), confirmed=confirmed),
                    unsafe_allow_html=True)
    if not confirmed:
        st.markdown(rh.status_banner_html(
            "이번 주 계획은 아직 확정 전입니다",
            "'자기주도 학습플랜 작성' 탭에서 표를 채우고 [주간 계획 확정]을 누르면 "
            "오늘의 교재 병이 목표량만큼 채워집니다", "info"), unsafe_allow_html=True)


def _bottles_section(store, student: dict, plan: dict, rows: list[dict],
                     session: dict | None, today: date) -> None:
    """오늘의 교재 병 — 시작 전에도 목표량 그대로 항상 보인다(마감 차감은 그대로 반영)."""
    st.markdown("<div class='section-title'>오늘의 학습량 — 교재 병</div>", unsafe_allow_html=True)
    goals = [g for g in wk.day_goals(plan["weekly"]["cells"], ps.day_key(today))
             if str((plan["weekly"].get("links") or {}).get(g["link"]) or "")]
    logs = store.list_bottle_logs(student["id"], today, today)
    items = _plan_goal_bottles(plan, today, logs) if goals else _bottle_items(bt.in_progress(rows))
    started = bool(session and session.get("started_at"))
    closed = bool(session and session.get("closed_at"))
    if goals:
        st.caption("오늘 계획한 목표량만큼 가득 찬 병입니다. 시작 전에도 그대로 보이고, "
                   "마감에서 셀프 확인한 만큼 줄어듭니다.")
    elif rows:
        st.caption("등록한 교재 병입니다 — '자기주도 학습플랜 작성'에서 오늘 계획을 세우고 확정하면 "
                   "오늘 목표량만큼 채워진 병으로 바뀝니다.")
    if items:
        st.markdown(btl.bottles_html(items, None), unsafe_allow_html=True)
        if closed:
            st.caption("오늘 마감을 마쳤습니다 — 셀프 확인한 만큼 차감된 병입니다.")
        elif started:
            st.caption("학습 중입니다 — 마감에서 오늘 한 만큼 확인하면 병이 그만큼 줄어듭니다.")
        else:
            st.caption("오늘 시작 전에도 병은 목표량 그대로 보입니다. [▶ 학습 시작]을 누르면 "
                       "시작 시각이 기록됩니다.")
    elif not rows:
        st.info("아직 교재 병이 없습니다. '교재 병' 탭에서 교재와 총 목표 분량을 등록하세요.")
    active = bt.in_progress(rows)
    for warning in bt.warnings(active):
        st.warning(warning["status"]["message"])
    if rows:
        _trophy_shelf(rows, "잔량이 0이 된 교재는 진행 중 목록 대신 이 선반에 영구 보관됩니다.")
    if active:
        _pause_controls(store, student, active)


@st.dialog("학습 시작 확인", width="large")
def _start_dialog(session: dict, plan: dict, today: date) -> None:
    """[학습 시작] 직후 팝업 — 지금 시각·정시/지각·오늘 계획 요약."""
    st.markdown(_start_popup_html(session, plan, today), unsafe_allow_html=True)
    if st.button("확인 — 학습 시작", type="primary", width="stretch", key="start_modal_ok"):
        st.session_state.pop(START_MODAL, None)
        st.rerun()


def _start_popup_html(session: dict, plan: dict, today: date) -> str:
    moment = clock.now()
    weekly_plan = plan["weekly"]
    goals = wk.day_goals(weekly_plan["cells"], ps.day_key(today))
    head = (f"<div class='dlg-time'>지금 <b>{ps.format_time(moment.hour * 60 + moment.minute)}</b>"
            f" · {today.month}월 {today.day}일 ({ps.day_label(today)}요일)</div>")
    notices = "".join(rh.notice_html(n) for n in bt.session_notices(session))
    table = rh.today_plan_html(weekly_plan["cells"], ps.day_key(today),
                               closed_reason=_closed_reason(plan, today),
                               confirmed=weekly_plan["status"] == wk.STATUS_CONFIRMED)
    if goals:
        goal_text = " · ".join(f"{ps.SUBJECT_LABELS.get(g['subject'], '')} {g['textbook']} "
                               f"{g['qty']}{g['unit']}" for g in goals)
        tail = f"<div class='hint'>오늘 목표 — {btl.esc(goal_text)}</div>"
    else:
        tail = ("<div class='hint'>오늘 계획에 목표량이 적힌 교재가 없습니다 — "
                "'자기주도 학습플랜 작성'에서 먼저 채워 보세요.</div>")
    return (head + notices + table + tail
            + "<div class='dlg-note'>마감 때 오늘 한 만큼 적으면 교과 병에서 차감 정산됩니다.</div>")


@st.dialog("학습 마감 완료", width="large")
def _close_dialog(summary: dict) -> None:
    """[학습 마감] 뒤 팝업 — 마감 시각·지각·차감 정산을 한 번 더 보여 준다."""
    st.markdown(_close_popup_html(summary), unsafe_allow_html=True)
    if st.button("확인", type="primary", width="stretch", key="close_modal_ok"):
        st.session_state.pop(CLOSE_MODAL, None)
        st.rerun()


def _close_popup_html(summary: dict) -> str:
    head = rh.notice_html(summary["notice"])
    body = (f"<div class='dlg-time'>완성도 <b>{summary['pct']}%</b> · 차감 <b>{summary['count']}건</b>"
            f" · 합계 <b>{summary['total']}</b></div>")
    rows = ""
    if summary.get("rows"):
        rows = "<div class='hint'>" + " · ".join(
            f"{btl.esc(name)} −{amount}" for name, amount in summary["rows"]) + "</div>"
    memo = (rh.status_banner_html("📝 내일 볼 1줄 메모", summary["memo"], "info")
            if summary.get("memo") else "")
    tail = "<div class='dlg-note'>잔량이 0이 된 교재는 🏆 트로피 선반으로 옮겨갑니다.</div>"
    return head + body + rows + memo + tail


def _open_popup(dialog_fn, html: str, flag: str, key: str, title: str, *args) -> None:
    """팝업을 띄운다 — 대화상자를 못 여는 환경(시험 도구 등)은 같은 내용을 카드로 보여 준다."""
    try:
        dialog_fn(*args)
        return
    except Exception:  # noqa: BLE001 - 이미 다른 대화상자가 열린 경우·시험 도구
        pass
    st.markdown(f"<div class='popup-card'><div class='popup-h'>{btl.esc(title)}</div>{html}</div>",
                unsafe_allow_html=True)
    st.caption("확인을 누르면 팝업이 닫힙니다.")
    if st.button("확인 — 닫기", type="primary", width="stretch", key=key):
        st.session_state.pop(flag, None)
        st.rerun()


def _today_plan_card(store, student: dict, plan: dict, today: date) -> None:
    st.markdown("<div class='section-title'>오늘 30분 플랜</div>", unsafe_allow_html=True)
    st.markdown(rh.day_slots_html(plan, today), unsafe_allow_html=True)
    info = tt.day_info(plan, today)
    if info["closed"]:
        return
    labels = planner.boundary_labels(today)
    if not labels:
        return
    with st.expander("오늘 30분 블록 추가 / 삭제"):
        with st.form("today_slot_add"):
            c1, c2 = st.columns(2)
            start = c1.selectbox("시작", labels[:-1], key="today_slot_start")
            end = c2.selectbox("종료", labels[1:], index=len(labels) - 2, key="today_slot_end")
            subject = st.selectbox("과목", ps.SUBJECT_IDS,
                                   format_func=lambda s: ps.SUBJECT_LABELS[s], key="today_slot_subject")
            c3, c4 = st.columns(2)
            textbook = c3.text_input("교재", key="today_slot_book", placeholder="예: 마플 수1")
            goal = c4.text_input("목표 분량", key="today_slot_goal", placeholder="예: 1회 · 40문항")
            added = st.form_submit_button("30분 플랜에 추가", type="primary", width="stretch")
        if added:
            try:
                week_plan = store.get_plan_full(student["id"], ps.week_start(today))
                week_plan = planner.add_block(week_plan, today, start, end, subject, textbook, goal)
                _save(store, student, today, week_plan)
                _flash(f"{start}~{end} {ps.SUBJECT_LABELS[subject]} 블록을 넣었습니다.")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
        _slot_delete(store, student, plan, today, key="today")


def _slot_delete(store, student: dict, plan: dict, day: date, key: str) -> None:
    blocks = planner.day_blocks(plan, day)
    if not blocks:
        return
    labels = {i: f"{b['start']}~{b['end']} {ps.SUBJECT_LABELS.get(b['subject'], b['subject'])}"
                 f"{(' · ' + b['textbook']) if b['textbook'] else ''}"
              for i, b in enumerate(blocks)}
    pick = st.selectbox("지울 블록", list(labels), format_func=lambda i: labels[i], key=f"{key}_del_pick")
    if st.button("블록 삭제", key=f"{key}_del", width="stretch"):
        week_plan = store.get_plan_full(student["id"], ps.week_start(day))
        week_plan = planner.remove_block(week_plan, day, int(pick))
        _save(store, student, day, week_plan)
        st.rerun()


def _close_checklist(plan: dict, today: date) -> list[dict]:
    """마감 셀프 확인 목록 — 오늘 목표 중 교재 병에 연결된 것만."""
    links = plan["weekly"].get("links") or {}
    out = []
    for goal in wk.day_goals(plan["weekly"]["cells"], ps.day_key(today)):
        bottle_id = str(links.get(goal["link"]) or "")
        if bottle_id:
            out.append({**goal, "bottle_id": bottle_id})
    return out


def _close_card(store, student: dict, rows: list[dict], settings: dict, session: dict | None,
                today: date, plan: dict | None = None) -> None:
    st.markdown("<div class='section-title'>오늘 마감 정산 — 셀프 확인</div>", unsafe_allow_html=True)
    closed = bool(session and session.get("closed_at"))
    if closed:
        today_logs = store.list_bottle_logs(student["id"], today, today)
        pct = session.get("close_pct") or 0
        st.markdown(rh.status_banner_html(
            "오늘 마감을 마쳤습니다", f"마감 {session['closed_at']} · 완성도 {pct}% · "
            f"차감 {len(today_logs)}건 · 합계 {sum(r['amount'] for r in today_logs)}", "ok"),
            unsafe_allow_html=True)
        if session.get("close_memo"):
            st.markdown(rh.status_banner_html("📝 내일 바로 볼 1줄 메모", session["close_memo"],
                                              "info"), unsafe_allow_html=True)
        if today_logs:
            by_id = {b["id"]: b for b in store.list_bottles(student["id"], include_archived=True)}
            st.markdown(rh.deduction_history_html(today_logs, by_id), unsafe_allow_html=True)
        return
    goals = _close_checklist(plan, today) if plan else []
    if not goals and not rows:
        st.info("등록한 교재 병이 없습니다. '교재 병' 탭에서 교재를 먼저 등록해 주세요.")
        return
    if not goals and not bt.in_progress(rows):
        st.caption("진행 중인 교재 병이 없습니다(모두 완독). 오늘은 차감 없이 마감과 1줄 메모만 남길 수 있습니다.")
    if goals:
        st.caption("오늘 목표를 하나씩 확인하세요. 체크하면 목표량만큼, 체크를 풀고 적으면 "
                   "적은 만큼 그 교재 병에서 줄어듭니다.")
    else:
        st.caption("오늘 공부한 교재의 진행량을 적고 마감하세요. 적은 만큼 그 교재 병에서 차감됩니다."
                   " ('자기주도 학습플랜 작성'에서 오늘 계획을 확정하면 목표 체크로 마감할 수 있습니다.)")
    checked: list[tuple[str, int, str]] = []          # (교재 병 id, 차감량, 교재 이름)
    if goals:
        for goal in goals:
            done = st.checkbox(f"{ps.SUBJECT_LABELS.get(goal['subject'], '')} · "
                               f"{goal['textbook']} — 오늘 목표 "
                               f"{goal['qty']}{goal['unit']}", value=False,
                               key=f"close_chk_{goal['link']}")
            partial = st.number_input(
                f"{goal['textbook']} — 목표만큼 못 했으면 실제 한 양",
                min_value=0, max_value=max(1, int(goal["qty"])), value=0, step=1,
                key=f"close_qty_{goal['link']}",
                help="위 칸을 체크하면 목표량 그대로 차감됩니다. 체크를 풀고 여기에 적으면 적은 만큼만 차감됩니다.")
            amount = int(goal["qty"]) if done else int(partial or 0)
            if amount > 0:
                checked.append((str(goal["bottle_id"]), amount, str(goal["textbook"])))
    else:
        for b in rows:
            if b["remaining"] <= 0:
                continue
            label = (f"{ps.SUBJECT_LABELS.get(b['subject'], b['subject'])} · {b['textbook']} "
                     f"({b['unit']}) — 남은 {b['remaining']}")
            amount = st.number_input(
                label, min_value=0, max_value=max(1, int(b["remaining"])), value=0, step=1,
                key=f"close_amt_{b['id']}")
            if amount and int(amount) > 0:
                checked.append((str(b["id"]), int(amount), str(b["textbook"])))
    with st.form("close_day_form"):
        pct = st.slider("오늘 목표 완성도 (%)", min_value=0, max_value=100, value=80, step=5,
                        key="close_pct_slider")
        memo = st.text_input(
            "오늘 가장 막힌 부분 / 내일 바로 볼 1줄 메모 (선택)", key="close_memo", max_chars=120,
            placeholder="예: 수1 지수법칙 계산 실수 — 내일 예제 3번부터")
        st.caption("적은 메모는 내일(다음 학습일) 오늘 화면 맨 위 '복습 메모' 카드로 뜨고, "
                   "원장님·강사 조회에도 남습니다. 잔량이 0이 된 교재는 🏆 트로피 선반으로 옮겨갑니다.")
        submitted = st.form_submit_button("■ 오늘 마감하고 차감 정산", type="primary",
                                          width="stretch")
    if submitted:
        now = clock.now()
        notice = bt.close_notice(now, settings)
        count = 0
        deducted: list[tuple[str, int]] = []
        names = {goal_bottle: name for goal_bottle, _, name in checked}
        totals: dict[str, int] = {}
        for bottle_id, amount, _ in checked:
            totals[bottle_id] = totals.get(bottle_id, 0) + int(amount)
        for bottle_id, amount in totals.items():
            store.add_bottle_log(student["id"], bottle_id, today, amount, "마감 정산")
            count += 1
            deducted.append((names.get(bottle_id) or "교재", int(amount)))
        store.save_session(
            student["id"], today,
            closed_at=ps.format_time(now.hour * 60 + now.minute),
            close_deadline=settings["close_time"], close_late=notice["late"],
            close_late_min=notice["minutes"], close_pct=int(pct),
            close_memo=str(memo or "").strip())
        st.session_state.pop(PREV_LEVELS, None)
        st.session_state[CLOSE_MODAL] = {
            "notice": notice, "pct": int(pct), "count": count,
            "total": sum(amount for _, amount in deducted), "rows": deducted,
            "memo": str(memo or "").strip()}
        if count:
            _flash(f"{count}개 교재 병에서 차감 정산했습니다.")
        elif str(memo or "").strip():
            _flash("마감과 1줄 메모를 저장했습니다.")
        st.rerun()


def _pause_controls(store, student: dict, rows: list[dict]) -> None:
    rows = [b for b in rows if b["status"]["kind"] != "done"]
    if not rows:
        return
    st.markdown("<div class='section-title'>⏸️ 교재 보류 (2~5일)</div>", unsafe_allow_html=True)
    st.caption("보류한 동안은 미실행 경고에서 빠지고 '보류 중 (D-N)'으로 표시됩니다.")
    for b in rows:
        status = b["status"]
        cols = st.columns([3.2, 1.1, 1.1, 1.1])
        cols[0].markdown(
            f"<div style='padding-top:6px;font-size:12px;color:#334155'>"
            f"<b>{b['textbook']}</b> · 남은 {b['remaining']} {b['unit']} · "
            f"<span style='color:#b45309;font-weight:800'>{status['label']}</span></div>",
            unsafe_allow_html=True)
        days = cols[1].selectbox("보류 기간", [2, 3, 4, 5], index=1,
                                 format_func=lambda v: f"{v}일", key=f"pause_days_{b['id']}",
                                 label_visibility="collapsed")
        if cols[2].button("⏸️ 보류", key=f"pause_{b['id']}", width="stretch"):
            until = bt.pause_until(clock.today(), days)
            store.pause_bottle(b["id"], until)
            _flash(f"{b['textbook']}을 {days}일 보류했습니다(→ {until.isoformat()}까지).")
            st.rerun()
        if status["kind"] == "paused":
            if cols[3].button("보류 해제", key=f"unpause_{b['id']}", width="stretch"):
                store.clear_pause(b["id"])
                st.rerun()
        else:
            cols[3].caption("")


def _flash(message: str, kind: str = "success") -> None:
    """다음 화면을 그릴 때 한 번 보여 줄 안내(리런 뒤에도 남는다)."""
    st.session_state["study_flash"] = (kind, message)


def _show_flash() -> None:
    item = st.session_state.pop("study_flash", None)
    if not item:
        return
    kind, message = item
    getattr(st, kind, st.info)(message)


# ── 탭 ───────────────────────────────────────────────────────────────
def _tab_today(store, student: dict, settings: dict, today: date) -> None:
    plan = store.get_plan_full(student["id"], ps.week_start(today))
    session = store.get_session(student["id"], today)
    info = tt.day_info(plan, today)

    if info["holiday"]:
        st.markdown(rh.status_banner_html(
            "오늘은 휴관입니다", f"{info['reason']} · 인재관 수업·자습이 없습니다", "late"),
            unsafe_allow_html=True)
    elif info["off"]:
        st.markdown(rh.status_banner_html("오늘은 일요일 휴무입니다", "다음 주 계획을 세워 두세요", "info"),
                    unsafe_allow_html=True)
    st.markdown(_today_bits(info), unsafe_allow_html=True)

    _habit_cards(store, student, today)

    _start_card(store, student, settings, session, today)

    if st.session_state.get(START_MODAL):
        _open_popup(_start_dialog, _start_popup_html(session, plan, today), START_MODAL,
                    "start_popup_ok", "▶ 학습 시작 확인", session, plan, today)

    _plan_view_section(plan, ps.week_start(today) or today, today)

    rows = _bottles(store, student, settings, today)
    active = bt.in_progress(rows)
    _bottles_section(store, student, plan, rows, session, today)

    with st.expander("오늘 중간 차감 (마감 전에도 기록)"):
        if not active:
            st.caption("진행 중인 교재 병이 없습니다.")
        else:
            labels = {b["id"]: f"{b['textbook']} · 남은 {b['remaining']} {b['unit']}" for b in active}
            pick = st.selectbox("교재", list(labels), format_func=lambda i: labels[i],
                                key="mid_pick")
            qty = st.number_input("차감량", min_value=1,
                                  max_value=max(1, int(next(b["remaining"] for b in active
                                                            if b["id"] == pick))),
                                  value=1, step=1, key="mid_qty")
            if st.button("중간 차감 기록", key="mid_deduct", width="stretch"):
                try:
                    store.add_bottle_log(student["id"], pick, today, qty, "중간 차감")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

    with st.expander("30분 블록(예전 방식) 보기·고치기"):
        _today_plan_card(store, student, plan, today)

    _close_card(store, student, rows, settings, session, today, plan)

    close_summary = st.session_state.get(CLOSE_MODAL)
    if close_summary:
        _open_popup(_close_dialog, _close_popup_html(close_summary), CLOSE_MODAL,
                    "close_popup_ok", "■ 학습 마감 완료", close_summary)

    with st.expander("기준 시각 설정 (시작·마감)"):
        st.caption("하루 시작/마감 지각을 판정하는 기준 시각입니다. 원장님과 상의해 정하세요.")
        with st.form("routine_settings"):
            c1, c2 = st.columns(2)
            start = c1.time_input("기준 시작", value=_to_time(settings["start_time"], "09:00"),
                                  key="set_start")
            close = c2.time_input("기준 마감", value=_to_time(settings["close_time"], "22:50"),
                                  key="set_close")
            saved = st.form_submit_button("기준 시각 저장", width="stretch")
        if saved:
            store.save_settings(student["id"], {"start_time": _from_time(start, "09:00"),
                                                "close_time": _from_time(close, "22:50")})
            _flash("기준 시각을 저장했습니다.")
            st.rerun()

    with st.expander("앱 안내 / 나가기"):
        st.caption("· 오늘의 교재 병은 앱을 열면 시작 전에도 목표량 그대로 보입니다. 기준보다 늦게 시작하면 지각으로 기록됩니다.")
        st.caption("· 자기주도 학습플랜은 [일단위·주단위]를 골라 볼 수 있고, '자기주도 학습플랜 작성' 탭에서 고칩니다.")
        st.caption("· 마감에서 셀프 확인(체크)한 만큼 교재 병이 줄어듭니다. 잔량 0이 되면 🏆 트로피 선반으로 갑니다.")
        st.caption("· 마감할 때 '내일 바로 볼 1줄 메모'를 남기면 다음 학습일 오늘 화면 맨 위에 복습 카드로 뜹니다.")
        st.caption("· 휴관일·일요일을 뺀 학습일에 정시 시작·정시 마감을 이어가면 🔥 연속 정시 일수가 올라갑니다.")
        st.caption("· 원장님은 내 기록을 보기만 합니다(수정·승인 없음).")
        if student.get("phone4"):
            st.caption(f"본인확인: 휴대폰 뒤 {only_last4(student['phone4'])}")
        if st.button("나가기(로그아웃)", key="student_logout"):
            gate.logout()
            st.rerun()


# ── 예전 화면(주간 30분 플랜·월간 플래너) ─────────────────────────────
# v3.1에서 위 탭 4개로 합치면서 탭에서는 빠졌다. 지난 자료(30분 블록·월간)는 그대로
# 읽고 고칠 수 있게 함수를 남겨 두었다.
def _tab_week(store, student: dict, today: date) -> None:
    week = day_picker.week_picker(WEEK_ANCHOR, _week(store, student), key="student_week")
    plan = store.get_plan_full(student["id"], week)
    summary = planner.week_summary(plan, week)

    st.markdown(f"<div class='section-title'>{ps.week_label(week)} 주간 30분 플랜</div>",
                unsafe_allow_html=True)
    st.caption("자율학습 시간을 30분 칸으로 나눠 과목·교재·목표 분량을 적습니다.")
    st.caption("시작~종료는 30분 단위로 고르고, 여러 칸을 붙여 09:00~10:30처럼 한 블록으로 묶을 수 있습니다.")
    m = st.columns(4)
    m[0].metric("계획한 시간", ps.minutes_label(summary["total_minutes"]))
    m[1].metric("계획한 날", f"{summary['planned_days']}/7일")
    m[2].metric("휴관·휴무일", f"{summary['closed_days']}일")
    m[3].metric("자습 가능", ps.minutes_label(sum(d["self_study_minutes"] for d in summary["days"])))

    st.markdown(rh.week_slots_html(plan, week, today), unsafe_allow_html=True)

    copy_col, _ = st.columns([1.4, 2])
    if copy_col.button("지난주 30분 플랜 그대로 복사", key="copy_slots", width="stretch"):
        source = store.get_plan_full(student["id"], week - timedelta(days=7))
        merged = ps.normalize_plan(plan)
        merged["slots"].update(source.get("slots") or {})
        copied = planner.copy_week(merged, week - timedelta(days=7), week)
        copied["slots"] = {k: v for k, v in copied["slots"].items()
                           if not ps.date_key(k) < ps.date_key(week)}
        if not (source.get("slots") or {}):
            st.warning("지난주에 저장된 30분 플랜이 없습니다.")
        else:
            store.save_plan(student["id"], week, copied)
            _flash("지난주 30분 플랜을 이번 주로 복사했습니다.")
            st.rerun()

    st.markdown("<div class='section-title'>블록 추가</div>", unsafe_allow_html=True)
    day_index = st.selectbox("요일", list(range(7)),
                             format_func=lambda i: f"{ps.DAY_LABELS[i]}요일 "
                             f"({(week + timedelta(days=i)).month}/{(week + timedelta(days=i)).day})",
                             index=today.weekday(), key=f"week_slot_day_{ps.date_key(week)}")
    day = week + timedelta(days=int(day_index))
    _slot_add_form(store, student, plan, day, key=f"week_{ps.date_key(day)}")
    _slot_delete(store, student, plan, day, key=f"weekdel_{ps.date_key(day)}")

    owned = [s for s in ps.SUBJECT_IDS if summary["subjects"][s]]
    if owned:
        st.markdown("<div class='section-title'>과목별 계획 시간</div>", unsafe_allow_html=True)
        cols = st.columns(len(owned))
        for col, sid in zip(cols, owned):
            col.metric(ps.SUBJECT_LABELS[sid], ps.minutes_label(summary["subjects"][sid]))


def _slot_add_form(store, student: dict, plan: dict, day: date, key: str) -> None:
    labels = planner.boundary_labels(day)
    if not labels:
        st.info("이 날은 자율학습 시간이 없습니다(휴관·일요일).")
        return
    with st.form(f"{key}_slot_form"):
        c1, c2 = st.columns(2)
        start = c1.selectbox("시작", labels[:-1], key=f"{key}_start")
        end = c2.selectbox("종료", labels[1:], index=min(1, len(labels) - 2), key=f"{key}_end")
        c3, c4, c5 = st.columns([1, 1.2, 1.2])
        subject = c3.selectbox("과목", ps.SUBJECT_IDS,
                               format_func=lambda s: ps.SUBJECT_LABELS[s], key=f"{key}_subject")
        textbook = c4.text_input("교재", key=f"{key}_book", placeholder="예: 마플 수1")
        goal = c5.text_input("목표 분량", key=f"{key}_goal", placeholder="예: 1회 · 40문항")
        added = st.form_submit_button("30분 플랜에 추가", type="primary", width="stretch")
    if added:
        try:
            week_plan = store.get_plan_full(student["id"], ps.week_start(day))
            week_plan = planner.add_block(week_plan, day, start, end, subject, textbook, goal)
            _save(store, student, day, week_plan)
            _flash(f"{start}~{end} {ps.SUBJECT_LABELS[subject]} 블록을 넣었습니다.")
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))


# ── 주간 학습플랜(엑셀형) ────────────────────────────────────────────
def _save_weekly_cells(store, student: dict, week: date, plan: dict, cells: dict,
                       status: str | None = None) -> None:
    """이번 주 plan의 weekly 칸만 바꿔 저장한다(상태·병 연결은 그대로)."""
    weekly_plan = dict(plan["weekly"])
    weekly_plan["cells"] = cells
    if status == wk.STATUS_DRAFT:
        weekly_plan["status"] = wk.STATUS_DRAFT
        weekly_plan["confirmed_at"] = ""
    plan["weekly"] = weekly_plan
    store.save_plan(student["id"], ps.week_start(week), plan)


def _editor_key(key_week: str) -> str:
    """표 편집기 위젯 키 — 저장할 때마다 새 키로 그려 저장된 칸에서 다시 시작한다."""
    return f"wk_editor_{key_week}_{int(st.session_state.get(EDITOR_GEN, 0))}"


def _fresh_editor() -> None:
    """편집기 상태를 버린다 — 다음 화면은 저장된 칸에서 다시 그리므로 빈칸이 남지 않는다."""
    st.session_state[EDITOR_GEN] = int(st.session_state.get(EDITOR_GEN, 0)) + 1


def _fill_cell(store, student: dict, week: date, plan: dict, cells: dict, day: str, row: str,
               subject: str, book: str, qty: int, unit: str) -> None:
    """고른 칸에 교재를 넣는다(추천 교재 버튼·직접 입력이 같이 쓴다)."""
    if wk.is_fixed(day, row):
        st.error(f"{ps.DAY_KEY_TO_LABEL[day]}요일 {wk.ROW_BY_KEY[row]['label']} 칸은 "
                 f"고정 칸({wk.fixed_note(day, row)})이라 바꿀 수 없습니다. 다른 칸을 골라 주세요.")
        return
    name = str(book or "").strip()
    if not name:
        st.error("교재를 고르거나 '교재 직접 입력'에 적어 주세요.")
        return
    parsed = wk.parse_text(name) or {}
    values = {"subject": parsed.get("subject") or subject,
              "textbook": parsed.get("textbook") or name,
              "qty": parsed.get("qty") or int(qty),
              "unit": parsed.get("unit") or unit}
    values["goal"] = parsed.get("goal") or f"{values['qty']}{values['unit']}"
    try:
        new_cells = wk.set_cell(cells, day, row, **values)
    except ValueError as exc:
        st.error(str(exc))
        return
    _save_weekly_cells(store, student, week, plan, new_cells)
    _fresh_editor()
    _flash(f"{ps.DAY_KEY_TO_LABEL[day]}요일 {wk.ROW_BY_KEY[row]['label']} 칸에 "
           f"{ps.SUBJECT_LABELS.get(values['subject'], '')} · {values['textbook']} · "
           f"{values['goal']}을 넣었습니다.")
    st.rerun()


def _weekly_cell_fill(store, student: dict, week: date, plan: dict, cells: dict,
                      key_week: str) -> None:
    """칸을 고르고 추천 교재 버튼을 누르면 그 칸에 바로 들어간다."""
    st.markdown("<div class='section-title'>📚 추천 교재로 칸 채우기</div>", unsafe_allow_html=True)
    st.caption("요일·시간을 고르고 추천 교재를 누르면 그 칸에 바로 들어갑니다. "
               "엑셀 표에서 직접 고쳐도 됩니다(위 표 편집).")
    c1, c2 = st.columns(2)
    day = c1.selectbox("요일", list(wk.DAY_KEYS),
                       format_func=lambda d: f"{ps.DAY_KEY_TO_LABEL[d]}요일",
                       key=f"fill_day_{key_week}")
    row = c2.selectbox("시간", list(wk.ROW_KEYS), index=1,
                       format_func=lambda r: wk.ROW_BY_KEY[r]["label"],
                       key=f"fill_row_{key_week}")
    current = (cells.get(day) or {}).get(row)
    if wk.is_fixed(day, row):
        st.markdown(rh.status_banner_html(
            "지금 고른 칸은 고정 칸입니다",
            f"{ps.DAY_KEY_TO_LABEL[day]}요일 {wk.ROW_BY_KEY[row]['label']} · {wk.fixed_note(day, row)}",
            "info"), unsafe_allow_html=True)
    else:
        st.caption(f"고른 칸 — {ps.DAY_KEY_TO_LABEL[day]}요일 {wk.ROW_BY_KEY[row]['label']} · "
                   f"지금: {wk.cell_text(current) or '비어 있음'}")
    subject = st.selectbox("과목", list(ps.SUBJECT_IDS),
                           format_func=lambda s: ps.SUBJECT_LABELS[s],
                           key=f"fill_subject_{key_week}")
    c3, c4 = st.columns(2)
    qty = c3.number_input("목표량", min_value=1, max_value=2000,
                          value=int(current.get("qty") or 30) if current else 30,
                          step=5, key=f"fill_qty_{key_week}")
    unit = c4.selectbox("단위", list(ps.UNITS),
                        index=(list(ps.UNITS).index(current.get("unit"))
                               if current and current.get("unit") in ps.UNITS else 0),
                        key=f"fill_unit_{key_week}")
    books = list(wk.books_for(subject))
    if books:
        st.caption("추천 교재 — 누르면 위에서 고른 칸에 바로 들어갑니다.")
        for start in range(0, len(books), 2):
            cols = st.columns(2)
            for offset, book in enumerate(books[start:start + 2]):
                if cols[offset].button(book, key=f"fill_book_{key_week}_{start + offset}",
                                       width="stretch", disabled=wk.is_fixed(day, row)):
                    _fill_cell(store, student, week, plan, cells, day, row, subject, book,
                               int(qty), unit)
    manual = st.text_input("교재 직접 입력 (추천 목록에 없을 때)", key=f"fill_manual_{key_week}",
                           placeholder="예: 마플 수능기출 30문항")
    c5, c6 = st.columns(2)
    if c5.button("이 칸에 넣기", key=f"fill_apply_{key_week}", type="primary", width="stretch",
                 disabled=wk.is_fixed(day, row)):
        _fill_cell(store, student, week, plan, cells, day, row, subject, manual, int(qty), unit)
    if c6.button("이 칸 비우기", key=f"fill_clear_{key_week}", width="stretch",
                 disabled=wk.is_fixed(day, row)):
        try:
            new_cells = wk.clear_cell(cells, day, row)
        except ValueError as exc:
            st.error(str(exc))
        else:
            _save_weekly_cells(store, student, week, plan, new_cells)
            _fresh_editor()
            _flash(f"{ps.DAY_KEY_TO_LABEL[day]}요일 {wk.ROW_BY_KEY[row]['label']} 칸을 비웠습니다.")
            st.rerun()


def _download_excel(label: str, data: bytes, file_name: str, key: str) -> None:
    """엑셀 내려받기 버튼 — `width`를 모르는 예전 Streamlit에서도 그대로 뜨게."""
    try:
        st.download_button(label, data=data, file_name=file_name, mime=wkex.MIME_XLSX,
                           key=key, width="stretch")
    except TypeError:      # 아주 예전 판 — 폭 지정 없이
        st.download_button(label, data=data, file_name=file_name, mime=wkex.MIME_XLSX, key=key)


def _weekly_excel_bytes(cells: dict, week: date) -> bytes:
    """양식 바이트 — 같은 계획·같은 주면 한 번만 만든다(다운로드 버튼이 매번 다시 그리지 않게)."""
    payload = json.dumps(cells, ensure_ascii=False, sort_keys=True) if wk.has_custom(cells) else ""
    return _cached_excel(payload, ps.date_key(week))


@st.cache_data(show_spinner=False, max_entries=16)
def _cached_excel(payload: str, week_key: str) -> bytes:
    cells = json.loads(payload) if payload else None
    return wkex.template_bytes(cells, week_key or None)


def _weekly_excel_section(store, student: dict, week: date, plan: dict, cells: dict,
                          key_week: str) -> None:
    """엑셀 양식 내려받기 · 올린 파일 미리보기 · 현재 주에 적용."""
    st.markdown("<div class='section-title'>📥 학습플랜 엑셀 — 양식 받아 작성하고 올리기</div>",
                unsafe_allow_html=True)
    st.caption("엑셀 양식(안내문·주의사항·참고 교재목록·샘플 시간표가 함께 들어 있습니다)에 계획을 적어 올리면 "
               "이 화면의 표에 그대로 들어갑니다. 고정 칸과 교과 병·학습 마감은 그대로 이어집니다.")
    gen = int(st.session_state.get(EDITOR_GEN, 0))
    has_plan = wk.has_custom(cells)
    _download_excel("📥 학습플랜 엑셀 양식 다운로드", _weekly_excel_bytes(cells, week),
                    wkex.file_name(week), f"wk_xlsx_dl_{key_week}_{gen}")
    st.caption("지금 작성해 둔 계획이 채워진 채로 내려갑니다." if has_plan else
               "아직 쓴 계획이 없어 샘플 계획이 채워진 양식으로 내려갑니다 — 내 계획으로 고쳐서 올리세요.")

    upload = st.file_uploader("작성한 학습플랜 엑셀(.xlsx) 올리기", type=["xlsx"],
                              key=f"wk_xlsx_up_{key_week}_{gen}")
    if upload is None:
        st.caption("올리면 표 미리보기와 무엇이 바뀌는지를 먼저 보여 드립니다. "
                   "[이 플랜을 적용하기]를 눌러야 저장됩니다.")
        return

    parsed = wkex.parse_plan_workbook(upload.getvalue())
    for error in parsed["errors"]:
        st.error(error)
    if parsed["errors"]:
        st.caption("양식을 그대로 쓰면 이 문제가 생기지 않습니다. '📥 학습플랜 엑셀 양식 다운로드'로 다시 받아 작성해 주세요.")
        return
    for notice in parsed["notices"]:
        st.warning(notice)

    new_cells = parsed["cells"] or wk.default_cells()
    summary = parsed.get("summary") or wk.summary(new_cells)
    m = st.columns(3)
    m[0].metric("읽은 학습 칸", f"{parsed['count']}개")
    m[1].metric("주간 학습 시간", ps.minutes_label(summary.get("minutes", 0)))
    m[2].metric("과목", f"{sum(1 for v in (summary.get('per_subject') or {}).values() if v)}개")

    st.markdown("<div class='section-title'>올린 엑셀 미리보기</div>", unsafe_allow_html=True)
    st.dataframe(wk.editor_frame(new_cells), width="stretch")

    target = week
    file_week = parsed.get("week_start")
    if file_week and ps.week_start(file_week) != ps.week_start(week):
        st.markdown(rh.status_banner_html(
            "엑셀에 적힌 주와 지금 화면의 주가 다릅니다",
            f"엑셀: {ps.week_label(file_week)} · 지금 화면: {ps.week_label(week)} 주", "info"),
            unsafe_allow_html=True)
        if st.checkbox(f"엑셀에 적힌 주({ps.week_label(file_week)})에 반영합니다",
                       value=False, key=f"wk_xlsx_week_{key_week}_{gen}"):
            target = ps.week_start(file_week)

    diff = wkex.diff_cells(cells, new_cells)
    st.markdown(f"<div class='hint'>지금 화면의 계획과 견주면 — <b>{wkex.diff_text(diff)}</b></div>",
                unsafe_allow_html=True)
    if diff["changed_keys"]:
        st.caption("고치는 칸: " + ", ".join(diff["changed_keys"][:8])
                   + (" 외" if len(diff["changed_keys"]) > 8 else ""))
    if diff["removed_keys"]:
        st.caption("지우는 칸: " + ", ".join(diff["removed_keys"][:8])
                   + (" 외" if len(diff["removed_keys"]) > 8 else ""))

    if st.button(f"✅ 이 플랜을 {ps.week_label(target)} 주에 적용하기", type="primary",
                 key=f"wk_xlsx_apply_{key_week}_{gen}", width="stretch"):
        same_week = ps.week_start(target) == ps.week_start(week)
        target_plan = plan if same_week else store.get_plan_full(student["id"], target)
        target_cells = target_plan["weekly"]["cells"]
        was_confirmed = target_plan["weekly"]["status"] == wk.STATUS_CONFIRMED
        applied = diff if same_week else wkex.diff_cells(target_cells, new_cells)
        _save_weekly_cells(store, student, target, target_plan, new_cells,
                           status=wk.STATUS_DRAFT if was_confirmed else None)
        _fresh_editor()
        message = f"{ps.week_label(target)} 주에 엑셀 계획을 적용했습니다 — {wkex.diff_text(applied)}."
        if was_confirmed:
            message += " 확정이 풀렸습니다. 표를 확인한 뒤 [주간 계획 확정]을 다시 눌러 주세요."
        else:
            message += " 표를 확인하고 [주간 계획 확정]을 누르면 교과 병이 열립니다."
        _flash(message)
        st.rerun()


def _weekly_grid_edit(store, student: dict, week: date, plan: dict, cells: dict,
                      key_week: str) -> None:
    """엑셀처럼 표에서 직접 고치기 — 저장하면 완성 표에 바로 반영된다."""
    st.markdown("<div class='section-title'>✏️ 표에서 직접 고치기 (엑셀처럼 입력)</div>",
                unsafe_allow_html=True)
    st.caption("'과목 · 교재 · 목표량' 순서로 적으세요. 예: `수학 · 마플수능기출 · 30문항`. "
               "빈칸으로 지우면 그 칸이 비워집니다. VOCA·점심·저녁·인재관은 고정 칸이라 "
               "지우거나 바꿔도 저장할 때 원래대로 돌아옵니다.")
    st.caption("시간은 AM 8 ~ PM 12(밤 12시) — 한 칸이 1시간입니다. AM 12는 낮 12시(점심), "
               "PM 12는 밤 12시~01:00입니다. `시간` 열은 왼쪽에 고정되어 표를 밀어도 그대로 있습니다.")
    frame = wk.editor_frame(cells)
    with st.form(f"wk_edit_{key_week}"):
        edited = st.data_editor(
            frame, key=_editor_key(key_week), num_rows="fixed",
            height=min(len(frame) * 35 + 40, 720), width="stretch",
            column_config=wk.editor_column_config())
        saved = st.form_submit_button("표 편집 저장 — 완성 표에 반영", type="primary",
                                      width="stretch")
    if saved:
        new_cells, fixed_changed = wk.apply_frame(cells, edited)
        _save_weekly_cells(store, student, week, plan, new_cells)
        _fresh_editor()
        message = "표를 저장했습니다. 위 완성 표에 그대로 반영했습니다."
        if not wk.is_time_order(edited):
            message += " 행 순서가 섞여 있었어 시간 순서로 다시 그렸습니다."
        if fixed_changed:
            message += (" 고정 칸은 바꿀 수 없어 원래대로 되돌렸습니다: "
                        + ", ".join(fixed_changed[:6]))
            _flash(message, "warning")
        else:
            _flash(message)
        st.rerun()
    c_order, _ = st.columns([1.4, 1])
    if c_order.button("↕ 시간 순서로 되돌리기", key=f"wk_order_{key_week}", width="stretch",
                      help="표 머리글을 눌러 행 순서가 섞였을 때 누르면 시간 순서로 다시 그립니다."):
        _fresh_editor()
        _flash("표를 시간 순서(AM 8 → PM 12)로 다시 그렸습니다.")
        st.rerun()


def _weekly_confirm_area(store, student: dict, week: date, plan: dict, cells: dict,
                         confirmed: bool, prev_ready: bool, prev_cells: dict,
                         copied: bool, key_week: str) -> None:
    weekly_plan = plan["weekly"]
    if confirmed:
        st.markdown(rh.status_banner_html(
            "✅ 이번 주 계획이 확정되었습니다",
            f"확정 {weekly_plan.get('confirmed_at', '')[:16].replace('T', ' ')} · 교재 병 "
            f"{len(weekly_plan.get('links') or {})}개 연결 · 마감에서 차감 정산됩니다", "ok"),
            unsafe_allow_html=True)
        c1, c2 = st.columns(2)
        if c1.button("✏️ 확정 취소하고 다시 고치기", key=f"wk_unconfirm_{key_week}",
                     width="stretch"):
            _save_weekly_cells(store, student, week, plan, cells, status=wk.STATUS_DRAFT)
            _flash("확정을 풀었습니다. 고친 뒤 다시 [주간 계획 확정]을 눌러 주세요.")
            st.rerun()
        if prev_ready and c2.button("지난주 계획 보기", key=f"wk_prev_{key_week}", width="stretch"):
            st.session_state[f"wk_show_prev_{key_week}"] = True
        return

    c1, c2 = st.columns([1.7, 1])
    if c1.button("✅ 주간 계획 확정 — 교과 병 열기", type="primary", key=f"wk_confirm_{key_week}",
                 width="stretch"):
        if not wk.has_custom(cells):
            st.error("확정할 칸이 없습니다. 먼저 요일·시간 칸에 과목·교재·목표량을 넣어 주세요.")
        else:
            result = wk.ensure_bottles(store, student["id"], cells, weekly_plan.get("links"))
            saved = {"status": wk.STATUS_CONFIRMED,
                     "confirmed_at": clock.now().isoformat(timespec="seconds"),
                     "cells": cells, "links": result["links"]}
            plan["weekly"] = saved
            store.save_plan(student["id"], ps.week_start(week), plan)
            message = "주간 계획을 확정했습니다."
            if result["created"]:
                message += (" 교재 병 " + str(len(result["created"])) + "개를 새로 만들었습니다: "
                            + ", ".join(b["textbook"] for b in result["created"][:4]) + ".")
            if result["reused"]:
                message += f" 이미 있는 병 {len(result['reused'])}개에 이어 붙였습니다."
            message += " 이제 오늘 화면에서 교과 병이 목표량만큼 가득 찹니다."
            _flash(message)
            st.rerun()
    if prev_ready and not copied:
        if c2.button("지난주 계획 불러오기", key=f"wk_load_{key_week}", width="stretch"):
            _save_weekly_cells(store, student, week, plan, prev_cells)
            _flash("지난주 계획을 그대로 불러왔습니다. 고칠 칸만 고치고 확정하세요.")
            st.rerun()
    st.caption("확정하면 표의 (과목·교재)마다 주간 목표량 합계로 교재 병이 만들어집니다(이미 있으면 이어 씀). "
               "그래서 오늘 화면의 교과 병이 목표량 100%로 차 있고, 학습 마감에서 차감 정산됩니다.")


def _tab_weekly_plan(store, student: dict, today: date) -> None:
    week = day_picker.week_picker(PLAN_ANCHOR, _week(store, student, PLAN_ANCHOR), key="plan_week")
    plan = store.get_plan_full(student["id"], week)
    weekly_plan = plan["weekly"]
    confirmed = weekly_plan["status"] == wk.STATUS_CONFIRMED
    prev_plan = store.get_plan_full(student["id"], week - timedelta(days=7))
    prev_weekly = prev_plan["weekly"]
    prev_ready = (prev_weekly["status"] == wk.STATUS_CONFIRMED and wk.has_custom(prev_weekly["cells"]))
    cells = weekly_plan["cells"]
    copied = False
    if not confirmed and not wk.has_custom(cells) and prev_ready:
        cells = prev_weekly["cells"]
        copied = True
    key_week = ps.date_key(week)

    st.markdown(f"<div class='section-title'>자기주도 학습플랜 작성 — {btl.esc(rh.week_tag(week, today))}</div>",
                unsafe_allow_html=True)
    st.caption("표에서 칸을 눌러 바로 고치고 [표 편집 저장]을 누르면 바로 위 완성 표에 반영됩니다. "
               "요일·시간을 고르고 추천 교재를 누르면 그 칸에 자동으로 들어갑니다.")
    if copied:
        st.markdown(rh.status_banner_html(
            "지난주 계획표를 그대로 불러왔습니다",
            f"{ps.week_label(week - timedelta(days=7))}에 확정한 계획입니다. 고칠 칸·교재·시간만 고치고 "
            "[주간 계획 확정]을 누르세요", "info"), unsafe_allow_html=True)

    st.markdown("<div class='section-title'>완성된 학습플랜</div>", unsafe_allow_html=True)
    st.markdown(rh.weekly_grid_html(cells, week, today, confirmed), unsafe_allow_html=True)
    st.markdown(rh.weekly_summary_html(cells), unsafe_allow_html=True)

    _weekly_excel_section(store, student, week, plan, cells, key_week)
    _weekly_grid_edit(store, student, week, plan, cells, key_week)
    _weekly_cell_fill(store, student, week, plan, cells, key_week)
    _weekly_confirm_area(store, student, week, plan, cells, confirmed, prev_ready,
                         prev_weekly["cells"], copied, key_week)
    if st.session_state.get(f"wk_show_prev_{key_week}") and prev_ready:
        st.markdown(f"<div class='section-title'>지난주({ps.week_label(week - timedelta(days=7))}) 확정 계획</div>",
                    unsafe_allow_html=True)
        st.markdown(rh.weekly_grid_html(prev_weekly["cells"], week - timedelta(days=7),
                                        today, True), unsafe_allow_html=True)

    with st.expander("📖 작성 참고 자료 (학습표 · 추천 교재 · 작성 팁 · 권장 시간)"):
        ref = st.tabs(["학습표", "추천 교재", "작성 팁", "권장 시간"])
        with ref[0]:
            st.markdown(rh.self_study_reference_html(), unsafe_allow_html=True)
        with ref[1]:
            st.markdown(rh.recommended_books_html(), unsafe_allow_html=True)
        with ref[2]:
            st.markdown(rh.tips_html(), unsafe_allow_html=True)
        with ref[3]:
            st.markdown(rh.daily_guide_html(), unsafe_allow_html=True)
        st.caption("'추천 교재로 칸 채우기'의 교재 버튼과 같은 목록입니다.")


def _tab_month(store, student: dict, today: date) -> None:
    month = day_picker.month_picker(MONTH_ANCHOR, _month(store, student), key="student_month")
    plan = _merged_month_plan(store, student, month)
    cells = planner.month_cells(plan, month.year, month.month, today)
    summary = planner.month_summary(plan, month.year, month.month, today)

    st.markdown(f"<div class='section-title'>{ps.month_label(month)} 월간 플래너</div>",
                unsafe_allow_html=True)
    m = st.columns(4)
    m[0].metric("계획한 시간", ps.minutes_label(summary["total_minutes"]))
    m[1].metric("계획한 날", f"{summary['planned_days']}일")
    m[2].metric("휴관·휴무일", f"{summary['closed_days']}일")
    m[3].metric("이번 달", f"{summary['days']}일")
    flat = [c for row in cells for c in row if c]
    selected = st.session_state.get(SELECTED_DAY) or today.isoformat()
    st.markdown(rh.month_grid_html(cells, selected, today), unsafe_allow_html=True)
    picked = day_picker.day_pills(flat, selected, key="student_month_day")
    day_picker.save_selection(SELECTED_DAY, picked)
    picked = picked or selected

    picked_day = ps.parse_date(picked) or today
    st.markdown(f"<div class='section-title'>{picked_day.month}월 {picked_day.day}일 "
                f"({ps.day_label(picked_day)}) 상세</div>", unsafe_allow_html=True)
    day_plan = store.get_plan_full(student["id"], picked)
    st.markdown(rh.day_slots_html(day_plan, picked), unsafe_allow_html=True)
    _slot_add_form(store, student, day_plan, picked, key=f"month_{picked}")
    _slot_delete(store, student, day_plan, picked, key=f"monthdel_{picked}")


def _tab_timetable(store, student: dict, today: date) -> None:
    week = day_picker.week_picker(TT_WEEK_ANCHOR, _week(store, student, TT_WEEK_ANCHOR), key="tt_week")
    plan = store.get_plan_full(student["id"], week)
    item = tt.fixed(plan)

    st.markdown("<div class='section-title'>정규 시간표 (09:00 ~ 22:50)</div>", unsafe_allow_html=True)
    st.caption(tt.REGULAR_NOTE)
    st.markdown(rh.regular_timetable_html(plan, week, today), unsafe_allow_html=True)
    st.caption("표가 넓으면 좌우로 넘겨서 보세요. 일요일은 휴무입니다.")
    st.markdown(rh.duty_guide_html(), unsafe_allow_html=True)

    st.markdown("<div class='section-title'>반별·주간 교과시간 + 📌 고정</div>", unsafe_allow_html=True)
    if item:
        st.markdown(rh.status_banner_html(
            "📌 고정되어 있습니다", f"{item['from']} ~ {item['until']} 매주 같은 일정 · "
            "공휴일·명절·국경일은 자동 휴관", "ok"), unsafe_allow_html=True)
    else:
        st.markdown(rh.status_banner_html(
            "아직 고정하지 않았습니다",
            f"교과시간을 적고 📌 고정을 누르면 {calendar_kr.fixed_until_key()}까지 매주 같은 일정이 됩니다.",
            "info"), unsafe_allow_html=True)
    st.markdown(rh.hours_grid_html(plan, week), unsafe_allow_html=True)

    day_index = st.selectbox("교과시간을 적을 요일", list(range(6)),
                             format_func=lambda i: f"{ps.DAY_LABELS[i]}요일", index=today.weekday() % 6,
                             key=f"tt_day_{ps.date_key(week)}")
    day = week + timedelta(days=int(day_index))
    st.caption(f"{ps.DAY_LABELS[int(day_index)]}요일 · {day.month}/{day.day}"
               + (" · 고정 일정을 고칩니다(저장하면 고정 내용이 바뀝니다)." if item else " · 이번 주 일정을 고칩니다."))
    with st.form(f"tt_form_{ps.date_key(day)}"):
        values: dict[str, tuple[str, str]] = {}
        for period in tt.PERIODS:
            current = (tt.effective_hours(plan, day).get(period["id"]) or {})
            c0, c1, c2 = st.columns([1.2, 1.2, 1.6])
            c0.markdown(f"<div style='padding-top:8px;font-size:12px;font-weight:800'>"
                        f"{period['label']} <small style='color:#94a3b8'>{period['start']}~{period['end']}</small></div>",
                        unsafe_allow_html=True)
            options = ["", *ps.SUBJECT_IDS]
            subject = c1.selectbox(
                "과목", options, index=options.index(current.get("subject") or ""),
                format_func=lambda s: "—" if not s else ps.SUBJECT_LABELS[s],
                key=f"tt_subj_{period['id']}_{ps.date_key(day)}", label_visibility="collapsed")
            textbook = c2.text_input("교재", value=current.get("textbook") or "",
                                     key=f"tt_book_{period['id']}_{ps.date_key(day)}",
                                     label_visibility="collapsed",
                                     placeholder="교재(예: 마플 수1)")
            values[period["id"]] = (subject, textbook)
        saved = st.form_submit_button("이 요일 교과시간 저장", type="primary", width="stretch")
    if saved:
        target = "fixed" if item else "week"
        for period_id, (subject, textbook) in values.items():
            plan = tt.set_hours(plan, day, period_id, subject, textbook, target=target)
        if target == "fixed":
            store.save_fixed_schedule(student["id"], tt.fixed(plan))
        store.save_plan(student["id"], week, plan)
        _flash("교과시간을 저장했습니다.")
        st.rerun()

    c1, c2 = st.columns(2)
    if not item and c1.button("📌 이 주 교과시간 고정 (2027-02-28까지)", key="tt_pin", type="primary",
                              width="stretch"):
        try:
            pinned = tt.pin(plan, week)
            store.save_fixed_schedule(student["id"], tt.fixed(pinned))
            store.save_plan(student["id"], week, pinned)
            _flash(f"📌 고정했습니다. {ps.week_label(week)}의 주간 일정이 "
                   f"{calendar_kr.fixed_until_key()}까지 매주 반복됩니다. "
                   "공휴일·명절·국경일은 자동 휴관으로 빠집니다.")
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))
    if item and c1.button("고정 해제 (이번 주 일정으로 남김)", key="tt_unpin", width="stretch"):
        store.save_fixed_schedule(student["id"], None)
        store.save_plan(student["id"], week, tt.unpin(plan))
        _flash("고정을 풀었습니다. 이제 주마다 따로 고칠 수 있습니다.")
        st.rerun()

    if item:
        with st.expander("고정 기간 주별 휴관일 보기"):
            for row in tt.fixed_weeks(plan):
                closed = ", ".join(f"{d['date'][5:]} {d['reason']}" for d in row["days"] if d["closed"])
                st.caption(f"{row['label']} · " + (closed or "휴관일 없음"))


def _tab_bottles(store, student: dict, settings: dict, today: date) -> None:
    st.markdown("<div class='section-title'>교재 병 등록</div>", unsafe_allow_html=True)
    st.caption("교재마다 총 목표 분량을 정하면 가득 찬 병이 생깁니다. "
               "마감에서 차감한 만큼 남은 분량이 줄어듭니다.")
    with st.form("new_bottle_form"):
        c1, c2, c3, c4 = st.columns([1, 1.6, 1, 1])
        subject = c1.selectbox("과목", ps.SUBJECT_IDS, format_func=lambda s: ps.SUBJECT_LABELS[s])
        textbook = c2.text_input("교재 이름", placeholder="예: 마플 수1")
        unit = c3.selectbox("단위", ps.UNITS)
        total = c4.number_input("총 목표 분량", min_value=1, max_value=20000, value=100, step=10)
        added = st.form_submit_button("교재 병 만들기", type="primary", width="stretch")
    if added:
        try:
            store.add_bottle(student["id"], subject, textbook, unit, total)
            _flash(f"{ps.SUBJECT_LABELS[subject]} · {textbook} 병을 만들었습니다(총 {total}{unit}).")
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))

    rows = _bottles(store, student, settings, today)
    active = bt.in_progress(rows)
    st.markdown("<div class='section-title'>내 교재 병 (진행 중)</div>", unsafe_allow_html=True)
    if not active:
        st.info("진행 중인 교재가 없습니다. 잔량이 0이 된 교재는 아래 트로피 선반에 있습니다.")
    else:
        st.markdown(btl.bottles_html(_bottle_items(active), None), unsafe_allow_html=True)
    logs = store.list_bottle_logs(student["id"])
    for b in active:
        own = [r for r in logs if r["bottle_id"] == b["id"]]
        with st.expander(f"{ps.SUBJECT_LABELS.get(b['subject'], b['subject'])} · {b['textbook']} — "
                         f"남은 {b['remaining']}/{b['total']} {b['unit']} · {b['status']['label']}"):
            st.markdown(f"총 {b['total']}{b['unit']} · 차감 {b['deducted']}{b['unit']} · "
                        f"남은 {b['remaining']}{b['unit']} · 기록 {len(own)}건")
            if b["status"]["kind"] == "paused":
                st.markdown(rh.status_banner_html(
                    f"보류 중 (D-{b['status']['pause_left']})",
                    f"{b['paused_until']}까지 미실행 경고에서 제외", "info"), unsafe_allow_html=True)
            by_id = {x["id"]: x for x in active}
            st.markdown(rh.deduction_history_html(own[-12:], by_id), unsafe_allow_html=True)
            if st.button("이 교재 보관(목록에서 숨기기)", key=f"archive_{b['id']}",
                         width="stretch"):
                store.update_bottle(b["id"], archived=True)
                st.rerun()

    shelf = bt.trophies(rows)
    _trophy_shelf(rows, "완독일과 총 목표량이 함께 보관됩니다. 병을 다 비우면 자동으로 이 선반에 올라갑니다.")
    if shelf:
        by_id = {x["id"]: x for x in rows}
        for b in shelf:
            own = [r for r in logs if r["bottle_id"] == b["id"]]
            with st.expander(f"🏆 {b['textbook']} — {b['completed_at'] or '완독'} 완독 · "
                             f"기록 {len(own)}건"):
                st.markdown(f"총 {b['total']}{b['unit']} · 차감 {b['deducted']}{b['unit']} · "
                            f"남은 {b['remaining']}{b['unit']}")
                st.markdown(rh.deduction_history_html(own[-12:], by_id), unsafe_allow_html=True)


def _student_tabs():
    """학생 탭 4개 — 저장(폼 제출) 뒤에도 보던 탭이 유지되도록 key를 준다(Streamlit 1.55+).

    예전 Streamlit에서는 key 인자가 없어 TypeError가 나므로, 그때는 그냥 탭으로 그린다.
    """
    try:
        return st.tabs(TABS, key="study_tabs")
    except TypeError:
        return st.tabs(TABS)


def render(store, student: dict) -> None:
    today = clock.today()
    settings = store.get_settings(student["id"])
    week = _week(store, student)
    plan = store.get_plan_full(student["id"], week)
    week_pct = planner.week_summary(plan, week)

    school_line = f"{student.get('school', '')} {student.get('grade', '')} {student.get('class_no', '')}".strip()
    st.markdown(rh.hero(
        f"{student['name']} · 9 to 10",
        school_line,
        f"오늘 <b>{today.month}월 {today.day}일 {ps.day_label(today)}요일</b>"
        f"<br><span style='color:#cbd5e1'>정규 09:00~22:50 · 이번 주 계획 "
        f"{ps.minutes_label(week_pct['total_minutes'])}</span>"), unsafe_allow_html=True)

    _show_flash()
    if not student.get("phone4"):
        st.markdown("<div class='warn'>명부에 휴대폰 뒤 4자리가 없습니다. 원장님께 알려 주세요.</div>",
                    unsafe_allow_html=True)

    tabs = _student_tabs()
    with tabs[0]:
        _tab_today(store, student, settings, today)
    with tabs[1]:
        _tab_weekly_plan(store, student, today)
    with tabs[2]:
        _tab_timetable(store, student, today)
    with tabs[3]:
        _tab_bottles(store, student, settings, today)
