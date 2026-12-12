"""35·36 캡처 — 고정 칸(VOCA)을 실제로 지우고 저장해 '원래대로 되돌림' 안내까지 담는다.

블랭킹이 가끔 빗나가므로, 저장 뒤 경고가 뜬 시도만 35(지운 화면)·36(되돌림)으로 남긴다.
"""

import sys
from pathlib import Path

ROOT = Path("/workspace/work/injae-study")
sys.path.insert(0, str(ROOT))

from tools.shoot_app_v3 import _crop, start_server  # noqa: E402
from tools.seed_demo import seed  # noqa: E402

OUT = ROOT.parents[1] / "reports" / "2026-12-12-injae-v3-1"
DATA = ROOT / ".capture-v31-blank"
DATA.mkdir(exist_ok=True)
seed(str(DATA))

from playwright.sync_api import sync_playwright  # noqa: E402


def open_editor(page, base: str) -> None:
    page.goto(base, wait_until="domcontentloaded")
    page.get_by_label("이름").fill("이하늘")
    page.get_by_label("휴대폰 번호 뒤 4자리").fill("4321")
    page.get_by_role("button", name="들어가기").click()
    page.get_by_role("tab", name="오늘 시작과 마감").wait_for(timeout=45000)
    page.wait_for_timeout(2200)
    page.get_by_role("tab", name="자기주도 학습플랜 작성").first.click()
    page.wait_for_timeout(2600)


proc = start_server(8631, DATA, "2026-12-14T09:20:00")
try:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 2600}, device_scale_factor=2,
                                is_mobile=True, has_touch=True)
        done = False
        for attempt in range(1, 6):
            open_editor(page, "http://127.0.0.1:8631")
            editor = page.locator("[data-testid='stDataFrame']:visible").first
            editor.scroll_into_view_if_needed()
            page.wait_for_timeout(1500)
            box = editor.bounding_box()
            page.mouse.click(box["x"] + 130, box["y"] + 44)   # 첫 줄 월 (07:00 고정)
            page.wait_for_timeout(1000)
            page.mouse.dblclick(box["x"] + 130, box["y"] + 44)
            page.wait_for_timeout(900)
            page.wait_for_timeout(1000)
            page.keyboard.press("Control+a")
            page.keyboard.press("Delete")
            page.keyboard.press("Enter")
            page.wait_for_timeout(1200)
            candidate = OUT / "_candidate35.png"
            editor.screenshot(path=str(candidate))
            page.get_by_role("button", name="표 편집 저장 — 완성 표에 반영").first.click()
            page.wait_for_timeout(3600)
            warned = page.get_by_text("고정 칸은 바꿀 수 없어").count()
            print("attempt", attempt, "warned", warned)
            if warned:
                candidate.replace(OUT / "35_폰_고정칸_지운상태.png")
                page.screenshot(path=str(OUT / "36_폰_저장뒤_고정칸_되돌림.png"), full_page=True)
                _crop(OUT / "36_폰_저장뒤_고정칸_되돌림.png")
                print("saved 35/36")
                done = True
                break
        if not done:
            print("blanking did not land in 5 attempts")
        browser.close()
finally:
    proc.terminate()
print("done")
