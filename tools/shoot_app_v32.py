"""v3.2 화면 캡처 — AM 8~PM 12 시간 축 · 시간 열 왼쪽 고정 · 정렬 섞임 복구.

실행: LD_LIBRARY_PATH=/workspace/libs/usr/lib/x86_64-linux-gnu python3 tools/shoot_app_v32.py
결과: reports/2026-12-13-injae-v32/*.png
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

for _var in ("SUPABASE_URL", "SUPABASE_KEY"):
    os.environ.pop(_var, None)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.shoot_app_v3 import start_server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

OUT = ROOT.parents[1] / "reports" / "2026-12-13-injae-v32"
DATA = ROOT / ".capture-mine"          # tools/seed_demo.py .capture-mine 미리 실행
PHONE = {"width": 390, "height": 2400}
PC = {"width": 1440, "height": 2600}
PORT = 8621


def login(page) -> None:
    page.get_by_label("이름").fill("홍길동")
    page.get_by_label("휴대폰 번호 뒤 4자리").fill("1234")
    page.get_by_role("button", name="들어가기").click()
    page.get_by_role("tab", name="오늘 시작과 마감").wait_for(timeout=45000)
    page.wait_for_timeout(2200)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    proc = start_server(PORT, DATA, "2026-12-14T08:50:00")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport=PHONE, device_scale_factor=2)
            page.goto(f"http://127.0.0.1:{PORT}", wait_until="load")
            page.wait_for_timeout(4000)
            login(page)
            page.screenshot(path=str(OUT / "40_폰_오늘_AM표기.png"), full_page=True)

            page.get_by_role("tab", name="자기주도 학습플랜 작성", exact=True).first.click()
            page.wait_for_timeout(3500)
            grid = page.locator("div.wk").first
            grid.scroll_into_view_if_needed(); page.wait_for_timeout(800)
            grid.screenshot(path=str(OUT / "41_폰_완성표_AM8_PM12.png"))
            editor = page.locator("[data-testid='stDataFrame'], [data-testid='stDataEditor']").first
            editor.scroll_into_view_if_needed(); page.wait_for_timeout(1000)
            editor.screenshot(path=str(OUT / "42_폰_편집기_시간열_왼쪽고정.png"))

            box = editor.bounding_box()
            page.mouse.click(box["x"] + 190, box["y"] + 20)      # 화 머리글 = 정렬
            page.wait_for_timeout(1500)
            editor.screenshot(path=str(OUT / "43_폰_정렬섞임_시간열은_그대로.png"))
            page.get_by_role("button", name="표 편집 저장 — 완성 표에 반영").click()
            page.wait_for_timeout(3500)
            page.locator("[data-testid='stDataFrame'], [data-testid='stDataEditor']").first.scroll_into_view_if_needed()
            page.wait_for_timeout(900)
            page.locator("[data-testid='stDataFrame'], [data-testid='stDataEditor']").first.screenshot(
                path=str(OUT / "44_폰_저장뒤_시간순서_복구.png"))

            page.mouse.click(box["x"] + 190, box["y"] + 20)
            page.wait_for_timeout(1200)
            page.get_by_role("button", name="↕ 시간 순서로 되돌리기").click()
            page.wait_for_timeout(3000)
            page.locator("[data-testid='stDataFrame'], [data-testid='stDataEditor']").first.scroll_into_view_if_needed()
            page.wait_for_timeout(900)
            page.screenshot(path=str(OUT / "45_폰_순서되돌리기.png"))

            pc = browser.new_page(viewport=PC, device_scale_factor=2)
            pc.goto(f"http://127.0.0.1:{PORT}", wait_until="load")
            pc.wait_for_timeout(4000)
            login(pc)
            pc.get_by_role("tab", name="자기주도 학습플랜 작성", exact=True).first.click()
            pc.wait_for_timeout(3500)
            pc.screenshot(path=str(OUT / "20_PC_작성탭_AM8_PM12.png"), full_page=True)
            print("saved", len(list(OUT.glob('*.png'))), "files")
            browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=20)


if __name__ == "__main__":
    main()
