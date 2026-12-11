"""학생 화면 v2 — 오늘(시작/마감·교재 병·지각·연속 정시/복습 메모)·주간 30분 플랜·월간 플래너·정규 시간표·교재 병.

학생은 자기 것만 본다: 모든 조회·저장은 세션의 student_id로만 한다(다른 학생 id는 만들지 않는다).
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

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
from phone_utils import only_last4

WEEK_ANCHOR = "study_week_anchor"
TT_WEEK_ANCHOR = "study_timetable_week_anchor"
MONTH_ANCHOR = "study_month_anchor"
SELECTED_DAY = "study_selected_day"
PREV_LEVELS = "study_prev_levels"
TABS = ["오늘", "주간 30분 플랜", "월간 플래너", "정규 시간표", "교재 병"]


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
            if st.button("▶ 오늘 시작", key="today_start", type="primary", width="stretch"):
                moment = clock.now()
                notice = bt.start_notice(moment, settings)
                store.save_session(
                    student["id"], today, started_at=ps.format_time(moment.hour * 60 + moment.minute),
                    start_deadline=settings["start_time"], start_late=notice["late"],
                    start_late_min=notice["minutes"])
                st.session_state.pop(PREV_LEVELS, None)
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


def _close_card(store, student: dict, rows: list[dict], settings: dict, session: dict | None,
                today: date) -> None:
    st.markdown("<div class='section-title'>오늘 마감 정산</div>", unsafe_allow_html=True)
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
    if not rows:
        st.info("등록한 교재 병이 없습니다. '교재 병' 탭에서 교재를 먼저 등록해 주세요.")
        return
    if not bt.in_progress(rows):
        st.caption("진행 중인 교재 병이 없습니다(모두 완독). 오늘은 차감 없이 마감과 1줄 메모만 남길 수 있습니다.")
    with st.form("close_day_form"):
        st.caption("오늘 공부한 교재의 진행량을 적고 마감하세요. 적은 만큼 그 교재 병에서 차감됩니다.")
        amounts: dict[str, int] = {}
        for b in rows:
            if b["remaining"] <= 0:
                continue
            label = (f"{ps.SUBJECT_LABELS.get(b['subject'], b['subject'])} · {b['textbook']} "
                     f"({b['unit']}) — 남은 {b['remaining']}")
            amounts[b["id"]] = st.number_input(
                label, min_value=0, max_value=max(1, int(b["remaining"])), value=0, step=1,
                key=f"close_amt_{b['id']}")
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
        for bottle_id, amount in amounts.items():
            if amount and amount > 0:
                store.add_bottle_log(student["id"], bottle_id, today, amount, "마감 정산")
                count += 1
        store.save_session(
            student["id"], today,
            closed_at=ps.format_time(now.hour * 60 + now.minute),
            close_deadline=settings["close_time"], close_late=notice["late"],
            close_late_min=notice["minutes"], close_pct=int(pct),
            close_memo=str(memo or "").strip())
        st.session_state.pop(PREV_LEVELS, None)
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

    rows = _bottles(store, student, settings, today)
    active = bt.in_progress(rows)
    opened = bool(session and session.get("started_at"))
    st.markdown("<div class='section-title'>오늘의 교재 병 — 남은 분량이 줄어듭니다</div>",
                unsafe_allow_html=True)
    if not rows:
        st.info("아직 교재 병이 없습니다. '교재 병' 탭에서 교재와 총 목표 분량을 등록하세요.")
    elif not active:
        st.markdown(rh.status_banner_html(
            "🏆 모든 교재 병을 완독했습니다",
            "완독한 교재는 아래 트로피 선반에 보관했습니다. 새 교재를 등록하면 다시 시작합니다.",
            "ok"), unsafe_allow_html=True)
    elif not opened:
        st.markdown(rh.status_banner_html(
            "▶ 오늘 시작을 누르면 오늘의 교재 병이 열립니다",
            " · ".join(f"{b['textbook']} {b['remaining']}{b['unit']}" for b in active), "info"),
            unsafe_allow_html=True)
        st.caption("시작을 누르기 전에는 병을 열지 않습니다. 오늘 할 교재를 미리 확인만 해 두세요.")
    else:
        prev = st.session_state.get(PREV_LEVELS)
        st.markdown(btl.bottles_html(_bottle_items(active), prev), unsafe_allow_html=True)
        st.session_state[PREV_LEVELS] = {b["id"]: b["level"] for b in active}
        st.caption("병은 가득 찬 채로 시작해, 마감 차감만큼 줄어듭니다. 다 비우면 완독 트로피가 됩니다.")

        for warning in bt.warnings(active):
            st.warning(warning["status"]["message"])

        with st.expander("오늘 중간 차감 (마감 전에도 기록)"):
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

    if rows:
        _trophy_shelf(rows, "잔량이 0이 된 교재는 진행 중 목록 대신 이 선반에 영구 보관됩니다.")

    if active:
        _pause_controls(store, student, active)

    _today_plan_card(store, student, plan, today)
    _close_card(store, student, rows, settings, session, today)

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
        st.caption("· 하루 시작을 누르면 오늘의 교재 병이 열립니다. 기준보다 늦으면 지각으로 기록됩니다.")
        st.caption("· 마감에서 오늘 한 만큼 적으면 교재 병이 그만큼 줄어듭니다. 잔량 0이 되면 🏆 트로피 선반으로 갑니다.")
        st.caption("· 마감할 때 '내일 바로 볼 1줄 메모'를 남기면 다음 학습일 오늘 화면 맨 위에 복습 카드로 뜹니다.")
        st.caption("· 휴관일·일요일을 뺀 학습일에 정시 시작·정시 마감을 이어가면 🔥 연속 정시 일수가 올라갑니다.")
        st.caption("· 원장님은 내 기록을 보기만 합니다(수정·승인 없음).")
        if student.get("phone4"):
            st.caption(f"본인확인: 휴대폰 뒤 {only_last4(student['phone4'])}")
        if st.button("나가기(로그아웃)", key="student_logout"):
            gate.logout()
            st.rerun()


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

    tabs = st.tabs(TABS)
    with tabs[0]:
        _tab_today(store, student, settings, today)
    with tabs[1]:
        _tab_week(store, student, today)
    with tabs[2]:
        _tab_month(store, student, today)
    with tabs[3]:
        _tab_timetable(store, student, today)
    with tabs[4]:
        _tab_bottles(store, student, settings, today)
