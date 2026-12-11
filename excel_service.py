"""학생 명부 엑셀 — 표준 양식 생성과 업로드 파싱.

표준 양식 열: 이름 | 학교 | 학년 | 반 | 휴대폰 뒤 4자리 | 비고
- 이름과 뒤 4자리는 필수, 나머지는 비워도 된다.
- 휴대폰은 `5678`만 적어도 되고 `010-1234-5678`로 적어도 뒤 4자리만 저장한다.
- 머리글 이름은 조금 달라도 받아 준다(성명/학생명, 학반/반, 휴대폰/연락처 등).
"""

from __future__ import annotations

import io
from datetime import date
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from phone_utils import only_last4

TEMPLATE_SHEET = "명부"
HEADERS = ("이름", "학교", "학년", "반", "휴대폰 뒤 4자리", "비고")
HEADER_ALIASES = {
    "이름": ("이름", "성명", "학생명", "학생 이름", "학생이름"),
    "학교": ("학교", "학교명", "출신학교"),
    "학년": ("학년", "학년도", "grade"),
    "반": ("반", "학반", "클래스", "class"),
    "휴대폰 뒤 4자리": ("휴대폰 뒤 4자리", "휴대폰뒤4자리", "휴대폰 번호 뒤 4자리", "휴대폰",
                    "휴대전화", "연락처", "전화번호", "비밀번호", "4자리"),
    "비고": ("비고", "메모", "note"),
}
_REQUIRED = ("이름", "휴대폰 뒤 4자리")


def roster_template_bytes() -> bytes:
    """원장님이 학생 명부를 채워 올릴 표준 엑셀(.xlsx)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = TEMPLATE_SHEET
    ws.sheet_view.showGridLines = True
    ws.views.sheetView[0].showGridLines = True

    title_font = Font(name="맑은 고딕", size=15, bold=True, color="111827")
    sub_font = Font(name="맑은 고딕", size=10, color="4B5563")
    head_font = Font(name="맑은 고딕", size=11, bold=True, color="FFFFFF")
    body_font = Font(name="맑은 고딕", size=10, color="1F2937")
    notice_font = Font(name="맑은 고딕", size=9, bold=True, color="92400E")
    head_fill = PatternFill("solid", start_color="111827")
    notice_fill = PatternFill("solid", start_color="FEF3C7")
    thin = Side(style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center")
    left = Alignment(horizontal="left", vertical="center")

    ws.merge_cells("A1:F1")
    ws["A1"] = "🏫 [횡성인재육성관 · 9 to 10] 고등부 학생 명부"
    ws["A1"].font = title_font
    ws["A1"].alignment = left

    ws.merge_cells("A2:F2")
    ws["A2"] = (f"※ 이름과 '휴대폰 뒤 4자리'는 꼭 채워 주세요. 뒤 4자리는 학생이 앱에 들어올 때 "
                f"본인확인에 쓰입니다(전체 번호는 저장하지 않습니다).  작성일 {date.today()}")
    ws["A2"].font = sub_font
    ws["A2"].alignment = left

    ws.merge_cells("A3:F3")
    ws["A3"] = "3행은 지우고 4행부터 학생을 적으세요. 예시 두 줄은 그대로 두면 명부에 들어갑니다."
    ws["A3"].font = notice_font
    ws["A3"].fill = notice_fill
    ws["A3"].alignment = left

    for col, header in enumerate(HEADERS, start=1):
        cell = ws.cell(row=4, column=col, value=header)
        cell.font = head_font
        cell.fill = head_fill
        cell.alignment = center
        cell.border = border

    samples = (
        ("홍길동", "횡성고등학교", "고1", "1-3", "1234", "예시 - 지우고 쓰세요"),
        ("김인재", "횡성여자고등학교", "고2", "2-1", "5678", ""),
    )
    for r, sample in enumerate(samples, start=5):
        for c, value in enumerate(sample, start=1):
            cell = ws.cell(row=r, column=c, value=value)
            cell.font = body_font
            cell.alignment = left if c in (1, 2, 6) else center
            cell.border = border

    widths = (14, 20, 8, 8, 18, 24)
    for i, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.freeze_panes = "A5"

    guide = wb.create_sheet("안내")
    guide["A1"] = "9 to 10 자습 관리 앱 — 학생 명부 양식 안내"
    guide["A1"].font = title_font
    lines = (
        "",
        "1. '명부' 시트에 학생을 한 줄에 한 명씩 적습니다.",
        "2. 이름과 휴대폰 뒤 4자리는 필수입니다. 4자리가 겹치면 본인확인이 되지 않으니 확인해 주세요.",
        "3. 학년은 '고1'처럼 적어 주세요(정렬에 쓰입니다).",
        "4. 같은 이름·같은 학교가 두 번 나오면 뒤엣것은 건너뜁니다.",
        "5. 업로드는 명부를 새로 덮어쓰는 것이 아니라 이름+학교 기준으로 추가·갱신합니다.",
        "6. 이번 명부에 없는 학생은 '목록에서 숨기기'를 고르면 삭제 없이 숨겨집니다.",
    )
    for i, line in enumerate(lines, start=2):
        guide.cell(row=i, column=1, value=line).font = body_font
    guide.column_dimensions["A"].width = 96
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _match_header(text: Any) -> str | None:
    value = str(text or "").strip().replace(" ", "")
    if not value:
        return None
    for header, aliases in HEADER_ALIASES.items():
        for alias in aliases:
            if value == str(alias).replace(" ", ""):
                return header
    # 부분 일치(예: '휴대폰번호(뒤4)')
    for header, aliases in HEADER_ALIASES.items():
        for alias in aliases:
            if str(alias).replace(" ", "") in value:
                return header
    return None


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def parse_roster(data: bytes) -> dict:
    """업로드한 명부를 읽어 {'rows': [...], 'errors': [...], 'header_row': n} 로 돌려준다."""
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    except Exception as exc:  # noqa: BLE001
        return {"rows": [], "errors": [f"엑셀 파일을 열 수 없습니다: {exc}"], "header_row": 0}
    ws = wb[TEMPLATE_SHEET] if TEMPLATE_SHEET in wb.sheetnames else wb.active

    header_row = 0
    columns: dict[str, int] = {}
    for r in range(1, min(ws.max_row, 15) + 1):
        found = {}
        for c in range(1, min(ws.max_column, 15) + 1):
            header = _match_header(ws.cell(row=r, column=c).value)
            if header and header not in found:
                found[header] = c
        if all(name in found for name in _REQUIRED):
            header_row, columns = r, found
            break
    if not header_row:
        return {"rows": [], "header_row": 0,
                "errors": ["머리글에서 '이름'과 '휴대폰 뒤 4자리'를 찾지 못했습니다. 표준 양식을 내려받아 쓰세요."]}

    rows: list[dict] = []
    errors: list[str] = []
    for r in range(header_row + 1, ws.max_row + 1):
        raw = {name: _cell_text(ws.cell(row=r, column=c).value) for name, c in columns.items()}
        if not any(raw.values()):
            continue
        name = raw.get("이름", "")
        if not name:
            errors.append(f"{r}행: 이름이 비어 있습니다.")
            continue
        phone4 = only_last4(raw.get("휴대폰 뒤 4자리", ""))
        if not phone4:
            errors.append(f"{r}행({name}): 휴대폰 뒤 4자리가 없습니다.")
            continue
        rows.append({
            "name": name,
            "school": raw.get("학교", ""),
            "grade": raw.get("학년", ""),
            "class_no": raw.get("반", ""),
            "phone4": phone4,
            "note": raw.get("비고", ""),
        })
    return {"rows": rows, "errors": errors, "header_row": header_row, "sheet": ws.title}
