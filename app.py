"""인재관 9to10 v3.1 — 횡성인재육성관 고등부 자습 관리 앱(독립 앱).

실행: streamlit run app.py
학생: 기본 주소 → 이름 + 휴대폰 뒤 4자리 → 주간 자기주도 학습 플랜(엑셀형)·오늘 학습 시작/마감·교과 병
원장님·강사: `?mode=admin` 또는 화면 아래 '관리자 접속' → APP_PASSWORD → 조회 전용
"""

from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

import access_gate as gate
import admin_view
import student_view
import theme
from storage import Store

APP_TITLE = "인재관 9to10"
DATA_DIR = Path(os.environ.get("INJAE_DATA_DIR", Path(__file__).parent / "data"))


def _secret(name: str, default: str = "") -> str:
    """st.secrets → 환경변수 순서로 읽는다(로컬 실행에서 secrets 파일이 없어도 동작)."""
    try:
        value = st.secrets.get(name)
    except Exception:  # noqa: BLE001 - secrets 파일이 없을 때
        value = None
    if value is None or value == "":
        value = os.environ.get(name, default)
    return str(value or "").strip()


@st.cache_resource(show_spinner=False)
def get_store(url: str, key: str, data_dir: str) -> Store:
    return Store(url=url, key=key, data_dir=data_dir)


def main() -> None:
    st.set_page_config(page_title=APP_TITLE, page_icon="🫙", layout="wide",
                       initial_sidebar_state="collapsed")
    theme.inject(st)

    store = get_store(_secret("SUPABASE_URL"), _secret("SUPABASE_KEY"), str(DATA_DIR))
    app_password = _secret("APP_PASSWORD")

    mode = st.query_params.get("mode")
    route = gate.decide_route(mode, gate.is_admin_authenticated())

    if route == gate.ROUTE_ADMIN:
        if not gate.is_admin_authenticated():
            gate.render_admin_password_gate(app_password)
            return
        _sidebar(store, student=None, is_admin=True)
        admin_view.render(store)
        return

    student = gate.current_student(store)
    if student:
        _sidebar(store, student=student, is_admin=False)
        student_view.render(store, student)
        return

    gate.render_student_login(store)
    if route != gate.ROUTE_STUDENT:
        gate.render_admin_access_expander(app_password)
    if store.mode != "Supabase":
        st.caption(f"저장 모드: {store.mode} · 실서버(수파베이스) 설정은 README를 보세요.")


def _sidebar(store, student: dict | None, is_admin: bool) -> None:
    with st.sidebar:
        st.markdown(f"### 🫙 {APP_TITLE}")
        if student:
            st.markdown(f"**{student['name']}**  \n{student.get('school', '')} "
                        f"{student.get('grade', '')} {student.get('class_no', '')}")
        elif is_admin:
            st.markdown("**원장님 화면**  \n조회 전용")
        st.caption(f"저장: {store.mode}")
        if student and st.button("나가기", key="sidebar_logout", use_container_width=True):
            gate.logout()
            st.rerun()
        st.divider()
        st.caption("9 to 10 v3.1 · 정규 09:00~22:50")
        st.caption("자기주도 학습 플랜 → 교과 병 → 학습 마감.")


if __name__ == "__main__":
    main()
