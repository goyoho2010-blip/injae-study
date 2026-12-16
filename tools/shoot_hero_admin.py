"""히어로 배너 정렬 확인 — 설명회 신청 · 원장님 신청 명단(단독) 두 화면의 글자 중심을 잰다."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

for _var in ("SUPABASE_URL", "SUPABASE_KEY"):
    os.environ.pop(_var, None)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.shoot_app_v3 import start_server  # noqa: E402
from tools.measure_hero import MEASURE  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

OUT = ROOT.parents[1] / "reports" / "2026-12-16-injae-seminar-hero-center"
DATA = ROOT / ".capture-hero2"
PORT = 8653
FAKE_NOW = "2026-12-16T21:30:00"


def main() -> None:
    proc = start_server(PORT, DATA, FAKE_NOW)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 412, "height": 900}, device_scale_factor=2)
            page.goto(f"http://127.0.0.1:{PORT}/?mode=seminar_admin", wait_until="load")
            page.wait_for_timeout(4500)
            page.get_by_label("관리자 암호").fill("2580")
            page.get_by_role("button", name="🔐 관리자 화면 열기").click()
            page.wait_for_timeout(4000)
            page.screenshot(path=str(OUT / "05_폰412_원장_신청명단.png"), full_page=True)
            print("admin", json.dumps(page.evaluate(MEASURE), ensure_ascii=False))
            page.close()
            browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=20)


if __name__ == "__main__":
    main()
