"""설명회 신청 히어로 배너 두 줄 정렬 확인용 화면 캡처.

모바일 카톡 인앱 브라우저 폭(360·412)에서 제목·안내가 낱말 중간에서 꺾이지 않는지 본다.
실행: LD_LIBRARY_PATH=/workspace/libs/usr/lib/x86_64-linux-gnu python3 tools/shoot_hero_fix.py
결과: reports/2026-12-16-injae-seminar-hero-center/*.png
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
from tools.measure_hero import MEASURE  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

OUT = ROOT.parents[1] / "reports" / "2026-12-16-injae-seminar-hero-center"
DATA = ROOT / ".capture-hero2"
PORT = 8642
FAKE_NOW = "2026-12-16T21:30:00"


def shot(page, name: str) -> None:
    page.wait_for_timeout(800)
    page.screenshot(path=str(OUT / name), full_page=True)
    print("saved", name)


def hero_lines(page) -> dict:
    return page.evaluate(
        """() => {
            const h2 = document.querySelector('.login-hero h2');
            const sub = document.querySelector('.login-hero .lh-sub');
            const rect = el => { const r = el.getBoundingClientRect();
                return {w: Math.round(r.width), h: Math.round(r.height)}; };
            const lineCount = el => {
                const r = el.getClientRects();
                return Math.round(el.getBoundingClientRect().height /
                    parseFloat(getComputedStyle(el).lineHeight));
            };
            return {
                titleText: h2.innerText, titleBox: rect(h2), titleLines: lineCount(h2),
                subText: sub.innerText, subBox: rect(sub), subLines: lineCount(sub),
                titleFont: getComputedStyle(h2).fontSize, subFont: getComputedStyle(sub).fontSize,
                heroW: rect(document.querySelector('.login-hero')).w,
            };
        }"""
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    DATA.mkdir(parents=True, exist_ok=True)
    proc = start_server(PORT, DATA, FAKE_NOW)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for width, name in ((360, "01_폰360_설명회신청.png"),
                                (412, "02_폰412_설명회신청.png"),
                                (390, "03_폰390_설명회신청.png")):
                page = browser.new_page(viewport={"width": width, "height": 900},
                                        device_scale_factor=2)
                page.goto(f"http://127.0.0.1:{PORT}/?mode=seminar", wait_until="load")
                page.wait_for_timeout(4500)
                shot(page, name)
                print(width, hero_lines(page))
                import json
                print(json.dumps(page.evaluate(MEASURE), ensure_ascii=False))
                page.close()

            page = browser.new_page(viewport={"width": 1280, "height": 1000})
            page.goto(f"http://127.0.0.1:{PORT}/?mode=seminar", wait_until="load")
            page.wait_for_timeout(4000)
            shot(page, "04_PC_설명회신청.png")
            print("pc", hero_lines(page))
            import json
            print(json.dumps(page.evaluate(MEASURE), ensure_ascii=False))
            browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=20)


if __name__ == "__main__":
    main()
