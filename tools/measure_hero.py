"""히어로 배너 글자 정렬 진단 — 제목·안내의 '줄마다' 실제 글자 상자를 재서 중앙에서 얼마나 벗어났는지 본다.

실행: LD_LIBRARY_PATH=/workspace/libs/usr/lib/x86_64-linux-gnu python3 tools/measure_hero.py [폭...]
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

DATA = ROOT / ".capture-hero"
PORT = 8651
FAKE_NOW = "2026-12-16T21:30:00"

MEASURE = r"""
() => {
  const hero = document.querySelector('.login-hero');
  const hb = hero.getBoundingClientRect();
  const cs = getComputedStyle(hero);
  const padL = parseFloat(cs.paddingLeft), padR = parseFloat(cs.paddingRight);
  const contentCenter = hb.left + padL + (hb.width - padL - padR) / 2;
  const lines = el => {
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    const chars = [];
    while (walker.nextNode()) {
      const node = walker.currentNode;
      for (let i = 0; i < node.length; i++) {
        const r = document.createRange();
        r.setStart(node, i); r.setEnd(node, i + 1);
        const rects = r.getClientRects();
        if (!rects.length) continue;
        const rect = rects[0];
        chars.push({ch: node.data[i], top: Math.round(rect.top),
                    left: rect.left, right: rect.right});
      }
    }
    const groups = [];
    for (const c of chars) {
      if (/^\s*$/.test(c.ch)) continue;
      let g = groups.find(x => Math.abs(x.top - c.top) <= 4);
      if (!g) { g = {top: c.top, left: c.left, right: c.right, text: ''}; groups.push(g); }
      g.left = Math.min(g.left, c.left);
      g.right = Math.max(g.right, c.right);
      g.text += c.ch;
    }
    return groups.map(g => ({text: g.text, left: +g.left.toFixed(1), right: +g.right.toFixed(1),
      center: +((g.left + g.right) / 2).toFixed(1),
      off: +(((g.left + g.right) / 2) - contentCenter).toFixed(1),
      width: +(g.right - g.left).toFixed(1)}));
  };
  const h2 = hero.querySelector('h2');
  const sub = hero.querySelector('.lh-sub');
  const kicker = hero.querySelector('.lh-kicker');
  const hb2 = h2.getBoundingClientRect(), sb = sub.getBoundingClientRect();
  return {
    viewport: window.innerWidth,
    hero: {left: +hb.left.toFixed(1), right: +hb.right.toFixed(1), width: +hb.width.toFixed(1),
           contentCenter: +contentCenter.toFixed(1)},
    h2: {left: +hb2.left.toFixed(1), width: +hb2.width.toFixed(1),
         align: getComputedStyle(h2).textAlign, font: getComputedStyle(h2).fontSize,
         letterSpacing: getComputedStyle(h2).letterSpacing},
    sub: {left: +sb.left.toFixed(1), width: +sb.width.toFixed(1),
          align: getComputedStyle(sub).textAlign, font: getComputedStyle(sub).fontSize},
    kickerAlign: kicker ? getComputedStyle(kicker).textAlign : null,
    titleLines: lines(h2),
    subLines: lines(sub),
    kickerLines: kicker ? lines(kicker) : [],
  };
}
"""


def main() -> None:
    widths = [int(w) for w in sys.argv[1:]] or [360, 390, 412, 1280]
    DATA.mkdir(parents=True, exist_ok=True)
    proc = start_server(PORT, DATA, FAKE_NOW)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for width in widths:
                page = browser.new_page(viewport={"width": width, "height": 900},
                                        device_scale_factor=2)
                page.goto(f"http://127.0.0.1:{PORT}/?mode=seminar", wait_until="load")
                page.wait_for_timeout(4500)
                import json
                print(f"--- width {width}")
                print(json.dumps(page.evaluate(MEASURE), ensure_ascii=False, indent=1))
                page.close()
            browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=20)


if __name__ == "__main__":
    main()
