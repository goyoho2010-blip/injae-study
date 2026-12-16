"""설명회 참석 신청 화면.

- 학생·학부모용 `?mode=seminar`: 로그인 없이 회차를 고르고 이름(+선택 메모)을 적어 제출한다.
  제출 뒤에는 **본인 신청 완료 확인만** 보이고 다른 신청자의 이름은 보이지 않는다.
- 원장님용 `?mode=seminar_admin`(관리자 암호) · `?mode=admin` → `📋 설명회 신청` 탭:
  회차별 인원·전체 명단 표·복사용 텍스트·CSV 내려받기·개별 삭제·명단 전체 삭제(1회용 정리).
"""

from __future__ import annotations

import streamlit as st

import brand
import seminar as sm
from bottle import esc

SEMINAR_DONE = "seminar_done"
SEMINAR_FLASH = "seminar_flash"
SEMINAR_ADMIN_GEN = "seminar_admin_gen"     # 삭제 뒤 선택칸·동의 체크를 새로 그리는 번호

# 히어로 배너의 줄은 화면에서 직접 정한다. 모바일 카톡 인앱 브라우저에서
# '설명 / 회', '접수됩 / 니다.'처럼 낱말 중간에서 꺾이던 것을 막는다.
HERO_TITLE_LINES = ("겨울방학 자기주도", "학습플랜 설명회")
# 학년마다 설명회 내용이 조금씩 다르므로, 학년(회차)과 이름을 적어 저장하라고 안내한다.
HERO_SUB_LINES = ("학년마다 내용이 조금 다릅니다.", "본인 학년과 이름을 쓰고 저장하세요.")
APPLY_BUTTON = "✅ 참석 신청 저장"


def _hero_lines(lines: tuple[str, ...]) -> str:
    """줄 목록을 escape해 <br>로 이어 붙인다(제목·안내 문구 공통)."""
    return "<br>".join(esc(line) for line in lines)


# ── 학생·학부모용 ────────────────────────────────────────────────────
def render_apply(store) -> None:
    """참석 신청 화면(로그인 없음). 주소: `?mode=seminar`."""
    st.markdown(brand.brand_bar_html(), unsafe_allow_html=True)
    st.markdown(
        "<div class='login-hero'>"
        f"<div class='lh-kicker'>{esc(sm.ORGANIZER)} · 겨울방학</div>"
        f"<h2>{_hero_lines(HERO_TITLE_LINES)}</h2>"
        f"<div class='lh-sub'>{_hero_lines(HERO_SUB_LINES)}</div>"
        "</div>",
        unsafe_allow_html=True)

    done = st.session_state.get(SEMINAR_DONE)
    if done:
        _render_done(done)
        return

    st.markdown("<div class='section-title'>참석 신청</div>", unsafe_allow_html=True)
    with st.form("seminar_apply_form"):
        grade = st.radio(
            "참석 회차 (본인 학년)", options=list(sm.GRADES),
            format_func=sm.grade_label, index=None, key="seminar_grade")
        name = st.text_input("이름", key="seminar_name", max_chars=sm.NAME_MAX,
                             placeholder="예: 홍길동 (학생 또는 학부모)")
        note = st.text_input("메모 (선택)", key="seminar_note", max_chars=sm.NOTE_MAX,
                             placeholder="예: 학부모 동반, 횡성고, 연락처 등")
        submitted = st.form_submit_button(APPLY_BUTTON, type="primary", width="stretch")
    if not submitted:
        return
    try:
        saved = store.add_seminar_application(grade, name=name, note=note)
    except ValueError as exc:
        st.error(str(exc))
        return
    st.session_state[SEMINAR_DONE] = {
        "name": saved["name"], "grade": saved["grade"],
        "note": saved["note"], "label": saved["session_label"],
    }
    st.rerun()


def _render_done(done: dict) -> None:
    """신청 완료 확인 — 본인 신청 내용만 보여 준다(다른 신청자 이름은 없다)."""
    st.markdown(
        "<div class='notice n-ok'><b>✅ 참석 신청이 접수되었습니다</b>"
        f"<span>{esc(sm.TITLE)}</span></div>",
        unsafe_allow_html=True)
    note = str(done.get("note") or "")
    st.markdown(
        "<div class='panel'>"
        "<div style='font-size:12px;color:#64748b;font-weight:800'>신청 내용</div>"
        f"<div style='font-size:22px;font-weight:900;color:#0f172a;margin-top:4px'>{esc(done.get('name'))}</div>"
        f"<div style='font-size:15px;font-weight:800;color:#1d4ed8;margin-top:2px'>"
        f"{esc(done.get('label') or sm.grade_label(done.get('grade')))}</div>"
        + (f"<div style='font-size:13px;color:#475569;margin-top:4px'>메모: {esc(note)}</div>" if note else "")
        + "</div>",
        unsafe_allow_html=True)
    st.caption("신청 명단은 원장님이 확인합니다. 이 화면을 닫으시면 됩니다.")
    if st.button("다른 참석자 신청하기", key="seminar_apply_again", width="stretch"):
        st.session_state.pop(SEMINAR_DONE, None)
        st.rerun()


# ── 원장님용 ─────────────────────────────────────────────────────────
def _flash(message: str, kind: str = "success") -> None:
    st.session_state[SEMINAR_FLASH] = (kind, message)


def _show_flash() -> None:
    item = st.session_state.pop(SEMINAR_FLASH, None)
    if item:
        kind, message = item
        getattr(st, kind, st.info)(message)


def _gen() -> int:
    return int(st.session_state.get(SEMINAR_ADMIN_GEN) or 0)


def _bump_gen() -> None:
    st.session_state[SEMINAR_ADMIN_GEN] = _gen() + 1


def render_admin(store, standalone: bool = False) -> None:
    """설명회 신청 명단 — ?mode=seminar_admin(standalone) 또는 관리자 탭 안."""
    if standalone:
        st.markdown(
            "<div class='login-hero'>"
            f"<div class='lh-kicker'>{esc(sm.ORGANIZER)}</div>"
            f"<h2>📋 {esc(sm.TITLE)} 신청 명단</h2>"
            "<div class='lh-sub'>회차별 인원과 신청자 명단을 확인하고, 1회용 정리가 끝나면 전체 삭제합니다.</div>"
            "</div>",
            unsafe_allow_html=True)
        st.markdown(
            "<div class='hint'>관리자 전체 화면: <a href='?mode=admin'>?mode=admin</a> · "
            "학생 신청 링크: <a href='?mode=seminar'>?mode=seminar</a></div>",
            unsafe_allow_html=True)
    else:
        st.markdown("<div class='section-title'>📋 설명회 참석 신청 명단</div>", unsafe_allow_html=True)
        st.caption(f"{esc(sm.TITLE)} · 학생·학부모가 링크(?mode=seminar)로 직접 신청한 명단입니다. "
                   "1회용 행사라 정리가 끝나면 아래 '명단 전체 삭제'로 지우면 됩니다.")
    _show_flash()

    apps = store.list_seminar_applications()
    counts = sm.count_by_session(apps)

    st.markdown("<div class='section-title'>회차별 신청 인원</div>", unsafe_allow_html=True)
    cols = st.columns(len(counts) + 1)
    cols[0].metric("전체 신청", f"{len(apps)}명")
    for col, item in zip(cols[1:], counts):
        col.metric(item["label"], f"{item['count']}명")

    st.markdown("<div class='section-title'>학생·학부모 신청 링크</div>", unsafe_allow_html=True)
    st.code(sm.APPLY_URL, language=None)
    st.caption("이 주소를 카톡으로 보내면 피클을 쓰지 않는 학생·학부모도 로그인 없이 바로 신청합니다.")

    if not apps:
        st.info("아직 설명회 참석 신청이 없습니다. 위 신청 링크를 학생·학부모께 보내 주세요.")
        return

    st.markdown("<div class='section-title'>신청자 명단</div>", unsafe_allow_html=True)
    st.caption("신청한 순서대로 보여 줍니다. 신청시각은 한국 시각입니다.")
    st.dataframe(
        [{"회차": a["session_label"], "이름": a["name"], "메모": a["note"],
          "신청시각": sm.format_created(a["created_at"])} for a in apps],
        width="stretch", hide_index=True)

    st.markdown("<div class='section-title'>복사용 텍스트</div>", unsafe_allow_html=True)
    st.caption("오른쪽 복사 아이콘을 눌러 카톡·문자에 그대로 붙여 넣을 수 있습니다.")
    st.code(sm.export_text(apps), language=None)

    data = sm.csv_bytes(apps)
    try:
        st.download_button("📥 신청 명단 CSV 내려받기", data=data, file_name=sm.CSV_FILE_NAME,
                           mime="text/csv", key="seminar_csv_download", width="stretch")
    except TypeError:      # width를 모르는 예전 Streamlit
        st.download_button("📥 신청 명단 CSV 내려받기", data=data, file_name=sm.CSV_FILE_NAME,
                           mime="text/csv", key="seminar_csv_download")

    gen = _gen()
    st.markdown("<div class='section-title'>개별 삭제</div>", unsafe_allow_html=True)
    labels = {a["id"]: f"{a['name']} · {a['session_label']}" + (f" · {a['note']}" if a["note"] else "")
              for a in apps}
    picked = st.selectbox("지울 신청", list(labels), index=None, format_func=lambda i: labels[i],
                          key=f"seminar_delete_pick_{gen}", placeholder="신청을 고르세요")
    if picked and st.button("🗑️ 선택한 신청 삭제", key=f"seminar_delete_btn_{gen}", width="stretch"):
        try:
            removed = store.delete_seminar_application(picked)
        except (ValueError, RuntimeError) as exc:
            st.error(f"지우지 못했습니다. {exc}")
        else:
            _bump_gen()
            _flash(f"삭제 완료 — {removed['name']} ({removed['session_label']}) 신청을 명단에서 지웠습니다.")
            st.rerun()

    st.markdown("<div class='section-title'>명단 전체 삭제 (1회용 정리)</div>", unsafe_allow_html=True)
    st.markdown(
        f"<div class='warn'>설명회가 끝나 1회용으로 받은 명단을 정리할 때 누릅니다. "
        f"<b>신청 {len(apps)}건이 모두 지워지고 되돌릴 수 없습니다.</b> "
        f"9 to 10 학생 명부와 학습 기록은 그대로 남습니다.</div>",
        unsafe_allow_html=True)
    confirm = st.checkbox("설명회 신청 명단 전체를 지우는 것에 동의합니다",
                          key=f"seminar_clear_confirm_{gen}")
    if st.button("🧹 명단 전체 삭제", type="primary" if confirm else "secondary",
                 width="stretch", disabled=not confirm, key=f"seminar_clear_btn_{gen}"):
        removed = store.clear_seminar_applications()
        _bump_gen()
        _flash(f"명단 전체 삭제 완료 — 설명회 신청 {removed}건을 지웠습니다. "
               "9 to 10 학생 명부는 그대로입니다.")
        st.rerun()
