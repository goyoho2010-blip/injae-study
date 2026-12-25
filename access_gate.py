"""진입·본인확인·관리자 암호(학습NAVI와 같은 방식, 앱은 독립).

- 학생: 이름 + 휴대폰 뒤 4자리 → 세션에 본인 id만 남긴다. 비밀번호 발급 없음.
- 원장님: `APP_PASSWORD` → `?mode=admin` 또는 화면 아래 '관리자 접속'.
- `?mode=student`는 관리자 접속 버튼조차 보이지 않게 한다(학생 링크).
- `?mode=seminar`: 설명회 참석 신청(로그인 없음, 피클을 쓰지 않는 학생·학부모용).
- `?mode=seminar_admin`: 관리자 암호 뒤 설명회 신청 명단만 바로 연다.
"""

from __future__ import annotations

import hmac
import threading
import time
from typing import Any

import streamlit as st

import brand
from phone_utils import normalize_last4, normalize_name

ROUTE_STUDENT = "student"
ROUTE_ADMIN = "admin"
ROUTE_STUDENT_FIRST = "student_first"
ROUTE_SEMINAR = "seminar"
ROUTE_SEMINAR_ADMIN = "seminar_admin"

SESSION_STUDENT = "study_student_id"
ADMIN_OK_KEY = "study_admin_ok"
ADMIN_PASSWORD_ERROR = "관리자 암호가 일치하지 않습니다."
ADMIN_PASSWORD_MISSING_ERROR = "관리자 암호가 설정되지 않았습니다. 관리자에게 문의하세요."
ADMIN_ENTRY_LABEL = "🔐 관리자 접속 (원장님용)"
LOGIN_MESSAGES = {
    "empty": "이름과 휴대폰 뒤 4자리를 모두 넣어 주세요.",
    "not_found": "명부에서 찾지 못했습니다. 이름과 뒤 4자리를 원장님께 확인해 주세요.",
    "duplicate": "같은 이름·같은 뒤 4자리가 여러 명입니다. 원장님께 알려 주세요.",
}


def normalize_password(value: Any) -> str:
    return "" if value is None else str(value).strip()


def password_matches(expected: Any, entered: Any) -> bool:
    """관리자 암호 비교(상수 시간, hmac.compare_digest로 시간차 공격 방지)."""
    key = normalize_password(expected)
    if not key:
        return False
    return hmac.compare_digest(key.encode("utf-8"), normalize_password(entered).encode("utf-8"))


# 본인확인 실패 횟수 제한(서버 프로세스 공용, 세션·브라우저를 바꿔도 유지).
# 같은 이름(정규화)에 대해 최근 15분 안에 5회 실패하면 15분 잠근다.
LOGIN_LOCK_WINDOW_SECONDS = 15 * 60
LOGIN_LOCK_DURATION_SECONDS = 15 * 60
LOGIN_LOCK_MAX_FAILS = 5
_LOGIN_FAILURE_LOCK = threading.Lock()


@st.cache_resource(show_spinner=False)
def _login_failure_store() -> dict:
    """서버 프로세스(Streamlit 런타임) 하나에 공유되는 본인확인 실패 기록 저장소.

    {키: {"fails": [실패 시각(epoch 초)...], "locked_until": 잠금 종료 시각(epoch 초)}}
    """
    return {}


def _login_attempt_key(name: Any) -> str:
    return "name:" + normalize_name(name).lower()


def login_lock_remaining_seconds(name: Any) -> int:
    """잠겨 있으면 남은 초(올림), 아니면 0."""
    key = _login_attempt_key(name)
    store = _login_failure_store()
    now = time.time()
    with _LOGIN_FAILURE_LOCK:
        entry = store.get(key)
        if not entry:
            return 0
        locked_until = float(entry.get("locked_until") or 0.0)
        if locked_until > now:
            return int(locked_until - now) + 1
        if locked_until:
            # 잠금이 끝나면 기록을 비워 다시 시도할 수 있게 한다.
            store.pop(key, None)
        return 0


def login_lock_message(remaining_seconds: int) -> str:
    minutes = max(1, (int(remaining_seconds) + 59) // 60)
    return (
        "본인확인 실패가 여러 번 누적되어 일시적으로 잠겼습니다. "
        f"약 {minutes}분 후에 다시 시도해 주세요."
    )


def record_login_failure(name: Any) -> int:
    """실패 1회를 기록한다. 이번 실패로 잠기면 남은 잠금 초를, 아니면 0을 돌려준다."""
    key = _login_attempt_key(name)
    store = _login_failure_store()
    now = time.time()
    with _LOGIN_FAILURE_LOCK:
        entry = store.get(key) or {"fails": [], "locked_until": 0.0}
        fails = [t for t in entry.get("fails", []) if now - float(t) < LOGIN_LOCK_WINDOW_SECONDS]
        fails.append(now)
        entry["fails"] = fails
        if len(fails) >= LOGIN_LOCK_MAX_FAILS:
            entry["locked_until"] = now + LOGIN_LOCK_DURATION_SECONDS
        store[key] = entry
        locked_until = float(entry.get("locked_until") or 0.0)
        locked = int(locked_until - now) + 1 if locked_until > now else 0
        # 오래되어 쓸모없어진 기록은 정리해 메모리가 무한히 늘지 않게 한다.
        if len(store) > 5000:
            for old_key in [
                k
                for k, v in store.items()
                if float(v.get("locked_until") or 0.0) <= now
                and not any(now - float(t) < LOGIN_LOCK_WINDOW_SECONDS for t in v.get("fails", []))
            ]:
                store.pop(old_key, None)
        return locked


def clear_login_failures(name: Any) -> None:
    """본인확인에 성공하면 그 이름의 실패 기록을 초기화한다."""
    store = _login_failure_store()
    with _LOGIN_FAILURE_LOCK:
        store.pop(_login_attempt_key(name), None)


def reset_all_login_failures() -> None:
    """실패 기록을 모두 지운다(테스트·운영 점검용)."""
    store = _login_failure_store()
    with _LOGIN_FAILURE_LOCK:
        store.clear()


def decide_route(query_mode: Any, admin_authenticated: bool) -> str:
    mode = str(query_mode or "").strip().lower()
    if mode == ROUTE_STUDENT:
        return ROUTE_STUDENT
    if mode == ROUTE_SEMINAR:
        return ROUTE_SEMINAR
    if mode == ROUTE_SEMINAR_ADMIN:
        return ROUTE_SEMINAR_ADMIN
    if admin_authenticated or mode == ROUTE_ADMIN:
        return ROUTE_ADMIN
    return ROUTE_STUDENT_FIRST


def authenticate(store, name: Any, last4: Any) -> tuple[dict | None, str]:
    """(학생, 안내문). 성공하면 안내문은 빈 문자열.

    같은 이름(공백 제거)에 대해 최근 15분 안에 5회 실패하면 15분 잠근다
    (서버 프로세스 공용 기록, @st.cache_resource + threading.Lock).
    """
    if not normalize_name(name) or len(normalize_last4(last4)) != 4:
        return None, LOGIN_MESSAGES["empty"]
    remaining = login_lock_remaining_seconds(name)
    if remaining:
        return None, login_lock_message(remaining)
    candidates = store.find_student_candidates(name, last4)
    if not candidates:
        locked_seconds = record_login_failure(name)
        if locked_seconds:
            return None, login_lock_message(locked_seconds)
        return None, LOGIN_MESSAGES["not_found"]
    if len(candidates) > 1:
        return None, LOGIN_MESSAGES["duplicate"]
    clear_login_failures(name)
    return candidates[0], ""


def current_student(store) -> dict | None:
    """세션의 학생 id가 아직 명부에 있으면 그 학생을 돌려준다(아니면 세션을 비운다)."""
    import streamlit as st

    sid = st.session_state.get(SESSION_STUDENT)
    if not sid:
        return None
    student = store.get_student(sid)
    if not student:
        st.session_state.pop(SESSION_STUDENT, None)
    return student


def login(store, name: Any, last4: Any) -> tuple[bool, str]:
    import streamlit as st

    student, message = authenticate(store, name, last4)
    if not student:
        return False, message
    st.session_state[SESSION_STUDENT] = student["id"]
    st.session_state.pop("study_prev_levels", None)
    return True, ""


def logout() -> None:
    import streamlit as st

    for key in (SESSION_STUDENT, "study_prev_levels", "study_week_anchor", "study_month_anchor",
                "study_selected_day", "study_flash"):
        st.session_state.pop(key, None)


def is_admin_authenticated() -> bool:
    import streamlit as st

    return st.session_state.get(ADMIN_OK_KEY) is True


def mark_admin_authenticated() -> None:
    import streamlit as st

    st.session_state[ADMIN_OK_KEY] = True


def render_student_login(store, title: str = "9 to 10", notice: str = "") -> None:
    """학생 본인확인 화면. 통과하면 이어서 학생 화면이 그려진다."""
    import streamlit as st

    st.markdown(brand.brand_bar_html(), unsafe_allow_html=True)
    st.markdown(
        "<div class='login-hero'><div class='lh-kicker'>횡성인재육성관 고등부 · 대성학력개발연구소</div>"
        "<h2>9 to 10 자습 관리</h2><div class='lh-sub'>자기주도 학습 플랜을 세우고, 오늘 공부한 만큼 "
        "교재 병의 남은 분량이 줄어듭니다.</div></div>",
        unsafe_allow_html=True)
    if notice:
        st.info(notice)
    name = st.text_input("이름", key="login_name", placeholder="예: 홍길동")
    last4 = st.text_input("휴대폰 번호 뒤 4자리", key="login_last4", max_chars=8,
                          placeholder="예: 1234", type="password")
    if st.button("들어가기", type="primary", width="stretch", key="login_submit"):
        ok, message = login(store, name, last4)
        if ok:
            st.rerun()
        else:
            st.error(message)
    st.caption("처음이면 원장님이 올린 명부에 내 이름과 뒤 4자리가 있어야 합니다.")


def render_admin_password_gate(expected_password: Any) -> None:
    import streamlit as st

    st.markdown("<div class='login-hero'><h2>9 to 10 · 원장님 화면</h2>"
                "<div class='lh-sub'>학생 기록을 조회합니다 · 9 to 10 v3.7</div></div>", unsafe_allow_html=True)
    if not normalize_password(expected_password):
        # 암호가 비어 있으면 관리자 화면을 열지 않고 닫는 쪽(fail-closed)으로 막는다.
        st.error(ADMIN_PASSWORD_MISSING_ERROR)
        st.stop()
    with st.form("study_admin_gate"):
        entered = st.text_input("관리자 암호", type="password", key="study_admin_pw")
        submitted = st.form_submit_button("🔐 관리자 화면 열기", type="primary", width="stretch")
    if submitted:
        if password_matches(expected_password, entered):
            mark_admin_authenticated()
            st.rerun()
        else:
            st.error(ADMIN_PASSWORD_ERROR)
    st.stop()


def render_admin_access_expander(expected_password: Any) -> None:
    import streamlit as st

    st.divider()
    with st.expander(ADMIN_ENTRY_LABEL):
        st.caption("원장님만 여세요. 학생은 이 칸을 열 필요가 없습니다.")
        if not normalize_password(expected_password):
            st.error(ADMIN_PASSWORD_MISSING_ERROR)
            return
        with st.form("study_admin_access"):
            entered = st.text_input("관리자 암호", type="password", key="study_admin_access_pw")
            submitted = st.form_submit_button("🔐 관리자 화면 열기", type="primary", width="stretch")
        if submitted:
            if password_matches(expected_password, entered):
                mark_admin_authenticated()
                st.rerun()
            else:
                st.error(ADMIN_PASSWORD_ERROR)
