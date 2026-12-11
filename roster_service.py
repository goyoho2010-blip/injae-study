"""명부 수기 등록 입력 검증 — 엑셀 명부와 **같은 칸**을 쓴다.

칸: 이름 · 학교 · 학년 · 반 · 휴대폰 뒤 4자리 · 비고
- 이름과 뒤 4자리는 필수, 나머지는 비워도 된다(엑셀 양식과 같은 규칙).
- 뒤 4자리는 **숫자 4자리**만 받는다. 전체 번호를 붙여 넣으면 뒤 4자리를 알려 주고 다시 받는다
  (조용히 잘라 저장하면 010-… 의 앞자리가 저장되는 사고가 난다).
- 같은 이름·같은 학교가 이미 있으면 '이미 있는 학생', 이름과 뒤 4자리가 겹치면
  '본인확인이 안 되는 학생'으로 안내한다(둘 다 저장하지 않는다).
"""

from __future__ import annotations

from typing import Any, Mapping

from phone_utils import digits_only, normalize_name

FIELDS = ("name", "school", "grade", "class_no", "phone4", "note")
LABELS = {"name": "이름", "school": "학교", "grade": "학년", "class_no": "반",
          "phone4": "휴대폰 뒤 4자리", "note": "비고"}
MAX_LEN = {"name": 20, "school": 30, "grade": 10, "class_no": 10, "note": 60}
VERIFY_DIGITS = 4


def _text(value: Any) -> str:
    """앞뒤·겹친 공백을 정리한다(엑셀 파서와 같은 결과)."""
    return " ".join(str(value or "").split())


def _where(student: Mapping) -> str:
    parts = _text(student.get("school")), _text(student.get("grade")), _text(student.get("class_no"))
    text = " ".join(part for part in parts if part)
    return text or "학교·학년 미기재"


def clean_input(data: Mapping) -> dict:
    """수기 등록 입력 → 저장용 dict. 잘못된 값이면 ValueError(그대로 보여 줄 안내문)."""
    row = {field: _text((data or {}).get(field)) for field in FIELDS}

    if not row["name"]:
        raise ValueError("이름을 적어 주세요.")
    if len(row["name"]) > MAX_LEN["name"]:
        raise ValueError(f"이름은 {MAX_LEN['name']}자까지 적을 수 있습니다. 입력한 이름: {row['name']}")
    for field in ("school", "grade", "class_no"):
        if len(row[field]) > MAX_LEN[field]:
            raise ValueError(f"{LABELS[field]}은(는) {MAX_LEN[field]}자까지 적을 수 있습니다.")
    if len(row["note"]) > MAX_LEN["note"]:
        row["note"] = row["note"][:MAX_LEN["note"]]

    digits = digits_only(data.get("phone4") if data else None)
    if not digits:
        raise ValueError("휴대폰 뒤 4자리를 적어 주세요. 학생이 앱에 들어올 때 쓰는 값입니다.")
    if len(digits) > VERIFY_DIGITS:
        raise ValueError(
            f"휴대폰 번호는 뒤 4자리만 적어 주세요(입력한 번호의 뒤 4자리: {digits[-VERIFY_DIGITS:]}).")
    if len(digits) < VERIFY_DIGITS:
        raise ValueError("휴대폰 뒤 4자리는 숫자 4자리로 적어 주세요(예: 5678).")
    row["phone4"] = digits

    return row


def duplicate_message(existing: list[Mapping], cleaned: Mapping) -> str:
    """이미 있는 학생인지 본다. 문제가 있으면 안내문, 없으면 빈 문자열."""
    name = normalize_name(cleaned.get("name"))
    school = _text(cleaned.get("school"))
    phone4 = _text(cleaned.get("phone4"))

    for student in existing or []:
        if normalize_name(student.get("name")) == name and _text(student.get("school")) == school:
            return (f"이미 명부에 있는 학생입니다: {_text(student.get('name'))} ({_where(student)}). "
                    "학년·반·뒤 4자리를 바꾸려면 엑셀 명부로 갱신하거나, "
                    "아래 '학생 개별 삭제'에서 지운 뒤 다시 등록해 주세요.")

    for student in existing or []:
        if normalize_name(student.get("name")) == name and _text(student.get("phone4")) == phone4:
            return (f"이름과 뒤 4자리가 같은 학생이 이미 있습니다: {_text(student.get('name'))} ({_where(student)}). "
                    "뒤 4자리가 겹치면 두 학생 모두 앱에 들어올 수 없습니다. "
                    "학생 본인에게 다른 4자리를 확인해 주세요.")
    return ""
