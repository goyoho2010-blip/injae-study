"""v3.1 화면 캡처 — 탭 4개·일/주 보기·병 상시 표시·표 직접 편집(VOCA 빈칸 수정)·추천 교재 채우기·마감 셀프 확인.

실행: LD_LIBRARY_PATH=/workspace/libs/usr/lib/x86_64-linux-gnu python3 tools/shoot_app_v31.py
결과: reports/2026-12-12-injae-v3-1/*.png
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

for _var in ("SUPABASE_URL", "SUPABASE_KEY"):
    os.environ.pop(_var, None)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.shoot_app_v3 import _crop, start_server  # noqa: E402

OUT = ROOT.parents[1] / "reports" / "2026-12-12-injae-v3-1"
DATA = ROOT / ".capture-v31"
DATA_CLOSE = ROOT / ".capture-v31-close"
PC = {"width": 1440, "height": 5200}
PHONE = {"width": 390, "height": 2600}


def shot(page, name: str, crop: bool = True, full: bool = True) -> None:
    page.wait_for_timeout(900)
    path = OUT / name
    page.screenshot(path=str(path), full_page=full)
    if crop:
        _crop(path)
    print("saved", name)


def element_shot(page, selector: str, name: str) -> None:
    locator = page.locator(selector + ":visible").first
    locator.scroll_into_view_if_needed()
    page.wait_for_timeout(600)
    locator.screenshot(path=str(OUT / name))
    print("saved", name)


def login(page, name: str, last4: str) -> None:
    page.get_by_label("이름").fill(name)
    page.get_by_label("휴대폰 번호 뒤 4자리").fill(last4)
    page.get_by_role("button", name="들어가기").click()
    page.get_by_role("tab", name="오늘 시작과 마감").wait_for(timeout=45000)
    page.wait_for_timeout(2200)


def open_tab(page, name: str) -> None:
    page.get_by_role("tab", name=name, exact=True).first.click()
    page.wait_for_timeout(1800)


def capture_pc(browser, base: str) -> None:
    page = browser.new_page(viewport=PC, device_scale_factor=2)
    page.goto(base, wait_until="domcontentloaded")
    page.get_by_text("9 to 10 자습 관리").wait_for(timeout=45000)
    page.wait_for_timeout(1000)
    shot(page, "10_로그인.png", crop=False, full=False)

    login(page, "이하늘", "4321")
    shot(page, "20_PC_오늘_탭4개_일단위.png")
    page.get_by_text("주단위", exact=True).first.click()
    page.wait_for_timeout(2000)
    shot(page, "21_PC_오늘_주단위.png")
    page.get_by_text("일단위", exact=True).first.click()
    page.wait_for_timeout(1500)

    open_tab(page, "자기주도 학습플랜 작성")
    shot(page, "22_PC_작성_완성표_편집기_추천교재.png")
    page.close()


def capture_phone(browser, base: str) -> None:
    phone = browser.new_page(viewport=PHONE, device_scale_factor=2, is_mobile=True, has_touch=True)
    phone.goto(base, wait_until="domcontentloaded")
    phone.get_by_text("9 to 10 자습 관리").wait_for(timeout=45000)
    login(phone, "이하늘", "4321")
    shot(phone, "30_폰_탭4개_오늘_일단위.png")
    shot(phone, "31_폰_오늘_병_시작전.png", crop=False)

    phone.get_by_text("주단위", exact=True).first.click()
    phone.wait_for_timeout(2000)
    shot(phone, "32_폰_오늘_주단위.png", crop=False)
    phone.get_by_text("일단위", exact=True).first.click()
    phone.wait_for_timeout(1200)

    open_tab(phone, "자기주도 학습플랜 작성")
    shot(phone, "33_폰_작성_완성표.png", crop=False)
    element_shot(phone, "[data-testid='stDataFrame']", "34_폰_표첫칸_VOCA.png")

    # 표에서 직접 고치기 — 첫 칸(월 07:00 고정 칸)을 지우고 저장
    editor = phone.locator("[data-testid='stDataFrame']:visible").first
    editor.scroll_into_view_if_needed()
    phone.wait_for_timeout(500)
    box = editor.bounding_box()
    phone.mouse.click(box["x"] + 130, box["y"] + 80)
    phone.wait_for_timeout(400)
    phone.keyboard.press("ArrowUp")
    phone.wait_for_timeout(300)
    phone.keyboard.press("Enter")
    phone.wait_for_timeout(600)
    phone.keyboard.press("Control+a")
    phone.keyboard.press("Delete")
    phone.keyboard.press("Enter")
    phone.wait_for_timeout(900)
    element_shot(phone, "[data-testid='stDataFrame']", "35_폰_고정칸_지운상태.png")
    phone.get_by_role("button", name=re.compile("표 편집 저장")).first.click()
    phone.wait_for_timeout(3200)
    shot(phone, "36_폰_저장뒤_고정칸_되돌림.png")
    phone.close()


def open_phone_page(browser, base: str):
    phone = browser.new_page(viewport=PHONE, device_scale_factor=2, is_mobile=True, has_touch=True)
    phone.goto(base, wait_until="domcontentloaded")
    phone.get_by_text("9 to 10 자습 관리").wait_for(timeout=45000)
    return phone


def capture_fill(browser, base: str) -> None:
    phone = open_phone_page(browser, base)
    login(phone, "이하늘", "4321")
    open_tab(phone, "자기주도 학습플랜 작성")
    target = phone.get_by_text("추천 교재로 칸 채우기").first
    target.scroll_into_view_if_needed()
    phone.wait_for_timeout(800)
    shot(phone, "37_폰_추천교재_칸고르기.png", crop=False)
    selectors = phone.locator("[data-testid='stSelectbox']")
    print("selectboxes", selectors.count())
    # 첫 두 셀렉트박스 = 요일, 시간
    phone.get_by_label("요일").first.click()
    phone.wait_for_timeout(700)
    phone.keyboard.press("ArrowDown")          # 월 → 화
    phone.keyboard.press("Enter")
    phone.wait_for_timeout(1800)
    phone.get_by_label("시간").first.click()
    phone.wait_for_timeout(700)
    phone.keyboard.press("ArrowDown")
    phone.keyboard.press("ArrowDown")          # 07:00 → 09:00
    phone.keyboard.press("Enter")
    phone.wait_for_timeout(2000)
    shot(phone, "38_폰_칸고르기_화0900.png", crop=False)
    phone.get_by_role("button", name="마더텅 수능기출").first.click()
    phone.wait_for_timeout(2800)
    shot(phone, "39_폰_추천교재_넣은뒤.png", crop=False)
    phone.close()


def capture_close(browser, base: str) -> None:
    phone = open_phone_page(browser, base)
    login(phone, "이하늘", "4321")
    target = phone.get_by_text("오늘 마감 정산 — 셀프 확인").first
    target.scroll_into_view_if_needed()
    phone.wait_for_timeout(900)
    shot(phone, "40_폰_마감_셀프확인.png", crop=False)
    for label in ("국어 · 마더텅 수능기출 — 오늘 목표 5지문",
                  "수학 · 기출의 미래 — 오늘 목표 50문항",
                  "영어 · 워드마스터 수능2000 — 오늘 목표 40단어"):
        try:
            phone.get_by_text(label, exact=True).first.click()
        except Exception as exc:  # noqa: BLE001
            print("check fail", label, exc)
        phone.wait_for_timeout(2200)
    target = phone.get_by_text("오늘 마감 정산 — 셀프 확인").first
    target.scroll_into_view_if_needed()
    phone.wait_for_timeout(600)
    shot(phone, "41_폰_마감_체크.png", crop=False)
    phone.get_by_label(re.compile("막힌 부분")).fill("통합사회 2단원 개념 정리 — 내일 아침 20분")
    phone.get_by_role("button", name=re.compile("오늘 마감하고 차감 정산")).first.click()
    phone.wait_for_timeout(3400)
    shot(phone, "42_폰_마감_팝업.png", crop=False)
    ok = phone.get_by_role("button", name="확인", exact=True)
    if ok.count():
        ok.first.click()
        phone.wait_for_timeout(2200)
    phone.screenshot(path=str(OUT / "43_폰_마감뒤_차감된병.png"), full_page=True)
    _crop(OUT / "43_폰_마감뒤_차감된병.png")
    print("saved 43_폰_마감뒤_차감된병.png")
    phone.close()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.png"):
        old.unlink()

    from tools.seed_demo import seed

    DATA.mkdir(exist_ok=True)
    seed(str(DATA))
    DATA_CLOSE.mkdir(exist_ok=True)
    seed(str(DATA_CLOSE))

    from playwright.sync_api import sync_playwright

    proc_a = start_server(8621, DATA, "2026-12-14T09:20:00")
    proc_b = start_server(8622, DATA_CLOSE, "2026-12-14T22:40:00")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            capture_pc(browser, "http://127.0.0.1:8621")
            capture_phone(browser, "http://127.0.0.1:8621")
            capture_fill(browser, "http://127.0.0.1:8621")
            capture_close(browser, "http://127.0.0.1:8622")
            browser.close()
    finally:
        proc_a.terminate()
        proc_b.terminate()
    print("done", sorted(path.name for path in OUT.glob("*.png")))


if __name__ == "__main__":
    main()
