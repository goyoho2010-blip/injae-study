"""인재관 9to10 v3.7 — 횡성인재육성관 고등부 자습 관리 앱(독립 앱).

실행: streamlit run app.py
학생: 기본 주소 → 이름 + 휴대폰 뒤 4자리 → 주간 자기주도 학습 플랜(엑셀형)·오늘 학습 시작/마감·교과 병
원장님·강사: `?mode=admin` 또는 화면 아래 '관리자 접속' → APP_PASSWORD → 조회 전용
설명회 참석 신청: `?mode=seminar`(로그인 없음) · 명단 `?mode=seminar_admin`(관리자 암호) 또는 관리자 화면의 설명회 탭
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import streamlit as st

import access_gate as gate
import admin_view
import seminar as sm
import seminar_view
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


# Store 구현이 바뀌면 올리는 버전. Streamlit Cloud가 프로세스를 재시작하지 않고 코드만
# 핫리로드할 때 @st.cache_resource가 이전 버전 Store 인스턴스를 그대로 돌려주면
# 새로 추가된 메서드 호출에서 AttributeError가 난다(v3.5 overview_bundle 사고).
# 캐시 키에 버전과 storage.py 내용 지문을 함께 넣어 코드가 바뀌면 자동으로 캐시가 무효화된다.
STORE_SCHEMA_VERSION = "v3.7"


def _store_version() -> str:
    try:
        digest = hashlib.sha1((Path(__file__).parent / "storage.py").read_bytes()).hexdigest()[:10]
    except OSError:
        digest = ""
    return f"{STORE_SCHEMA_VERSION}-{digest}"


@st.cache_resource(show_spinner=False)
def get_store(url: str, key: str, data_dir: str, version: str) -> Store:
    # 주의: 인자 이름을 `_version`처럼 밑줄로 시작하면 Streamlit이 캐시 키에서 제외하고,
    # 값을 넘기지 않으면 기본값도 키에 들어가지 않는다. 그래서 필수 인자 `version`으로 받는다.
    return Store(url=url, key=key, data_dir=data_dir)


def main() -> None:
    mode = str(st.query_params.get("mode") or "").strip().lower()
    page_title = APP_TITLE
    if mode == gate.ROUTE_SEMINAR:
        page_title = f"{sm.TITLE} 참석 신청"
    elif mode == gate.ROUTE_SEMINAR_ADMIN:
        page_title = f"{sm.TITLE} 신청 명단"
    st.set_page_config(page_title=page_title, page_icon="🫙", layout="wide",
                       initial_sidebar_state="collapsed")
    theme.inject(st)

    store_args = (_secret("SUPABASE_URL"), _secret("SUPABASE_KEY"), str(DATA_DIR))
    store_version = _store_version()
    store = get_store(*store_args, version=store_version)
    if not (hasattr(store, "overview_bundle") and hasattr(store, "plans_bulk")):
        # 핫리로드 직후 캐시에 남은 이전 버전 Store 인스턴스 — 캐시를 비우고 새로 만든다.
        get_store.clear()
        store = get_store(*store_args, version=store_version)
    app_password = _secret("APP_PASSWORD")

    route = gate.decide_route(mode, gate.is_admin_authenticated())

    if route == gate.ROUTE_SEMINAR:
        # 설명회 참석 신청 — 피클을 쓰지 않는 학생·학부모용. 로그인 없이 자기 신청만 제출한다.
        seminar_view.render_apply(store)
        return

    if route in (gate.ROUTE_ADMIN, gate.ROUTE_SEMINAR_ADMIN):
        if not gate.is_admin_authenticated():
            gate.render_admin_password_gate(app_password)
            return
        _sidebar(store, student=None, is_admin=True)
        if route == gate.ROUTE_SEMINAR_ADMIN:
            seminar_view.render_admin(store, standalone=True)
        else:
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
        st.caption("9 to 10 v3.7 · 정규 09:00~22:50")
        st.caption("자기주도 학습 플랜 → 교과 병 → 학습 마감.")


if __name__ == "__main__":
    main()
