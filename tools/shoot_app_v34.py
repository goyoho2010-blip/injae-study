"""v3.4 화면 캡처 — 설명회 참석 신청(학생·학부모 링크)과 원장님 신청 명단.

실행: LD_LIBRARY_PATH=/workspace/libs/usr/lib/x86_64-linux-gnu python3 tools/shoot_app_v34.py
결과: reports/2026-12-16-injae-v34-seminar/*.png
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

from tools.shoot_app_v3 import start_server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

OUT = ROOT.parents[1] / "reports" / "2026-12-16-injae-v34-seminar"
DATA = ROOT / ".capture-v34"
PHONE = {"width": 390, "height": 1400}
PC = {"width": 1440, "height": 2400}
PORT = 8632


def _seed() -> None:
    subprocess.run([sys.executable, "tools/seed_demo.py", str(DATA)], cwd=str(ROOT), check=True)
    from storage import Store

    store = Store(data_dir=str(DATA))
    store.clear_seminar_applications()
    for stamp, grade, name, note in (
        ("2026-12-16T19:40:00", "고1 목 6시", "박학부모", "학부모 동반, 횡성고"),
        ("2026-12-16T19:52:00", "고1 목 6시", "김학생", "횡성여고"),
        ("2026-12-16T20:05:00", "고2 목 7시30분", "이학생", ""),
    ):
        os.environ["INJAE_FAKE_NOW"] = stamp
        store.add_seminar_application(grade, name, note)
    os.environ["INJAE_FAKE_NOW"] = "2026-12-16T20:30:00"


def shot(page, name: str) -> None:
    page.wait_for_timeout(800)
    page.screenshot(path=str(OUT / name), full_page=True)
    print("saved", name)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    _seed()
    proc = start_server(PORT, DATA, "2026-12-16T20:30:00")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()

            # ── 폰: 학생·학부모 신청 화면 ─────────────────────────────
            page = browser.new_page(viewport=PHONE, device_scale_factor=2)
            page.goto(f"http://127.0.0.1:{PORT}/?mode=seminar", wait_until="load")
            page.wait_for_timeout(4000)
            shot(page, "01_폰_설명회신청_빈화면.png")

            page.get_by_text("고1 · 목요일 6시").click()
            page.get_by_label("이름", exact=True).fill("최학부모")
            page.get_by_label("메모 (선택)").fill("학부모 동반, 횡성고")
            page.wait_for_timeout(500)
            shot(page, "02_폰_설명회신청_작성.png")

            page.get_by_role("button", name="참석 신청 접수").click()
            page.wait_for_timeout(3500)
            shot(page, "03_폰_설명회신청_완료.png")

            # ── PC: 원장님 명단(?mode=seminar_admin) ───────────────────
            page2 = browser.new_page(viewport=PC)
            page2.goto(f"http://127.0.0.1:{PORT}/?mode=seminar_admin", wait_until="load")
            page2.wait_for_timeout(3500)
            page2.get_by_label("관리자 암호").fill("2580")
            page2.get_by_role("button", name="관리자 화면 열기").click()
            page2.wait_for_timeout(4000)
            shot(page2, "04_PC_설명회명단_바로열기.png")

            # ── PC: 원장님 전체 화면 → 📋 설명회 신청 탭 ────────────────
            page2.goto(f"http://127.0.0.1:{PORT}/?mode=admin", wait_until="load")
            page2.wait_for_timeout(3000)
            page2.get_by_label("관리자 암호").fill("2580")
            page2.get_by_role("button", name="관리자 화면 열기").click()
            page2.wait_for_timeout(3500)
            page2.get_by_role("tab", name="📋 설명회 신청").click()
            page2.wait_for_timeout(2500)
            shot(page2, "05_PC_원장_설명회신청_탭.png")

            browser.close()
    finally:
        proc.terminate()
    print("done", OUT)


if __name__ == "__main__":
    main()
