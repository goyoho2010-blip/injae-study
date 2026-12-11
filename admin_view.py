"""원장님·강사 화면 — 조회 전용.

볼 수 있는 것: 학생별 정규 시간표·📌 고정, 주간 30분 플랜, 월간 플래너, 교재별 병 잔량·차감 이력,
하루 시작/마감과 지각, 보류 교재, 미실행 경고 교재, 명부 관리(엑셀).
없는 것: 학생 계획·기록 수정, 승인, 삭제. 학생 데이터는 학생 id로만 조회해 서로 섞이지 않는다.
"""

from __future__ import annotations

from datetime import date, timedelta

import streamlit as st

import bottle as btl
import bottles as bt
import calendar_kr
import clock
import day_picker
import excel_service
import plan_service as ps
import planner
import render_html as rh
import timetable as tt
from phone_utils import normalize_name

ADMIN_WEEK = "admin_week"
ADMIN_WEEK_DETAIL = "admin_week_detail"
ADMIN_MONTH = "admin_month"
ADMIN_STUDENT = "admin_student"
ADMIN_DAY = "admin_day"


def _flash(message: str, kind: str = "success") -> None:
    st.session_state["admin_flash"] = (kind, message)


def _show_flash() -> None:
    item = st.session_state.pop("admin_flash", None)
    if item:
        kind, message = item
        getattr(st, kind, st.info)(message)


def _pct(value) -> str:
    return "—" if value is None else f"{value:.0f}%"


def _time_text(session, key: str, late_key: str = "", late_min_key: str = "") -> str:
    if not session or not session.get(key):
        return "—"
    text = str(session[key])
    if late_key and session.get(late_key):
        text += f" ({int(session.get(late_min_key) or 0)}분 지각)"
    return text


def _bottle_items(rows):
    return [{
        "id": b["id"], "label": ps.SUBJECT_LABELS.get(b["subject"], b["subject"]),
        "textbook": b["textbook"], "remaining": b["remaining"], "total": b["total"],
        "deducted": b.get("deducted", 0), "unit": b["unit"], "level": b["level"],
        "color": ps.SUBJECT_COLORS.get(b["subject"], "#4f83ff"), "status": b["status"],
        "completed_at": b.get("completed_at", ""),
    } for b in rows]


def _student_data(store, student: dict, week: date, today: date) -> dict:
    settings = store.get_settings(student["id"])
    plan = store.get_plan_full(student["id"], week)
    bottles = bt.decorate(store.list_bottles(student["id"]), today, settings,
                          closed=calendar_kr.is_closed)
    logs = store.list_bottle_logs(student["id"], week, week + timedelta(days=6))
    session = store.get_session(student["id"], today)
    today_logs = store.list_bottle_logs(student["id"], today, today)
    sessions = store.list_sessions(student["id"], today - timedelta(days=120), today)
    return {"settings": settings, "plan": plan, "bottles": bottles, "logs": logs,
            "session": session, "today_logs": today_logs, "sessions": sessions,
            "trophies": bt.trophies(bottles),
            "streak": bt.streak(sessions, today, closed=calendar_kr.is_closed),
            "summary": planner.week_summary(plan, week)}


def render(store) -> None:
    st.markdown(rh.hero("원장님·강사 화면 · 조회 전용",
                        "학생이 입력한 정규 시간표·30분 플랜·교재 병·지각/보류를 봅니다(수정·승인 없음)",
                        "<span style='color:#cbd5e1'>9 to 10 v2</span>"),
                unsafe_allow_html=True)
    _show_flash()
    students = store.list_students(active_only=True)
    if not students:
        st.markdown("<div class='warn'>등록된 학생이 없습니다. '명부 관리'에서 엑셀 명부를 올려 주세요.</div>",
                    unsafe_allow_html=True)

    tabs = st.tabs(["이번 주 현황", "학생별 조회", "명부 관리"])
    with tabs[0]:
        _overview(store, students)
    with tabs[1]:
        _detail(store, students)
    with tabs[2]:
        _roster(store, students)


def _overview(store, students) -> None:
    today = clock.today()
    week = day_picker.week_picker(ADMIN_WEEK, ps.week_start(
        st.session_state.get(ADMIN_WEEK) or today) or today, key="admin_week")
    st.caption(f"기준 주: {ps.week_label(week)} · 오늘 {today.month}월 {today.day}일 "
               f"{ps.day_label(today)}요일")

    data = {s["id"]: _student_data(store, s, week, today) for s in students}
    rows = []
    for s in students:
        item = data[s["id"]]
        session = item["session"]
        warnings = bt.warnings(item["bottles"])
        paused = bt.paused(item["bottles"])
        rows.append({
            "이름": s["name"], "학교": s["school"], "학년": s["grade"], "반": s["class_no"],
            "연속 정시": (f"🔥 {item['streak']['days']}일" if item["streak"]["days"] else "—"),
            "완독": f"{len(item['trophies'])}권",
            "오늘 시작": _time_text(session, "started_at", "start_late", "start_late_min"),
            "오늘 마감": _time_text(session, "closed_at", "close_late", "close_late_min"),
            "오늘 차감": sum(r["amount"] for r in item["today_logs"]),
            "미실행 경고": len(warnings),
            "보류": len(paused),
            "이번 주 계획": ps.minutes_label(item["summary"]["total_minutes"]),
            "교재": f"{len(item['bottles'])}권",
        })

    late_start = sum(1 for s in students if (data[s["id"]]["session"] or {}).get("start_late"))
    started = sum(1 for s in students if (data[s["id"]]["session"] or {}).get("started_at"))
    warned = sum(len(bt.warnings(data[s["id"]]["bottles"])) for s in students)
    paused = sum(len(bt.paused(data[s["id"]]["bottles"])) for s in students)
    trophies = sum(len(data[s["id"]]["trophies"]) for s in students)
    m = st.columns(6)
    m[0].metric("학생", f"{len(students)}명")
    m[1].metric("오늘 시작", f"{started}명")
    m[2].metric("오늘 지각", f"{late_start}명")
    m[3].metric("미실행 경고 교재", f"{warned}개")
    m[4].metric("보류 교재", f"{paused}개")
    m[5].metric("완독 트로피", f"{trophies}권")

    if rows:
        st.dataframe(rows, width="stretch", hide_index=True)
        st.caption("표는 보기 전용입니다. 고칠 수 있는 것은 학생 본인과 명부 업로드뿐입니다.")
    else:
        st.info("보여 줄 학생이 없습니다.")

    if not students:
        return
    st.markdown("<div class='section-title'>학생별 교재 병 · 경고 · 보류</div>", unsafe_allow_html=True)
    for s in students:
        item = data[s["id"]]
        warnings = bt.warnings(item["bottles"])
        paused = bt.paused(item["bottles"])
        label = (f"{s['name']} · {s['grade']} {s['class_no']} · 이번 주 "
                 f"{ps.minutes_label(item['summary']['total_minutes'])}")
        with st.expander(label):
            active = bt.in_progress(item["bottles"])
            if active:
                st.markdown(btl.bottles_html(_bottle_items(active)), unsafe_allow_html=True)
            elif item["bottles"]:
                st.caption("진행 중인 교재가 없습니다(모두 완독).")
            else:
                st.caption("등록한 교재가 없습니다.")
            if item["trophies"]:
                st.markdown(f"<div class='hint'>🏆 완독 트로피 {len(item['trophies'])}권 · "
                            f"🔥 연속 정시 {item['streak']['days']}일</div>",
                            unsafe_allow_html=True)
                st.markdown(btl.trophy_shelf_html(_bottle_items(item["trophies"])),
                            unsafe_allow_html=True)
            for warning in warnings:
                st.warning(warning["status"]["message"])
            if paused:
                st.markdown(rh.status_banner_html(
                    "보류 중인 교재", ", ".join(f"{b['textbook']} (D-{b['status']['pause_left']})"
                                            for b in paused), "info"), unsafe_allow_html=True)
            if item["session"]:
                for notice in bt.session_notices(item["session"]):
                    st.markdown(rh.notice_html(notice), unsafe_allow_html=True)


def _detail(store, students) -> None:
    if not students:
        st.info("등록된 학생이 없습니다.")
        return
    names = {s["id"]: f"{s['name']} ({s['school']} {s['grade']} {s['class_no']})" for s in students}
    default = st.session_state.get(ADMIN_STUDENT)
    index = list(names).index(default) if default in names else 0
    picked = st.selectbox("학생", list(names), index=index, format_func=lambda i: names[i],
                          key="admin_student_pick")
    st.session_state[ADMIN_STUDENT] = picked
    student = next(s for s in students if s["id"] == picked)
    today = clock.today()

    detail_anchor = st.session_state.get(ADMIN_WEEK_DETAIL) or st.session_state.get(ADMIN_WEEK)
    week = day_picker.week_picker(ADMIN_WEEK_DETAIL, ps.week_start(
        detail_anchor or today) or today, key="admin_week_detail")
    data = _student_data(store, student, week, today)
    plan, session, settings = data["plan"], data["session"], data["settings"]

    m = st.columns(6)
    m[0].metric("이번 주 계획", ps.minutes_label(data["summary"]["total_minutes"]))
    start_late = bool(session and session.get("start_late"))
    close_late = bool(session and session.get("close_late"))
    m[1].metric("오늘 시작", (session or {}).get("started_at") or "—",
                delta=(f"{int((session or {}).get('start_late_min') or 0)}분 지각" if start_late else None),
                delta_color="inverse")
    m[2].metric("오늘 마감", (session or {}).get("closed_at") or "—",
                delta=(f"{int((session or {}).get('close_late_min') or 0)}분 지각" if close_late else None),
                delta_color="inverse")
    m[3].metric("교재 병", f"{len(bt.in_progress(data['bottles']))}권")
    m[4].metric("경고 / 보류", f"{len(bt.warnings(data['bottles']))} / {len(bt.paused(data['bottles']))}")
    m[5].metric("🔥 연속 정시", f"{data['streak']['days']}일",
                delta=f"완독 {len(data['trophies'])}권", delta_color="off")
    st.caption(f"기준 시작 {settings['start_time']} · 기준 마감 {settings['close_time']} · "
               "학생이 설정한 값입니다.")

    st.markdown("<div class='section-title'>정규 시간표</div>", unsafe_allow_html=True)
    st.markdown(rh.regular_timetable_html(plan, week, today), unsafe_allow_html=True)
    if tt.fixed(plan):
        st.caption(f"📌 고정: {tt.fixed_summary(plan)}")

    st.markdown("<div class='section-title'>주간 30분 플랜</div>", unsafe_allow_html=True)
    st.markdown(rh.week_slots_html(plan, week, today), unsafe_allow_html=True)

    st.markdown("<div class='section-title'>교재별 병 · 차감 이력</div>", unsafe_allow_html=True)
    if data["bottles"]:
        active = bt.in_progress(data["bottles"])
        if active:
            st.markdown(btl.bottles_html(_bottle_items(active)), unsafe_allow_html=True)
        logs = store.list_bottle_logs(student["id"])
        by_id = {b["id"]: b for b in data["bottles"]}
        for b in active:
            own = [r for r in logs if r["bottle_id"] == b["id"]]
            with st.expander(f"{b['textbook']} — 남은 {b['remaining']}/{b['total']} {b['unit']} · "
                             f"{b['status']['label']}"):
                st.markdown(rh.deduction_history_html(own[-20:], by_id), unsafe_allow_html=True)
        for warning in bt.warnings(data["bottles"]):
            st.warning(warning["status"]["message"])
    else:
        st.caption("등록한 교재가 없습니다.")

    st.markdown("<div class='section-title'>🏆 완독 트로피 선반</div>", unsafe_allow_html=True)
    if data["trophies"]:
        st.caption(f"완독 {len(data['trophies'])}권 · 잔량이 0이 된 교재는 진행 중 목록에서 빠져 여기 남습니다.")
        st.markdown(btl.trophy_shelf_html(_bottle_items(data["trophies"])), unsafe_allow_html=True)
    else:
        st.caption("아직 완독한 교재가 없습니다.")

    st.markdown("<div class='section-title'>하루 시작·마감 이력 (최근 14일)</div>",
                unsafe_allow_html=True)
    sessions = store.list_sessions(student["id"], today - timedelta(days=13), today)
    if sessions:
        st.dataframe([{
            "날짜": s["date"], "요일": ps.day_label(s["date"]),
            "시작": _time_text(s, "started_at", "start_late", "start_late_min"),
            "마감": _time_text(s, "closed_at", "close_late", "close_late_min"),
            "완성도": f"{s['close_pct']}%" if s.get("closed_at") else "—",
            "1줄 메모": s.get("close_memo") or "—",
        } for s in sessions], width="stretch", hide_index=True)
    else:
        st.caption("아직 시작·마감 기록이 없습니다.")

    st.markdown("<div class='section-title'>월간 플래너</div>", unsafe_allow_html=True)
    month = day_picker.month_picker(ADMIN_MONTH, ps.month_start(
        st.session_state.get(ADMIN_MONTH) or today) or today, key="admin_month")
    month_weeks = []
    cursor = ps.week_start(month)
    last = ps.add_months(month, 1) - timedelta(days=1)
    while cursor and cursor <= last:
        month_weeks.append(cursor)
        cursor += timedelta(days=7)
    plans = store.get_plans_full(student["id"], month_weeks)
    merged = ps.default_plan()
    for value in plans.values():
        merged["slots"].update(value.get("slots") or {})
        if value["timetable"].get("fixed"):
            merged["timetable"] = value["timetable"]
    cells = planner.month_cells(merged, month.year, month.month, today)
    selected = st.session_state.get(ADMIN_DAY) or today.isoformat()
    st.markdown(rh.month_grid_html(cells, selected, today), unsafe_allow_html=True)
    flat = [c for row in cells for c in row if c]
    day_picker.save_selection(ADMIN_DAY, day_picker.day_pills(flat, selected, key="admin_month_day"))
    picked = st.session_state.get(ADMIN_DAY) or selected
    day_plan = store.get_plan_full(student["id"], picked)
    st.markdown(rh.day_slots_html(day_plan, picked), unsafe_allow_html=True)
    st.caption("학생이 입력한 내용을 그대로 보여 줍니다. 원장님·강사 화면에서는 바꿀 수 없습니다.")


def _roster(store, students) -> None:
    st.markdown("<div class='section-title'>표준 명부 양식</div>", unsafe_allow_html=True)
    st.caption("이름 · 학교 · 학년 · 반 · 휴대폰 뒤 4자리 · 비고 순서입니다. 뒤 4자리는 학생 본인확인에 쓰입니다.")
    st.download_button("📥 명부 양식(.xlsx) 내려받기", data=excel_service.roster_template_bytes(),
                       file_name="인재관_학생명부_양식.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       key="roster_template_download")

    st.markdown("<div class='section-title'>명부 엑셀 올리기</div>", unsafe_allow_html=True)
    upload = st.file_uploader("명부 파일(.xlsx)", type=["xlsx"], key="roster_upload")
    hide_missing = st.checkbox("이번 명부에 없는 학생은 목록에서 숨기기(삭제 아님)", value=False,
                               key="roster_hide_missing")
    if upload is not None:
        parsed = excel_service.parse_roster(upload.getvalue())
        rows = parsed.get("rows") or []
        st.markdown(f"<div class='hint'>읽은 학생 {len(rows)}명 · 문제 {len(parsed.get('errors') or [])}건</div>",
                    unsafe_allow_html=True)
        if rows:
            st.dataframe([{"이름": r["name"], "학교": r["school"], "학년": r["grade"],
                           "반": r["class_no"], "뒤 4자리": "****" + r["phone4"], "비고": r["note"]}
                          for r in rows], width="stretch", hide_index=True)
        for err in parsed.get("errors") or []:
            st.warning(err)
        if rows and st.button("이 명부로 저장", type="primary", width="stretch", key="roster_save"):
            result = store.upsert_students(rows)
            message = f"추가 {result['added']}명 · 갱신 {result['updated']}명"
            if result["skipped"]:
                message += f" · 건너뜀 {result['skipped']}명"
            if hide_missing:
                keep = [s["id"] for s in store.list_students(active_only=False)
                        if any(normalize_name(s["name"]) == normalize_name(r["name"])
                               and s["school"] == r["school"] for r in rows)]
                hidden = store.deactivate_missing(keep)
                message += f" · 숨김 {hidden}명"
            _flash(message)
            for err in result["errors"]:
                st.warning(err)
            st.rerun()

    st.markdown("<div class='section-title'>등록된 학생</div>", unsafe_allow_html=True)
    if not students:
        st.info("아직 명부가 비어 있습니다.")
        return
    st.dataframe([{"이름": s["name"], "학교": s["school"], "학년": s["grade"], "반": s["class_no"],
                   "뒤 4자리": "****" + s["phone4"] if s["phone4"] else "없음"}
                  for s in students], width="stretch", hide_index=True)
    st.caption("학생은 앱 첫 화면에서 '이름 + 휴대폰 뒤 4자리'로 들어옵니다. "
               "뒤 4자리가 겹치는 학생이 있으면 본인확인이 되지 않으니 확인해 주세요.")
    dupes = {}
    for s in students:
        dupes.setdefault((normalize_name(s["name"]), s["phone4"]), []).append(s["name"])
    clashes = [names for names in dupes.values() if len(names) > 1]
    if clashes:
        st.warning("이름과 뒤 4자리가 같은 학생이 있습니다: " + ", ".join("/".join(c) for c in clashes))
