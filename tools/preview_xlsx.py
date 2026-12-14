"""엑셀(.xlsx) 시트를 PNG로 그려 눈으로 확인하는 도구 — LibreOffice 없이.

openpyxl이 읽은 값·글꼴·채우기·테두리·열너비·행높이·병합을 그대로 픽셀로 옮긴다.
긴 글자가 줄 높이를 넘는 칸은 경고로 알려 준다(인쇄·화면에서 잘리는 칸 찾기).

사용: python tools/preview_xlsx.py <파일.xlsx> [출력폴더] [시트이름...]
      → <출력폴더>/<시트이름>.png 와 넘침 목록
"""

from __future__ import annotations

import sys
from pathlib import Path

import openpyxl
from openpyxl.utils import get_column_letter, range_boundaries
from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES = (
    "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.otf",
    "../../tmp/gyo/fonts/NotoSansCJKkr-Regular.otf",
    "../../tmp/gyo/fonts/NanumGothic-Regular.ttf",
    "../../work/hseong-review/NotoKR-full.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothic-Regular.ttf",
)
FONT_PATH = next((p for p in FONT_CANDIDATES if Path(p).exists()), FONT_CANDIDATES[0])
FONT_BOLD = Path(FONT_PATH.replace("Regular", "Bold"))
SCALE = 1.25                     # 96dpi 화면 기준(1pt ≈ 1.333px)보다 조금 크게 그린다
CHAR_PX = 7.2                    # 열너비 1글자 ≈ 7.2px
DEFAULT_COL_WIDTH = 8.43
DEFAULT_ROW_HEIGHT = 15.0


def _col_px(width: float) -> int:
    return max(12, int(round(width * CHAR_PX + 5)))


def _row_px(height: float) -> int:
    return max(10, int(round(height * 96 / 72)))


def _font(size: float, bold: bool) -> ImageFont.FreeTypeFont:
    path = str(FONT_BOLD) if bold and FONT_BOLD.exists() else FONT_PATH
    try:
        return ImageFont.truetype(path, max(7, int(round(size * SCALE))))
    except OSError:
        return ImageFont.load_default()


def _color(cell, attr: str, default=None):
    color = getattr(cell.font if attr == "font" else cell.fill, "color", None)
    if color is None or getattr(color, "rgb", None) in (None, "00000000"):
        return default
    rgb = str(color.rgb)[-6:]
    try:
        int(rgb, 16)
    except ValueError:
        return default
    return f"#{rgb}"


def _fill_hex(cell) -> str | None:
    fill = cell.fill
    if fill is None or fill.fill_type in (None, "none"):
        return None
    rgb = getattr(fill.fgColor, "rgb", None) if fill.fgColor is not None else None
    if not rgb or str(rgb) in ("00000000", "None"):
        return None
    return f"#{str(rgb)[-6:]}"


def _wrap(text: str, font, width_px: int) -> list[str]:
    lines: list[str] = []
    for raw_line in str(text).split("\n"):
        current = ""
        for ch in raw_line:
            if font.getlength(current + ch) <= width_px or not current:
                current += ch
            else:
                lines.append(current)
                current = ch
        lines.append(current)
    return lines


def render_sheet(ws, out_path: Path) -> list[str]:
    max_col = min(ws.max_column, 20)
    max_row = min(ws.max_row, 120)
    widths = {}
    for index in range(1, max_col + 1):
        dim = ws.column_dimensions.get(get_column_letter(index))
        widths[index] = (dim.width if dim is not None and dim.width else DEFAULT_COL_WIDTH)
    heights = {}
    for index in range(1, max_row + 1):
        dim = ws.row_dimensions.get(index)
        heights[index] = dim.height if dim is not None and dim.height else DEFAULT_ROW_HEIGHT

    xs = {1: 2}
    for index in range(1, max_col + 1):
        xs[index + 1] = xs[index] + _col_px(widths[index])
    ys = {1: 2}
    for index in range(1, max_row + 1):
        ys[index + 1] = ys[index] + _row_px(heights[index])
    image = Image.new("RGB", (xs[max_col + 1] + 2, ys[max_row + 1] + 2), "white")
    draw = ImageDraw.Draw(image)
    overflow: list[str] = []

    merged: dict[tuple[int, int], tuple[int, int, int, int]] = {}
    skip: set[tuple[int, int]] = set()
    for rng in ws.merged_cells.ranges:
        min_col, min_row, max_col2, max_row2 = range_boundaries(str(rng))
        merged[(min_row, min_col)] = (min_row, min_col, max_row2, max_col2)
        for r in range(min_row, max_row2 + 1):
            for c in range(min_col, max_col2 + 1):
                if (r, c) != (min_row, min_col):
                    skip.add((r, c))

    for r in range(1, max_row + 1):
        for c in range(1, max_col + 1):
            if (r, c) in skip:
                continue
            cell = ws.cell(row=r, column=c)
            box = merged.get((r, c))
            if box:
                _, _, r2, c2 = box
                x0, y0, x1, y1 = xs[c], ys[r], xs[c2 + 1], ys[r2 + 1]
            else:
                x0, y0, x1, y1 = xs[c], ys[r], xs[c + 1], ys[r + 1]
            fill = _fill_hex(cell)
            if fill:
                draw.rectangle([x0, y0, x1 - 1, y1 - 1], fill=fill)
            if cell.value is not None:
                size = float(cell.font.size or 10)
                font = _font(size, bool(cell.font.bold))
                color = _color(cell, "font", "#1F2937")
                inner_w = max(6, (x1 - x0) - 10)
                lines = _wrap(cell.value, font, inner_w)
                line_h = font.size * 1.28
                need = line_h * len(lines) + 4
                if need > (y1 - y0) and len(str(cell.value)) > 4:
                    overflow.append(f"  {get_column_letter(c)}{r}: 줄 높이 부족 "
                                    f"({need:.0f}px > {y1 - y0}px) — {str(cell.value)[:40]}")
                align = cell.alignment
                total = line_h * len(lines)
                if align.vertical == "center":
                    ty = y0 + ((y1 - y0) - total) / 2
                elif align.vertical == "top":
                    ty = y0 + 3
                else:
                    ty = y1 - total - 3
                for line in lines:
                    tw = font.getlength(line)
                    if align.horizontal == "center":
                        tx = x0 + ((x1 - x0) - tw) / 2
                    elif align.horizontal == "right":
                        tx = x1 - tw - 5
                    else:
                        tx = x0 + 5
                    draw.text((tx, ty), line, font=font, fill=color)
                    ty += line_h
            border = cell.border
            if border and (border.left.style or border.top.style):
                draw.rectangle([x0, y0, x1 - 1, y1 - 1], outline="#CBD5E1")

    # 1열·머리행 안내용 눈금(어느 칸인지 찾기)
    for index in range(1, max_row + 1):
        if ys[index + 1] - ys[index] < 14:
            continue
        draw.text((xs[1] + 2, ys[index] + 1), str(index), font=_font(6, False), fill="#F87171")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(out_path)
    return overflow


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    path = Path(argv[1])
    out_dir = Path(argv[2]) if len(argv) > 2 else Path("browser") / "xlsx-preview"
    wanted = argv[3:]
    wb = openpyxl.load_workbook(path)
    problems = 0
    for ws in wb.worksheets:
        if wanted and ws.title not in wanted:
            continue
        out = out_dir / f"{ws.title}.png"
        overflow = render_sheet(ws, out)
        problems += len(overflow)
        print(f"[{ws.title}] → {out}  ({ws.max_row}행 × {ws.max_column}열)")
        for line in overflow:
            print(line)
    print(f"넘침 {problems}건")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
