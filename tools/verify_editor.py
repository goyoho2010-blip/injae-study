"""엑셀형 표 직접 편집(data_editor) 확인 — 화면 캡처 + 실제 저장 여부 확인.

실행: LD_LIBRARY_PATH=... python3 tools/verify_editor.py
- 데모 데이터를 복사한 임시 폴더에서 돈다(원본 데모는 그대로).
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.shoot_app_v3 import OUT, start_server  # noqa: E402

DATA_SRC = ROOT / ".capture-v3"
DATA = ROOT / ".verify-editor"


def main() -> None:
    if DATA.exists():
        shutil.rmtree(DATA)
    shutil.copytree(DATA_SRC, DATA)

    from playwright.sync_api import sync_playwright

    proc = start_server(8631, DATA, "2026-12-14T09:20:00")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 3600}, device_scale_factor=2)
            page.goto("http://127.0.0.1:8631", wait_until="domcontentloaded")
            page.get_by_text("9 to 10 자습 관리").wait_for(timeout=45000)
            page.get_by_label("이름").fill("김인재")
            page.get_by_label("휴대폰 번호 뒤 4자리").fill("5678")
            page.get_by_role("button", name="들어가기").click()
            page.get_by_role("tab", name="오늘").wait_for(timeout=45000)
            page.wait_for_timeout(1500)
            page.get_by_role("tab", name="주간 학습플랜", exact=True).first.click()
            page.wait_for_timeout(1800)
            page.get_by_text("표에서 직접 고치기").first.click()
            page.wait_for_timeout(1500)
            editor = page.locator("[data-testid='stDataFrame']:visible").first
            editor.scroll_into_view_if_needed()
            page.wait_for_timeout(800)
            editor.screenshot(path=str(OUT / "28_표직접편집_엑셀형.png"))
            print("saved 28_표직접편집_엑셀형.png")

            # 첫 데이터 칸(월 07:00 = 고정)이 아니라 3번째 줄(월 09:00)을 좌표로 눌러 고친다
            box = editor.bounding_box()
            print("editor box", box)
            x, y = box["x"] + 230, box["y"] + 35 + 35 * 2.5
            page.mouse.click(x, y)
            page.wait_for_timeout(300)
            page.mouse.dblclick(x, y)
            page.wait_for_timeout(900)
            print("textarea 수:", page.locator("textarea").count())
            if page.locator("textarea").count():
                page.locator("textarea").first.fill("수학 · 마플수능기출 · 35문항")
            else:
                page.keyboard.type("수학 · 마플수능기출 · 35문항")
            page.wait_for_timeout(400)
            page.keyboard.press("Enter")
            page.wait_for_timeout(800)
            page.get_by_role("button", name="표 편집 저장").click()
            page.wait_for_timeout(2500)
            page.screenshot(path=str(OUT / "29_표직접편집_저장.png"), full_page=True)
            print("saved 29_표직접편집_저장.png")
            browser.close()
    finally:
        proc.terminate()

    from storage import Store

    store = Store(data_dir=str(DATA))
    student = store.find_student("김인재", "5678")
    plan = store.get_plan(student["id"], "2026-12-14")
    for day in ("mon", "tue", "wed", "thu", "fri"):
        print(day, {k: v.get("textbook") for k, v in (plan["weekly"]["cells"].get(day) or {}).items()
                    if v.get("kind") == "custom"})
    shutil.rmtree(DATA, ignore_errors=True)


if __name__ == "__main__":
    main()
