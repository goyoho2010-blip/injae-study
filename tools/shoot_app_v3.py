"""v3 화면 캡처 — 자기주도 학습 플랜(엑셀형)·오늘 계획/교과 병·학습 시작/마감 팝업·로고.

실행: LD_LIBRARY_PATH=/workspace/libs/usr/lib/x86_64-linux-gnu python3 tools/shoot_app_v3.py
결과: reports/2026-12-12-injae-v3/*.png  (서버는 8611=09:20, 8612=22:40 두 개를 띄웠다 내린다)
"""

from __future__ import annotations

import os
import re
for _var in ("SUPABASE_URL", "SUPABASE_KEY"):
    os.environ.pop(_var, None)

import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT.parents[1] / "reports" / "2026-12-12-injae-v3"
DATA = ROOT / ".capture-v3"
PC = {"width": 1440, "height": 5200}
PHONE = {"width": 390, "height": 4200}


def _health(port: int) -> bool:
    try:
        with urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=1) as res:
            return res.status == 200
    except Exception:  # noqa: BLE001
        return False


def start_server(port: int, data_dir: Path, fake_now: str) -> subprocess.Popen:
    env = {k: v for k, v in os.environ.items()
           if k not in ("SUPABASE_URL", "SUPABASE_KEY")}
    env.update({"INJAE_DATA_DIR": str(data_dir), "APP_PASSWORD": "2580",
                "INJAE_FAKE_NOW": fake_now})
    proc = subprocess.Popen(
        [sys.executable, "-m", "streamlit", "run", "app.py", "--server.port", str(port),
         "--server.headless", "true", "--server.address", "127.0.0.1",
         "--browser.gatherUsageStats", "false"],
        cwd=str(ROOT), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(120):
        if _health(port):
            return proc
        if proc.poll() is not None:
            break
        time.sleep(0.5)
    proc.terminate()
    raise RuntimeError(f"서버가 뜨지 않았습니다: port {port}")


def _crop(path: Path, pad: int = 24) -> None:
    from PIL import Image, ImageChops

    image = Image.open(path).convert("RGB")
    background = Image.new("RGB", image.size, (244, 247, 252))
    box = ImageChops.difference(image, background).getbbox()
    if box:
        image.crop((0, 0, image.width, min(image.height, box[3] + pad))).save(path)


def shot(page, name: str, crop: bool = True) -> None:
    page.wait_for_timeout(1000)
    path = OUT / name
    page.screenshot(path=str(path), full_page=True)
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
    page.get_by_role("tab", name="오늘").wait_for(timeout=45000)
    page.wait_for_timeout(2000)


def open_tab(page, name: str) -> None:
    page.get_by_role("tab", name=name, exact=True).first.click()
    page.wait_for_timeout(1800)


def capture(browser, base: str) -> None:
    page = browser.new_page(viewport=PC, device_scale_factor=2)
    page.goto(base, wait_until="domcontentloaded")
    page.get_by_text("9 to 10 자습 관리").wait_for(timeout=45000)
    page.wait_for_timeout(1200)
    shot(page, "10_로그인_두로고_헤더.png")

    # ── 이하늘: 확정된 이번 주 계획 → 오늘 계획·교과 병 → 학습 시작 팝업 ──
    login(page, "이하늘", "4321")
    shot(page, "20_오늘_계획과_교과병.png")
    page.get_by_role("button", name="▶ 학습 시작").first.click()
    page.wait_for_timeout(2200)
    shot(page, "22_학습시작_팝업.png")
    ok = page.get_by_role("button", name="확인 — 학습 시작")
    if ok.count():
        ok.first.click()
        page.wait_for_timeout(1500)

    open_tab(page, "주간 학습플랜")
    shot(page, "23_주간학습플랜_확정.png")
    element_shot(page, ".wk", "24_주간학습플랜_표.png")
    page.get_by_role("tab", name="추천 교재").first.click()
    page.wait_for_timeout(1200)
    shot(page, "25_주간학습플랜_추천교재.png")
    page.close()

    # ── 홍길동: 2주차(다음 주) 계획 — 지난주 표를 그대로 보여 주고 고쳐 확정 ──
    page = browser.new_page(viewport=PC, device_scale_factor=2)
    page.goto(base, wait_until="domcontentloaded")
    page.get_by_text("9 to 10 자습 관리").wait_for(timeout=45000)
    login(page, "홍길동", "1234")
    open_tab(page, "주간 학습플랜")
    panel = page.locator("div[role='tabpanel']:visible").first
    panel.get_by_label("주 선택").first.click()
    page.wait_for_timeout(700)
    page.keyboard.press("ArrowDown")      # 12/14 → 다음 주(12/21)
    page.keyboard.press("Enter")
    page.wait_for_timeout(2800)
    shot(page, "26_2주차_지난주계획_불러오기.png")
    page.close()


def capture_close(browser, base: str) -> None:
    page = browser.new_page(viewport=PC, device_scale_factor=2)
    page.goto(base, wait_until="domcontentloaded")
    page.get_by_text("9 to 10 자습 관리").wait_for(timeout=45000)
    login(page, "이하늘", "4321")
    # 오늘 계획 교재 병에서 마감 정산 — 문항/단어/지문 일부 채우기
    spinners = page.get_by_role("spinbutton")
    values = [25, 40, 3, 10, 8]
    for index in range(min(values.__len__(), spinners.count())):
        try:
            spinners.nth(index).fill(str(values[index]))
        except Exception:  # noqa: BLE001
            continue
    page.get_by_label(re.compile("막힌 부분")).fill("통합사회 2단원 개념 정리 못함 — 내일 아침 20분")
    page.get_by_role("button", name="■ 오늘 마감하고 차감 정산").first.click()
    page.wait_for_timeout(2600)
    shot(page, "27_학습마감_팝업.png")
    page.close()


def capture_admin(browser, base: str) -> None:
    page = browser.new_page(viewport=PC, device_scale_factor=2)
    page.goto(f"{base}/?mode=admin", wait_until="domcontentloaded")
    page.get_by_label("관리자 암호").wait_for(timeout=45000)
    page.get_by_label("관리자 암호").fill("2580")
    page.get_by_role("button", name="🔐 관리자 화면 열기").click()
    page.get_by_role("tab", name="이번 주 현황").wait_for(timeout=45000)
    page.wait_for_timeout(2500)
    shot(page, "30_원장_현황.png")
    open_tab(page, "학생별 조회")
    shot(page, "31_원장_주간학습플랜.png")
    page.close()


def capture_phone(browser, base: str) -> None:
    phone = browser.new_page(viewport=PHONE, device_scale_factor=2,
                             is_mobile=True, has_touch=True)
    phone.goto(base, wait_until="domcontentloaded")
    phone.get_by_text("9 to 10 자습 관리").wait_for(timeout=45000)
    login(phone, "이하늘", "4321")
    shot(phone, "40_폰_오늘.png")
    open_tab(phone, "주간 학습플랜")
    shot(phone, "41_폰_주간학습플랜.png")
    phone.close()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.png"):
        old.unlink()

    sys.path.insert(0, str(ROOT))
    from tools.seed_demo import seed

    seed(str(DATA))

    from playwright.sync_api import sync_playwright

    proc_a = start_server(8611, DATA, "2026-12-14T09:20:00")
    proc_b = start_server(8612, DATA, "2026-12-14T22:40:00")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            capture(browser, "http://127.0.0.1:8611")
            capture_close(browser, "http://127.0.0.1:8612")
            capture_admin(browser, "http://127.0.0.1:8611")
            capture_phone(browser, "http://127.0.0.1:8611")
            browser.close()
    finally:
        proc_a.terminate()
        proc_b.terminate()
    print("done", sorted(path.name for path in OUT.glob("*.png")))


if __name__ == "__main__":
    main()
