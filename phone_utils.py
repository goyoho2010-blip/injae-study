"""휴대폰 뒤 4자리 본인확인 유틸(학습NAVI 방식 그대로).

명부에는 뒤 4자리만 저장한다(전체 번호를 저장하지 않는다).
학생이 `5678`, `1234-5678`, `010-1234-5678` 중 무엇으로 입력해도 마지막 4자리로 비교한다.
"""

from __future__ import annotations

import re
from typing import Any

VERIFY_DIGITS = 4
_NON_DIGIT = re.compile(r"[^0-9]")


def _strip_float(text: str) -> str:
    body = text.strip()
    if body.endswith(".0") and body[:-2].isdigit():
        return body[:-2]
    return body


def digits_only(value: Any) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, float):
        if value != value:  # NaN
            return ""
        if value.is_integer():
            value = int(value)
        else:
            return _NON_DIGIT.sub("", str(value))
    if isinstance(value, str):
        value = _strip_float(value)
    return _NON_DIGIT.sub("", str(value))


def normalize_last4(value: Any) -> str:
    """비교 기준값: 숫자만 남긴 뒤 마지막 4자리."""
    digits = digits_only(value)
    return digits[-VERIFY_DIGITS:] if digits else ""


def only_last4(value: Any) -> str:
    """저장용: 항상 정확히 4자리. 4자리가 아니면 빈 문자열(명부 오류로 본다)."""
    digits = digits_only(value)
    return digits[-VERIFY_DIGITS:] if len(digits) >= VERIFY_DIGITS else ""


def mask_last4(value: Any) -> str:
    key = only_last4(value)
    return f"****{key}" if key else ""


def last4_matches(stored: Any, entered: Any) -> bool:
    stored_key, entered_key = normalize_last4(stored), normalize_last4(entered)
    if not stored_key or not entered_key:
        return False
    return stored_key == entered_key


def normalize_name(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or "")).strip()
