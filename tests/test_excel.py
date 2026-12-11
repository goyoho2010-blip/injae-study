"""명부 엑셀 — 표준 양식 생성과 업로드 파싱."""

from __future__ import annotations

import io

import openpyxl

import excel_service


def _book(rows, headers=excel_service.HEADERS, start=4, title_rows=True):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = excel_service.TEMPLATE_SHEET
    if title_rows:
        ws["A1"] = "학생 명부"
    for c, header in enumerate(headers, start=1):
        ws.cell(row=start, column=c, value=header)
    for r, row in enumerate(rows, start=start + 1):
        for c, value in enumerate(row, start=1):
            ws.cell(row=r, column=c, value=value)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_template_is_readable_and_has_headers():
    data = excel_service.roster_template_bytes()
    parsed = excel_service.parse_roster(data)
    assert parsed["header_row"] == 4
    assert parsed["errors"] == []
    assert len(parsed["rows"]) == 2  # 예시 두 줄
    assert parsed["rows"][0]["name"] == "홍길동"
    assert parsed["rows"][0]["phone4"] == "1234"


def test_parse_realistic_sheet():
    data = _book([
        ("김하늘", "횡성고", "고1", "1-2", 1234, "주말 자습"),
        ("이바다", "횡성여고", "고3", "3-1", "010-5678-9012", ""),
        (None, None, None, None, None, None),
        ("박산", "", "고2", "", "3456", ""),
    ])
    parsed = excel_service.parse_roster(data)
    assert [r["name"] for r in parsed["rows"]] == ["김하늘", "이바다", "박산"]
    assert parsed["rows"][0]["phone4"] == str(1234)  # 숫자로 저장된 4자리
    assert parsed["rows"][1]["phone4"] == "9012"     # 전체 번호는 뒤 4자리만
    assert parsed["rows"][2]["school"] == ""


def test_rows_without_last4_reported():
    data = _book([("김하늘", "횡성고", "고1", "1-2", "", "")])
    parsed = excel_service.parse_roster(data)
    assert parsed["rows"] == []
    assert any("뒤 4자리" in err for err in parsed["errors"])


def test_header_aliases_and_shifted_header_row():
    data = _book([("김하늘", "횡성고", "고1", "1-2", "1234", "")],
                 headers=("성명", "학교명", "학년", "학반", "휴대폰", "메모"), start=3)
    parsed = excel_service.parse_roster(data)
    assert parsed["header_row"] == 3
    assert parsed["rows"][0]["name"] == "김하늘"
    assert parsed["rows"][0]["class_no"] == "1-2"


def test_missing_header_reports_helpfully():
    data = _book([("김하늘",)], headers=("이름",), start=4)
    parsed = excel_service.parse_roster(data)
    assert parsed["rows"] == []
    assert "표준 양식" in parsed["errors"][0]


def test_broken_file_is_reported():
    parsed = excel_service.parse_roster(b"not an excel file")
    assert parsed["rows"] == []
    assert "열 수 없습니다" in parsed["errors"][0]


def test_template_upload_roundtrip_into_store(store):
    parsed = excel_service.parse_roster(excel_service.roster_template_bytes())
    result = store.upsert_students(parsed["rows"])
    assert result["added"] == 2
    found = store.find_student("홍길동", "1234")
    assert found and found["grade"] == "고1"
