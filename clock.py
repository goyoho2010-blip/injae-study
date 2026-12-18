"""현재 시각 읽기 — 테스트에서 시각을 주입할 수 있게 한 곳에서만 시계를 본다.

- 앱: `clock.now()` — 서버 시간대와 상관없이 **Asia/Seoul(한국) 기준 naive 시각**.
  Streamlit Community Cloud 컨테이너는 UTC로 돌기 때문에 `datetime.now()`를 그대로 쓰면
  한국 시각보다 9시간 이른 값이 찍힌다(v3.7 보정). UTC aware로 읽어 한국 시간대로 바꾼 뒤
  tzinfo를 떼어(naive) 기존 코드의 naive 비교·`.date()`·`.hour`·`.minute`·`isoformat`이 그대로
  동작하게 한다. 표준 라이브러리만 쓴다 — `zoneinfo`의 `Asia/Seoul`, tzdata가 없는 환경
  (윈도 등)은 고정 +09:00으로 폴백한다.
- 시험·시연: 환경변수 `INJAE_FAKE_NOW`(예: `2026-12-14T09:25`)를 두면 그 시각을 쓴다.
  Streamlit 세션에서 `st.session_state["injae_fake_now"]`로도 바꿀 수 있다(설정 화면 없이 코드·테스트용).
  가짜 시각은 시간대 변환 없이 적어 준 값을 그대로 돌려준다(한국 시각으로 적는다).

시각 판정(지각·마감)은 모두 이 now를 받아 계산하므로, 함수에 now를 직접 넣는 테스트는
시계를 건드리지 않아도 된다.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta, timezone

KST_FIXED = timezone(timedelta(hours=9))


def _kst_tz():
    """한국 시간대 — 표준 라이브러리 zoneinfo, 없으면(tzdata 미설치 등) 고정 +09:00."""
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo("Asia/Seoul")
    except Exception:  # noqa: BLE001 - tzdata가 없으면 고정 오프셋으로 폴백
        return KST_FIXED


KST = _kst_tz()


def to_kst(value: datetime) -> datetime:
    """aware datetime(UTC 등) → 한국 시각 naive datetime. naive로 들어오면 UTC로 본다."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(KST).replace(tzinfo=None)


def _system_now() -> datetime:
    """서버 시계(UTC)를 읽어 한국 시각 naive로 돌려준다."""
    return to_kst(datetime.now(timezone.utc))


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
    return _system_now()


def today() -> date:
    return now().date()
