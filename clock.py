"""현재 시각 읽기 — 테스트에서 시각을 주입할 수 있게 한 곳에서만 시계를 본다.

- 앱: `clock.now()` (기기 시각, Asia/Seoul)
- 시험·시연: 환경변수 `INJAE_FAKE_NOW`(예: `2026-12-14T09:25`)를 두면 그 시각을 쓴다.
  Streamlit 세션에서 `st.session_state["injae_fake_now"]`로도 바꿀 수 있다(설정 화면 없이 코드·테스트용).

시각 판정(지각·마감)은 모두 이 now를 받아 계산하므로, 함수에 now를 직접 넣는 테스트는
시계를 건드리지 않아도 된다.
"""

from __future__ import annotations

import os
from datetime import date, datetime


def now() -> datetime:
    override = os.environ.get("INJAE_FAKE_NOW", "").strip()
    if override:
        try:
            return datetime.fromisoformat(override.replace("/", "-"))
        except ValueError:
            pass
    try:  # Streamlit 세션 주입(테스트 도구용)
        import streamlit as st

        raw = st.session_state.get("injae_fake_now")
        if raw:
            return raw if isinstance(raw, datetime) else datetime.fromisoformat(str(raw))
    except Exception:  # noqa: BLE001 - Streamlit 밖(순수 함수 시험)에서는 무시
        pass
    return datetime.now()


def today() -> date:
    return now().date()
