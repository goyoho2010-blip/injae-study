"""v2 화면 캡처 — 실제 Streamlit 앱을 띄워 Playwright로 찍는다.

실행: LD_LIBRARY_PATH=/workspace/libs/usr/lib/x86_64-linux-gnu python3 tools/shoot_app.py
- 09:20 서버: 오늘(🔥 연속 정시·📝 복습 메모·지각 안내·교재 병·보류·🏆 트로피 선반)·주간/월간·정규 시간표/고정·교재 이력·원장님
- 23:10 서버: 마감 지각 화면 + 📝 내일 바로 볼 1줄 메모 입력/저장
- 결과: /workspace/tmp/injae-study/*.png (이전 캡처는 v1/ 폴더로 옮긴다)

Streamlit은 화면 안쪽이 아니라 문서가 스크롤되지 않아 full_page가 화면만 잡는다.
그래서 **아주 긴 뷰포트(1440×5800)** 로 한 번에 그린 뒤 아래 여백을 잘라 낸다.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT.parents[1] / "tmp" / "injae-study"
DATA_A = ROOT / ".capture-data-a"
DATA_B = ROOT / ".capture-data-b"
PC = {"width": 1440, "height": 5800}
PHONE = {"width": 390, "height": 4300}


def _health(port: int) -> bool:
    try:
        with urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=1) as res:
            return res.status == 200
    except Exception:  # noqa: BLE001
        return False


def start_server(port: int, data_dir: Path, fake_now: str) -> subprocess.Popen:
    env = os.environ.copy()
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
    """아래쪽 배경 여백을 잘라 화면 높이를 내용에 맞춘다."""
    from PIL import Image, ImageChops

    image = Image.open(path).convert("RGB")
    background = Image.new("RGB", image.size, (244, 247, 252))
    box = ImageChops.difference(image, background).getbbox()
    if box:
        bottom = min(image.height, box[3] + pad)
        image.crop((0, 0, image.width, bottom)).save(path)


def shot(page, name: str, full: bool = True, crop: bool = True) -> None:
    page.wait_for_timeout(900)
    path = OUT / name
    page.screenshot(path=str(path), full_page=full)
    if crop:
        _crop(path)
    print("saved", name)


def element_shot(page, selector: str, name: str, nth: int = 0) -> None:
    locator = page.locator(selector + ":visible").nth(nth)
    locator.scroll_into_view_if_needed()
    page.wait_for_timeout(500)
    locator.screenshot(path=str(OUT / name))
    print("saved", name)


def login(page, name: str, last4: str) -> None:
    page.get_by_label("이름").fill(name)
    page.get_by_label("휴대폰 번호 뒤 4자리").fill(last4)
    page.get_by_role("button", name="들어가기").click()
    page.get_by_role("tab", name="오늘").wait_for(timeout=40000)
    page.wait_for_timeout(1800)


def open_tab(page, name: str) -> None:
    page.get_by_role("tab", name=name).click()
    page.wait_for_timeout(1700)


def admin_login(page, base: str) -> None:
    page.goto(f"{base}/?mode=admin", wait_until="domcontentloaded")
    page.get_by_label("관리자 암호").wait_for(timeout=30000)
    page.get_by_label("관리자 암호").fill("2580")
    page.get_by_role("button", name="🔐 관리자 화면 열기").click()
    page.get_by_role("tab", name="이번 주 현황").wait_for(timeout=40000)
    page.wait_for_timeout(1800)


def capture_student_pc(browser, base: str) -> None:
    # ── 이하늘: 시작 전 → 지각 시작 → 병 열림 → 보류 ─────────────
    page = browser.new_page(viewport=PC, device_scale_factor=2)
    page.goto(base, wait_until="domcontentloaded")
    page.get_by_text("9 to 10 자습 관리").wait_for(timeout=40000)
    page.wait_for_timeout(800)
    shot(page, "10_앱_로그인.png")

    login(page, "이하늘", "4321")
    shot(page, "11_앱_오늘_시작전.png")
    element_shot(page, ".streak-card", "60_앱_연속정시_카드.png")
    element_shot(page, ".memo-card", "61_앱_복습메모_카드.png")

    page.get_by_role("button", name="▶ 오늘 시작").click()
    page.get_by_text("늦었습니다 (지각)").first.wait_for(timeout=30000)
    page.wait_for_timeout(1200)
    shot(page, "12_앱_지각안내.png")
    element_shot(page, ".bottle-row", "13_앱_교재병_카드.png")

    page.get_by_role("button", name="⏸️ 보류").first.click()
    page.wait_for_timeout(1800)
    shot(page, "14_앱_오늘_보류.png")

    open_tab(page, "주간 30분 플랜")
    shot(page, "15_앱_주간30분플랜.png")
    open_tab(page, "월간 플래너")
    shot(page, "16_앱_월간플래너.png")
    open_tab(page, "정규 시간표")
    shot(page, "17_앱_정규시간표.png")
    element_shot(page, ".hg-wrap", "18_앱_교과시간_고정.png")
    open_tab(page, "교재 병")
    shot(page, "19_앱_교재병_이력.png")
    page.close()

    # ── 홍길동: 경고·보류·이력이 풍부 ────────────────────────────
    page = browser.new_page(viewport=PC, device_scale_factor=2)
    page.goto(base, wait_until="domcontentloaded")
    page.get_by_text("9 to 10 자습 관리").wait_for(timeout=40000)
    login(page, "홍길동", "1234")
    shot(page, "20_앱_오늘_경고와_보류.png")
    element_shot(page, ".trophy-shelf", "62_앱_완독트로피_선반.png")
    open_tab(page, "교재 병")
    shot(page, "21_앱_교재병_관리.png")
    page.close()


def capture_admin(browser, base: str) -> None:
    page = browser.new_page(viewport=PC, device_scale_factor=2)
    admin_login(page, base)
    # 첫 학생 묶음을 펼쳐 병·경고를 보여 준다
    page.get_by_text("홍길동 · 고1 1-3", exact=False).first.click()
    page.wait_for_timeout(1200)
    shot(page, "30_앱_원장_현황.png")
    element_shot(page, "details[open]", "34_앱_원장_학생카드.png")
    element_shot(page, ".trophy-shelf", "35_앱_원장_트로피_선반.png")

    open_tab(page, "학생별 조회")
    shot(page, "31_앱_원장_학생조회.png")
    element_shot(page, ".bottle-row", "32_앱_원장_교재병_카드.png")
    element_shot(page, ".mg", "33_앱_원장_월간.png")
    capture_roster(page, base)
    page.close()


def capture_roster(page, base: str) -> None:
    """명부 관리 — 수기 등록 → 명부 반영 → 개별 삭제(2단계) → 삭제 완료까지.

    시험용 학생('테스트학생')을 넣었다가 그 학생만 지우므로 데모 명부는 그대로 남는다.
    수기 등록 뒤에는 관리자 화면을 다시 열어(Streamlit이 남긴 옛 위젯 노드가 섞이지 않게) 지운다.
    """
    open_tab(page, "명부 관리")
    shot(page, "70_원장_명부관리.png")

    page.get_by_label("이름 *").fill("테스트학생")
    page.get_by_label("학교").fill("횡성고등학교")
    page.get_by_label("학년").fill("고1")
    page.get_by_label("반").fill("1-8")
    page.get_by_label("휴대폰 뒤 4자리 *").fill("7777")
    shot(page, "75_원장_수기등록_입력.png", crop=False)
    page.get_by_role("button", name="✅ 확인 — 이 학생 명부에 등록").last.click()
    page.wait_for_timeout(2500)
    shot(page, "76_원장_수기등록_완료.png")

    # 새로 고치면 세션이 새로 생겨 비밀번호를 다시 묻는다 → 한 번 더 통과한 뒤 명부 탭으로.
    admin_login(page, base)
    open_tab(page, "명부 관리")

    # 방금 넣은 시험용 학생을 목록에서 이름으로 고른다.
    page.get_by_label("지울 학생").click()
    page.wait_for_timeout(800)
    page.get_by_role("option", name="테스트학생", exact=False).click()
    page.wait_for_timeout(1800)
    shot(page, "72_원장_삭제_안내.png", crop=False)
    page.get_by_text("위 학생과 기록을 함께 지우는 것에 동의합니다").click()
    page.wait_for_timeout(1400)
    shot(page, "73_원장_삭제_확인.png")
    page.get_by_role("button", name="🗑️ 삭제 확인 — 선택한 학생 지우기").click()
    page.wait_for_timeout(3000)
    shot(page, "74_원장_삭제_완료.png")


def capture_phone(browser, base: str) -> None:
    phone = browser.new_page(viewport=PHONE, device_scale_factor=2,
                             is_mobile=True, has_touch=True)
    phone.goto(base, wait_until="domcontentloaded")
    phone.get_by_text("9 to 10 자습 관리").wait_for(timeout=40000)
    login(phone, "홍길동", "1234")
    shot(phone, "40_폰_오늘.png")
    open_tab(phone, "주간 30분 플랜")
    shot(phone, "41_폰_주간플랜.png")
    open_tab(phone, "정규 시간표")
    shot(phone, "42_폰_정규시간표.png")
    from PIL import Image

    path = OUT / "42_폰_정규시간표.png"
    image = Image.open(path)
    image.crop((0, 0, image.width, min(image.height, 2400))).save(path)
    phone.close()


def capture_close_late(browser, base: str) -> None:
    """23:10 — 마감을 늦게 눌렀을 때의 안내와 차감 + 📝 1줄 메모."""
    page = browser.new_page(viewport=PC, device_scale_factor=2)
    page.goto(base, wait_until="domcontentloaded")
    page.get_by_text("9 to 10 자습 관리").wait_for(timeout=40000)
    login(page, "이하늘", "4321")
    page.get_by_role("spinbutton", name=re.compile("기출의 미래")).fill("20")
    page.get_by_label(re.compile("막힌 부분")).fill(
        "통합사회 2단원 개념 정리 못함 — 내일 아침 20분")
    shot(page, "51_앱_마감_1줄메모_입력.png")
    page.get_by_role("button", name="■ 오늘 마감하고 차감 정산").click()
    page.get_by_text("늦었습니다 (마감 지각)").first.wait_for(timeout=30000)
    page.wait_for_timeout(1500)
    shot(page, "50_앱_마감지각.png")
    page.close()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    v1 = OUT / "v1"
    v1.mkdir(exist_ok=True)
    for old in OUT.glob("*.png"):
        shutil.move(str(old), str(v1 / old.name))

    sys.path.insert(0, str(ROOT))
    from tools.seed_demo import seed

    seed(str(DATA_A))
    store_b = seed(str(DATA_B))
    haneul = store_b.find_student("이하늘", "4321")
    store_b.save_session(haneul["id"], "2026-12-11", started_at="09:05", start_deadline="09:00",
                         start_late=False, start_late_min=0)

    from playwright.sync_api import sync_playwright

    proc_a = start_server(8611, DATA_A, "2026-12-11T09:20:00")
    proc_b = start_server(8612, DATA_B, "2026-12-11T23:10:00")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            capture_student_pc(browser, "http://127.0.0.1:8611")
            capture_admin(browser, "http://127.0.0.1:8611")
            capture_phone(browser, "http://127.0.0.1:8611")
            capture_close_late(browser, "http://127.0.0.1:8612")
            browser.close()
    finally:
        proc_a.terminate()
        proc_b.terminate()
    print("done", sorted(path.name for path in OUT.glob("*.png")))


if __name__ == "__main__":
    main()
