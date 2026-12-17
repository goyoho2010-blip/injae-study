"""원장님·강사 화면 — 조회 전용.

볼 수 있는 것: 학생별 정규 시간표·📌 고정, 주간 30분 플랜, 월간 플래너, 교재별 병 잔량·차감 이력,
하루 시작/마감과 지각, 보류 교재, 미실행 경고 교재, 명부 관리(엑셀 일괄 · 수기 등록 · 개별 삭제).
없는 것: 학생 계획·기록 수정, 승인. 학생 데이터는 학생 id로만 조회해 서로 섞이지 않는다.
"""

from __future__ import annotations

import copy
from datetime import date, timedelta

import streamlit as st

import bottle as btl
import bottles as bt
import clock
import day_picker
import excel_service
import plan_service as ps
import planner
import render_html as rh
import seminar_view
import timetable as tt
import weekly as wk
import weekly_excel as wkex
from phone_utils import normalize_name
from storage import RELATED_LABELS

ADMIN_WEEK = "admin_week"
ADMIN_WEEK_DETAIL = "admin_week_detail"
ADMIN_MONTH = "admin_month"
ADMIN_STUDENT = "admin_student"
ADMIN_DAY = "admin_day"
ROSTER_GEN = "roster_gen"      # 수기 등록·삭제 뒤 입력칸을 비우려고 키에 붙이는 번호


def _flash(message: str, kind: str = "success") -> None:
    st.session_state["admin_flash"] = (kind, message)


def _roster_gen() -> int:
    return int(st.session_state.get(ROSTER_GEN) or 0)


def _bump_roster_gen() -> None:
    """명부가 바뀌었으니 다음 화면에서 입력칸·선택을 새로 그린다."""
    st.session_state[ROSTER_GEN] = _roster_gen() + 1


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
    """학생 1명의 자료 — 이번 주 현황과 **같은 조립**(`Store.overview_bundle`)을 쓴다.

    예전에는 이 함수가 학생마다 설정·플랜·고정·교재·차감기록×2·세션×2를 차례로 물었다.
    지금은 한 명이어도 표 6개를 읽는 일괄 조회를 그대로 지나가므로, '이번 주 현황'과
    '학생별 조회'의 숫자가 서로 어긋날 수 없다.
    """
    return store.overview_bundle([student], week, today).get(str(student["id"])) or {}


def render(store) -> None:
    st.markdown(rh.hero("원장님·강사 화면 · 조회 전용",
                        "학생이 입력한 자기주도 학습 플랜(엑셀형)·30분 플랜·교재 병·지각/보류를 봅니다(수정·승인 없음)",
                        "<span style='color:#cbd5e1'>9 to 10 v3.5</span>"),
                unsafe_allow_html=True)
    _show_flash()
    # 탭을 다 그리지 않아도 명부는 한 번만 읽는다(예전에는 '이번 주 현황'과 '명부 관리'가 따로 읽었다).
    all_students = store.list_students(active_only=False)
    students = [s for s in all_students if s["active"]]
    if not students:
        st.markdown("<div class='warn'>등록된 학생이 없습니다. '명부 관리'에서 엑셀 명부를 올려 주세요.</div>",
                    unsafe_allow_html=True)

    tabs = st.tabs(["이번 주 현황", "학생별 조회", "명부 관리", "📋 설명회 신청"])
    # 탭 네 개는 매 rerun마다 함께 실행된다 — '이번 주 현황'의 일괄 조회 결과를
    # '학생별 조회'가 같은 학생·같은 주일 때 그대로 이어 쓴다(중복 조회 없음).
    overview = {"week": None, "data": {}}
    with tabs[0]:
        overview = _overview(store, students)
    with tabs[1]:
        _detail(store, students, seed=overview)
    with tabs[2]:
        _roster(store, all_students)
    with tabs[3]:
        seminar_view.render_admin(store)


def _overview(store, students) -> dict:
    """이번 주 현황 — 학생 전원을 일괄 조회(`Store.overview_bundle`)로 한 번에 읽는다.

    47명이든 200명이든 표 6개만 읽는다. 돌려주는 값 `{"week": 주, "data": {학생 id: 자료}}`는
    '학생별 조회' 탭이 같은 주를 보고 있을 때 그대로 이어 쓴다.
    """
    today = clock.today()
    week = day_picker.week_picker(ADMIN_WEEK, ps.week_start(
        st.session_state.get(ADMIN_WEEK) or today) or today, key="admin_week")
    st.caption(f"기준 주: {ps.week_label(week)} · 오늘 {today.month}월 {today.day}일 "
               f"{ps.day_label(today)}요일")

    data = store.overview_bundle(students, week, today)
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
        return {"week": week, "data": data}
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
    return {"week": week, "data": data}


def _detail(store, students, seed: dict | None = None) -> None:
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
    # 같은 학생·같은 주를 '이번 주 현황'에서 이미 읽었으면 다시 묻지 않는다(복사본을 쓴다 —
    # 아래 엑셀 대신 올리기가 plan을 고쳐 저장할 수 있으므로 원본은 그대로 둔다).
    cached = (seed or {}).get("data") or {}
    if (seed or {}).get("week") == week and picked in cached:
        data = copy.deepcopy(cached[picked])
    else:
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

    st.markdown("<div class='section-title'>자기주도 학습 플랜 (엑셀형)</div>", unsafe_allow_html=True)
    weekly_plan = plan["weekly"]
    st.caption("확정" if weekly_plan["status"] == "confirmed" else "아직 확정 전(학생이 작성 중)")
    st.markdown(rh.weekly_grid_html(weekly_plan["cells"], week, today,
                                    weekly_plan["status"] == "confirmed"),
                unsafe_allow_html=True)
    _plan_excel(store, student, week, plan)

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
        logs = data["all_logs"]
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
    # 고른 날이 지금 보고 있는 주 안이면 이미 읽은 그 주 plan을 그대로 쓴다(같은 주 = 같은 plan).
    if ps.week_start_key(picked) == ps.week_start_key(week):
        day_plan = plan
    else:
        day_plan = store.get_plan_full(student["id"], picked)
    st.markdown(rh.day_slots_html(day_plan, picked), unsafe_allow_html=True)
    st.caption("학생이 입력한 내용을 그대로 보여 줍니다. 원장님·강사 화면에서는 바꿀 수 없습니다.")


def _download_excel(label: str, data: bytes, file_name: str, key: str) -> None:
    """엑셀 내려받기 버튼 — `width`를 모르는 예전 Streamlit에서도 그대로 뜨게."""
    try:
        st.download_button(label, data=data, file_name=file_name, mime=wkex.MIME_XLSX,
                           key=key, width="stretch")
    except TypeError:
        st.download_button(label, data=data, file_name=file_name, mime=wkex.MIME_XLSX, key=key)


def _plan_excel(store, student: dict, week: date, plan: dict) -> None:
    """이 학생의 주간 학습플랜을 엑셀로 내려받고, 종이·엑셀 계획을 대신 올려 준다.

    대신 올린 계획은 **작성 중(draft)** 으로만 저장한다 — 확정은 학생이 자기 화면에서 한다
    (원장 화면은 학생 계획을 승인하지 않는다는 규칙을 그대로 지킨다).
    """
    weekly_plan = plan["weekly"]
    gen = int(st.session_state.get("admin_excel_gen") or 0)
    with st.expander("📥 학습플랜 엑셀 — 내려받기 · 대신 올리기"):
        st.caption("학생이 쓴 계획을 엑셀로 내려받아 보관·인쇄할 수 있고, 종이에 써 온 계획을 여기서 올려 줄 수도 "
                   "있습니다. 대신 올린 계획은 학생 화면에서 '작성 중'으로 열리고, 확정은 학생이 직접 합니다.")
        _download_excel("📥 이 학생의 학습플랜 엑셀 내려받기",
                        wkex.template_bytes(weekly_plan["cells"], week),
                        wkex.file_name(week), f"adm_xlsx_dl_{gen}")
        upload = st.file_uploader("작성한 학습플랜 엑셀(.xlsx)", type=["xlsx"], key=f"adm_xlsx_up_{gen}")
        if upload is None:
            return
        parsed = wkex.parse_plan_workbook(upload.getvalue())
        for error in parsed["errors"]:
            st.error(error)
        if parsed["errors"]:
            return
        for notice in parsed["notices"]:
            st.warning(notice)
        new_cells = parsed["cells"] or wk.default_cells()
        st.dataframe(wk.editor_frame(new_cells), width="stretch")
        diff = wkex.diff_cells(weekly_plan["cells"], new_cells)
        st.markdown(f"<div class='hint'>학생의 지금 계획과 견주면 — <b>{wkex.diff_text(diff)}</b></div>",
                    unsafe_allow_html=True)
        confirm = st.checkbox(
            f"{student['name']} 학생의 {ps.week_label(week)} 주 계획을 이 내용으로 바꿉니다(되돌릴 수 없음)",
            key=f"adm_xlsx_confirm_{gen}")
        if st.button("이 내용으로 학생 계획 바꾸기(작성 중으로 저장)",
                     type="primary" if confirm else "secondary", width="stretch",
                     disabled=not confirm, key=f"adm_xlsx_apply_{gen}"):
            weekly_plan["cells"] = new_cells
            weekly_plan["status"] = wk.STATUS_DRAFT
            weekly_plan["confirmed_at"] = ""
            plan["weekly"] = weekly_plan
            store.save_plan(student["id"], ps.week_start(week), plan)
            st.session_state["admin_excel_gen"] = gen + 1
            _flash(f"{student['name']} 학생의 {ps.week_label(week)} 주 계획을 바꿨습니다 — "
                   f"{wkex.diff_text(diff)}. 학생이 확인한 뒤 자기 화면에서 확정합니다.")
            st.rerun()


def _roster(store, all_students) -> None:
    st.markdown("<div class='section-title'>표준 명부 양식</div>", unsafe_allow_html=True)
    st.caption("이름 · 학교 · 학년 · 반 · 휴대폰 뒤 4자리 · 비고 순서입니다. 뒤 4자리는 학생 본인확인에 쓰입니다.")
    st.download_button("📥 명부 양식(.xlsx) 내려받기", data=excel_service.roster_template_bytes(),
                       file_name="인재관_학생명부_양식.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       key="roster_template_download")

    st.markdown("<div class='section-title'>명부 엑셀 올리기 (여러 명 한꺼번에)</div>", unsafe_allow_html=True)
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
            message = f"엑셀 명부 저장 완료 — 추가 {result['added']}명 · 갱신 {result['updated']}명"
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

    _manual_add(store)
    _roster_table(all_students)
    _delete_student(store, all_students)


def _manual_add(store) -> None:
    """학생 한 명 수기 등록 — `✅ 확인`을 눌러야 저장된다(엑셀 없이)."""
    gen = _roster_gen()
    st.markdown("<div class='section-title'>학생 한 명 수기 등록</div>", unsafe_allow_html=True)
    st.caption("엑셀 없이 한 명씩 등록합니다. 이름과 휴대폰 뒤 4자리는 꼭 채우고, "
               "나머지는 비워도 됩니다(엑셀 명부와 같은 칸).")
    with st.form(f"roster_manual_add_{gen}"):
        left, right = st.columns([1, 1.4])
        name = left.text_input("이름 *", key=f"manual_name_{gen}", placeholder="예: 홍길동")
        school = right.text_input("학교", key=f"manual_school_{gen}", placeholder="예: 횡성고등학교")
        c1, c2, c3 = st.columns(3)
        grade = c1.text_input("학년", key=f"manual_grade_{gen}", placeholder="예: 고1")
        class_no = c2.text_input("반", key=f"manual_class_{gen}", placeholder="예: 1-3")
        phone4 = c3.text_input("휴대폰 뒤 4자리 *", key=f"manual_phone4_{gen}", placeholder="예: 5678")
        note = st.text_input("비고", key=f"manual_note_{gen}", placeholder="선택")
        submitted = st.form_submit_button("✅ 확인 — 이 학생 명부에 등록", type="primary", width="stretch")
    if not submitted:
        return
    try:
        saved = store.add_student({"name": name, "school": school, "grade": grade,
                                   "class_no": class_no, "phone4": phone4, "note": note})
    except (ValueError, RuntimeError) as exc:
        st.error(f"등록하지 않았습니다. {exc}")
        return
    _bump_roster_gen()
    where = " ".join(x for x in (saved["school"], saved["grade"], saved["class_no"]) if x)
    who = f"{saved['name']}({where})" if where else saved["name"]
    _flash(f"수기 등록 완료 — {who}. 학생은 이제 '이름 + 뒤 4자리'로 앱에 들어옵니다.")
    st.rerun()


def _roster_table(all_students) -> None:
    st.markdown("<div class='section-title'>등록된 학생</div>", unsafe_allow_html=True)
    if not all_students:
        st.info("아직 명부가 비어 있습니다. 위에서 엑셀을 올리거나 한 명씩 등록해 주세요.")
        return
    active = [s for s in all_students if s["active"]]
    st.markdown(f"<div class='hint'>명부 <b>{len(all_students)}명</b> · 앱에 보이는 학생 "
                f"<b>{len(active)}명</b> · 숨김 {len(all_students) - len(active)}명</div>",
                unsafe_allow_html=True)
    st.dataframe([{"이름": s["name"], "학교": s["school"], "학년": s["grade"], "반": s["class_no"],
                   "뒤 4자리": "****" + s["phone4"] if s["phone4"] else "없음",
                   "비고": s["note"], "상태": "사용 중" if s["active"] else "숨김"}
                  for s in all_students], width="stretch", hide_index=True)
    st.caption("학생은 앱 첫 화면에서 '이름 + 휴대폰 뒤 4자리'로 들어옵니다. "
               "뒤 4자리가 겹치는 학생이 있으면 본인확인이 되지 않으니 확인해 주세요.")
    dupes = {}
    for s in all_students:
        dupes.setdefault((normalize_name(s["name"]), s["phone4"]), []).append(s["name"])
    clashes = [names for names in dupes.values() if len(names) > 1]
    if clashes:
        st.warning("이름과 뒤 4자리가 같은 학생이 있습니다: " + ", ".join("/".join(c) for c in clashes))


def _delete_student(store, all_students) -> None:
    """학생 개별 삭제 — 고르고 → 동의 체크 → `삭제 확인` 두 단계로 지운다."""
    gen = _roster_gen()
    st.markdown("<div class='section-title'>학생 개별 삭제</div>", unsafe_allow_html=True)
    if not all_students:
        st.caption("지울 학생이 없습니다.")
        return
    labels = {}
    for s in all_students:
        where = " ".join(x for x in (s["school"], s["grade"], s["class_no"]) if x)
        label = f"{s['name']} · {where}" if where else s["name"]
        labels[s["id"]] = label + ("" if s["active"] else " (숨김)")
    picked = st.selectbox("지울 학생", list(labels), index=None, format_func=lambda i: labels[i],
                          key=f"roster_delete_pick_{gen}", placeholder="학생을 고르세요")
    if not picked:
        st.caption("학생을 고르면 함께 지워지는 기록(플랜·교재·차감·시작/마감)을 먼저 보여 드립니다. "
                   "이름만 목록에서 빼려면 엑셀 업로드의 '숨기기'를 쓰세요.")
        return
    target = next(s for s in all_students if s["id"] == picked)
    counts = store.related_counts(picked)
    parts = [f"{RELATED_LABELS.get(k, k)} {v}건" for k, v in counts.items() if v]
    detail = " · ".join(parts) if parts else "연관 기록 없음"
    where = " ".join(x for x in (target["school"], target["grade"], target["class_no"]) if x)
    st.markdown(
        f"<div class='warn'>🗑️ <b>{btl.esc(target['name'])}</b> ({btl.esc(where or '학교·학년 미기재')}) 학생과 "
        f"아래 기록이 함께 지워집니다 — <b>되돌릴 수 없습니다.</b><br>"
        f"{btl.esc(detail)} · 합계 {sum(counts.values())}건</div>", unsafe_allow_html=True)
    confirm = st.checkbox("위 학생과 기록을 함께 지우는 것에 동의합니다", key=f"roster_delete_confirm_{gen}")
    # 동의 전에는 누를 수 없고(회색), 동의하면 주황 '삭제 확인' 버튼이 된다.
    if st.button("🗑️ 삭제 확인 — 선택한 학생 지우기", type="primary" if confirm else "secondary",
                 width="stretch", disabled=not confirm, key=f"roster_delete_btn_{gen}"):
        try:
            result = store.delete_student(picked)
        except (ValueError, RuntimeError) as exc:
            st.error(f"지우지 못했습니다. {exc}")
            return
        _bump_roster_gen()
        left = len(store.list_students(active_only=False))
        _flash(f"삭제 완료 — {result['student']['name']} 학생을 명부에서 지웠습니다"
               f"(연관 기록 {result['total']}건 함께 정리 · 남은 명부 {left}명).")
        st.rerun()
