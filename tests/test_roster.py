"""명부 수기 등록 — 입력 검증(이름·뒤 4자리 형식)과 중복 안내."""

from __future__ import annotations

import pytest

import roster_service as rs


def _row(**extra):
    row = {"name": "홍길동", "school": "횡성고", "grade": "고1", "class_no": "1-3",
           "phone4": "1234", "note": ""}
    row.update(extra)
    return row


def test_clean_input_keeps_same_fields_as_excel_roster():
    row = rs.clean_input({"name": "  홍  길동 ", "school": " 횡성고 ", "grade": "고1",
                          "class_no": "1-3", "phone4": " 1234 ", "note": " 주말 "})
    assert row == {"name": "홍 길동", "school": "횡성고", "grade": "고1",
                   "class_no": "1-3", "phone4": "1234", "note": "주말"}


def test_optional_fields_may_be_empty():
    row = rs.clean_input({"name": "김인재", "phone4": "5678"})
    assert row["school"] == "" and row["grade"] == "" and row["class_no"] == ""
    assert row["phone4"] == "5678"


@pytest.mark.parametrize("phone4, needle", [
    ("", "뒤 4자리를 적어"),
    ("12", "숫자 4자리"),
    ("12a4", "숫자 4자리"),
    ("12345", "뒤 4자리만"),
    ("010-1234-5678", "뒤 4자리만"),
])
def test_last4_format_errors_are_explained(phone4, needle):
    with pytest.raises(ValueError) as info:
        rs.clean_input(_row(phone4=phone4))
    assert needle in str(info.value)


def test_full_phone_number_error_shows_the_last4():
    with pytest.raises(ValueError) as info:
        rs.clean_input(_row(phone4="010-5678-9012"))
    assert "9012" in str(info.value)


def test_name_is_required():
    with pytest.raises(ValueError) as info:
        rs.clean_input(_row(name="   "))
    assert "이름" in str(info.value)


def test_long_name_is_rejected_and_long_note_is_trimmed():
    with pytest.raises(ValueError):
        rs.clean_input(_row(name="가" * (rs.MAX_LEN["name"] + 1)))
    row = rs.clean_input(_row(note="메모" * 40))
    assert len(row["note"]) == rs.MAX_LEN["note"]


def test_duplicate_same_name_and_school_is_explained():
    existing = [{"name": "홍길동", "school": "횡성고", "grade": "고1", "class_no": "1-3", "phone4": "1234"}]
    message = rs.duplicate_message(existing, rs.clean_input(_row(phone4="9999")))
    assert "이미 명부에 있는 학생" in message
    assert "홍길동" in message and "1-3" in message


def test_duplicate_name_and_last4_blocks_login_clash():
    existing = [{"name": "홍길동", "school": "횡성여고", "grade": "고2", "class_no": "2-1", "phone4": "1234"}]
    message = rs.duplicate_message(existing, rs.clean_input(_row(school="다른고")))
    assert "뒤 4자리가 같은" in message


def test_same_name_other_school_and_last4_is_allowed():
    existing = [{"name": "홍길동", "school": "횡성고", "grade": "고1", "class_no": "1-3", "phone4": "1234"}]
    cleaned = rs.clean_input(_row(school="다른고", phone4="9999"))
    assert rs.duplicate_message(existing, cleaned) == ""


def test_same_last4_other_name_is_allowed():
    existing = [{"name": "김인재", "school": "횡성고", "grade": "고1", "class_no": "1-3", "phone4": "1234"}]
    cleaned = rs.clean_input(_row(name="홍길동", school=""))
    assert rs.duplicate_message(existing, cleaned) == ""
