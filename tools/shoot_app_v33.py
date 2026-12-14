"""v3.3 화면 캡처 — 자기주도 학습플랜 엑셀 양식 내려받기·올리기·적용, 원장 대신 올리기.

실행: LD_LIBRARY_PATH=/workspace/libs/usr/lib/x86_64-linux-gnu python3 tools/shoot_app_v33.py
결과: reports/2026-12-14-injae-v33/*.png
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

for _var in ("SUPABASE_URL", "SUPABASE_KEY"):
    os.environ.pop(_var, None)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import weekly as wk                   # noqa: E402
import weekly_excel as wkex           # noqa: E402
from tools.shoot_app_v3 import start_server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

OUT = ROOT.parents[1] / "reports" / "2026-12-14-injae-v33"
DATA = ROOT / ".capture-v33"
TEMPLATE = ROOT / ".capture-v33-plan.xlsx"
PHONE = {"width": 390, "height": 2600}
PC = {"width": 1440, "height": 2800}
PORT = 8631


def _seed() -> None:
    subprocess.run([sys.executable, "tools/seed_demo.py", str(DATA)], cwd=str(ROOT), check=True)
    cells = wkex.sample_cells(False)
    TEMPLATE.write_bytes(wkex.template_bytes(cells, "2026-12-14"))


def _login(page) -> None:
    page.get_by_label("이름").fill("홍길동")
    page.get_by_label("휴대폰 번호 뒤 4자리").fill("1234")
    page.get_by_role("button", name="들어가기").click()
    page.get_by_role("tab", name="오늘 시작과 마감").wait_for(timeout=60000)
    page.wait_for_timeout(2000)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    _seed()
    proc = start_server(PORT, DATA, "2026-12-14T08:50:00")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()

            # ── 폰 ────────────────────────────────────────────────
            page = browser.new_page(viewport=PHONE, device_scale_factor=2)
            page.goto(f"http://127.0.0.1:{PORT}", wait_until="load")
            page.wait_for_timeout(4000)
            _login(page)
            page.get_by_role("tab", name="자기주도 학습플랜 작성", exact=True).first.click()
            page.wait_for_timeout(3000)
            section = page.locator("div[data-testid='stVerticalBlock']").filter(
                has_text="학습플랜 엑셀 — 양식 받아 작성하고 올리기").last
            section.scroll_into_view_if_needed()
            page.wait_for_timeout(800)
            page.screenshot(path=str(OUT / "50_폰_엑셀_구역.png"), full_page=True)
            section.screenshot(path=str(OUT / "51_폰_엑셀_내려받기.png"))

            uploader = page.locator("input[type='file']").first
            uploader.set_input_files(str(TEMPLATE))
            page.wait_for_timeout(5000)
            section = page.locator("div[data-testid='stVerticalBlock']").filter(
                has_text="올린 엑셀 미리보기").last
            section.scroll_into_view_if_needed()
            page.wait_for_timeout(800)
            section.screenshot(path=str(OUT / "52_폰_엑셀_미리보기.png"))
            page.screenshot(path=str(OUT / "53_폰_엑셀_미리보기_전체.png"), full_page=True)

            page.get_by_role("button", name="이 플랜을").first.click()
            page.wait_for_timeout(4500)
            page.screenshot(path=str(OUT / "54_폰_적용_완료.png"), full_page=True)

            # ── PC ────────────────────────────────────────────────
            page2 = browser.new_page(viewport=PC)
            page2.goto(f"http://127.0.0.1:{PORT}", wait_until="load")
            page2.wait_for_timeout(3500)
            _login(page2)
            page2.get_by_role("tab", name="자기주도 학습플랜 작성", exact=True).first.click()
            page2.wait_for_timeout(3000)
            uploader2 = page2.locator("input[type='file']").first
            uploader2.set_input_files(str(TEMPLATE))
            page2.wait_for_timeout(5000)
            section2 = page2.locator("div[data-testid='stVerticalBlock']").filter(
                has_text="올린 엑셀 미리보기").last
            section2.scroll_into_view_if_needed()
            page2.wait_for_timeout(800)
            page2.screenshot(path=str(OUT / "55_PC_엑셀_미리보기.png"), full_page=True)

            # ── 원장 ──────────────────────────────────────────────
            page2.goto(f"http://127.0.0.1:{PORT}/?mode=admin", wait_until="load")
            page2.wait_for_timeout(3000)
            page2.get_by_label("관리자 암호").fill("2580")
            page2.get_by_role("button", name="관리자 화면 열기").click()
            page2.wait_for_timeout(3500)
            page2.get_by_role("tab", name="학생별 조회").click()
            page2.wait_for_timeout(2500)
            page2.get_by_text("학습플랜 엑셀 — 내려받기 · 대신 올리기").first.click()
            page2.wait_for_timeout(1500)
            expander = page2.locator("div[data-testid='stExpander']").filter(
                has_text="학습플랜 엑셀").last
            expander.scroll_into_view_if_needed()
            page2.wait_for_timeout(600)
            expander.screenshot(path=str(OUT / "56_PC_원장_엑셀.png"))
            browser.close()
    finally:
        proc.terminate()
    print("done", OUT)


if __name__ == "__main__":
    main()
