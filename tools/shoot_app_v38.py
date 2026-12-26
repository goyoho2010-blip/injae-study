"""v3.8 화면 검증 — 원장님 '자기주도 학습 플랜 (엑셀형)' 칸 클릭 → 교재 병 변화상.

실행: LD_LIBRARY_PATH=/workspace/libs/usr/lib/x86_64-linux-gnu python3 tools/shoot_app_v38.py
결과: /workspace/tmp/verify_v38_plan_bottle_*.png (데모 가명 데이터: 홍길동·김인재·이하늘)

검증 내용(PC 1440 / 휴대폰 390 폭)
- 원장님 로그인 화면 버전이 v3.8인지
- 학습 칸 클릭 → 아래에 교재 병 카드(남은 양·진행률·차감 이력) 표시
- 교재 병이 없는 학습 칸 클릭 → "연결된 교재 병이 아직 없습니다"
- 완독한 교재 병 칸 클릭 → "완독 (남은 0%)"
- 고정 칸 클릭 → "고정 시간", 빈 칸 클릭 → "학습 내용 없음"
- iframe 높이가 내용에 맞춰 늘어나는지(상세 패널이 잘리지 않는지)
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

for _var in ("SUPABASE_URL", "SUPABASE_KEY"):
    os.environ.pop(_var, None)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.shoot_app_v3 import start_server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

OUT = ROOT.parents[1] / "tmp"
DATA = ROOT / ".capture-v38"
PHONE = {"width": 390, "height": 844}
PC = {"width": 1440, "height": 1100}
PORT = 8638
FAKE_NOW = "2026-12-14T09:30:00"     # 월요일 — 데모 주(2026-12-14)의 이번 주
WEEK = date(2026, 12, 14)


def _seed() -> None:
    subprocess.run([sys.executable, "tools/seed_demo.py", str(DATA)], cwd=str(ROOT), check=True)
    import weekly as wk
    from storage import Store

    store = Store(data_dir=str(DATA))
    hong = store.find_student("홍길동", "1234")
    plan = store.get_plan_full(hong["id"], WEEK)
    cells = wk.set_cell(plan["weekly"]["cells"], "sat", "14:00", "history",
                        "큰별 한국사", "10페이지", 10, "페이지")   # 완독 병(90/90)과 매칭되는 칸
    plan["weekly"]["cells"] = cells
    store.save_plan(hong["id"], WEEK, plan)

    # 김인재 — 한국사 병이 없으니 같은 과목 병도 없다 → '병 없는 칸' 안내용(병 미등록 칸)
    kim = store.find_student("김인재", "5678")
    kim_plan = store.get_plan_full(kim["id"], WEEK)
    kim_cells = wk.set_cell(kim_plan["weekly"]["cells"], "sat", "14:00", "history",
                            "한국사 자이스토리", "10페이지", 10, "페이지")
    kim_plan["weekly"]["cells"] = kim_cells
    store.save_plan(kim["id"], WEEK, kim_plan)


def _grid_frame(page):
    for _ in range(20):
        for frame in page.frames:
            try:
                if frame.locator("#plan-detail").count() > 0:
                    return frame
            except Exception:  # noqa: BLE001
                continue
        page.wait_for_timeout(500)
    raise RuntimeError("학습플랜 iframe을 찾지 못했습니다")


def _admin_login(page, base: str) -> str:
    page.goto(f"{base}/?mode=admin", wait_until="domcontentloaded")
    page.get_by_label("관리자 암호").wait_for(timeout=45000)
    version_text = page.locator(".login-hero").inner_text()
    page.get_by_label("관리자 암호").fill("2580")
    page.get_by_role("button", name="🔐 관리자 화면 열기").click()
    page.get_by_role("tab", name="이번 주 현황").wait_for(timeout=45000)
    page.get_by_role("tab", name="학생별 조회").click()
    page.wait_for_timeout(1500)
    return version_text


def _pick_student(page, name: str) -> None:
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(400)
    box = page.get_by_label("학생", exact=True)
    box.scroll_into_view_if_needed()
    box.click()
    page.wait_for_timeout(500)
    opt = page.get_by_role("option", name=re.compile(name))
    opt.first.wait_for(timeout=10000)
    opt.first.click()
    page.wait_for_timeout(2500)


def _open_cell(page, frame, key: str, tap: bool = False) -> str:
    cell = frame.locator(f"td[data-key='{key}']")
    cell.scroll_into_view_if_needed()
    if tap:
        cell.tap()
    else:
        cell.click()
    frame.locator("#plan-detail").wait_for(state="visible", timeout=5000)
    page.wait_for_timeout(400)
    return frame.locator("#plan-detail").inner_text()


def _shot_frame(page, frame, frame_el, name: str) -> None:
    frame_el.scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    frame_el.screenshot(path=str(OUT / name))
    print("saved", name)


def _shot_phone_panel(page, frame, name: str) -> None:
    """휴대폰 폭 — 상세 패널을 화면 위쪽으로 올려 뷰포트 캡처(요소 캡처는 휴대폰 에뮬레이션에서 잘림)."""
    frame.locator("#plan-detail").evaluate("e => e.scrollIntoView({block: 'center'})")
    page.wait_for_timeout(500)
    page.screenshot(path=str(OUT / name))
    print("saved", name)


def verify_pc(browser, base: str) -> None:
    page = browser.new_page(viewport=PC, device_scale_factor=2)
    version_text = _admin_login(page, base)
    print("[PC] 로그인 화면 버전:", version_text.replace("\n", " | "))
    assert "v3.8" in version_text, version_text

    _pick_student(page, "홍길동")
    frame = _grid_frame(page)
    frame_el = frame.frame_element()
    page.wait_for_timeout(800)
    before = frame_el.bounding_box()
    print("[PC] iframe 높이(열기 전):", before and round(before["height"]))

    # 1) 학습 칸(교재 병 있음) — 월 09:00 수학 마플 수1
    text = _open_cell(page, frame, "mon|09:00")
    print("[PC] mon|09:00 패널:", text.replace("\n", " / ")[:400])
    assert "마플 수1" in text and "남은 525 / 600 문항" in text
    assert "날짜별 차감 이력" in text and "88%" in text
    assert frame.locator("td[data-key='mon|09:00'].selected").count() == 1
    after = frame_el.bounding_box()
    print("[PC] iframe 높이(패널 열림):", after and round(after["height"]))
    assert after and before and after["height"] > before["height"] + 80, (before, after)
    _shot_frame(page, frame, frame_el, "verify_v38_plan_bottle_pc_study.png")

    # 2) 교재 병이 없는 학습 칸 — 김인재: 토 14:00 한국사(한국사 병 미등록)
    _pick_student(page, "김인재")
    frame = _grid_frame(page)
    frame_el = frame.frame_element()
    page.wait_for_timeout(800)
    text = _open_cell(page, frame, "sat|14:00")
    print("[PC] 김인재 sat|14:00 패널:", text.replace("\n", " / ")[:200])
    assert "연결된 교재 병이 아직 없습니다" in text
    _shot_frame(page, frame, frame_el, "verify_v38_plan_bottle_pc_nobottle.png")

    # 다시 홍길동으로 — 완독한 교재 병 칸 등 나머지 확인
    _pick_student(page, "홍길동")
    frame = _grid_frame(page)
    frame_el = frame.frame_element()
    page.wait_for_timeout(800)

    # 3) 완독한 교재 병 칸 — 토 14:00 한국사 큰별 한국사(90/90 완독)
    text = _open_cell(page, frame, "sat|14:00")
    print("[PC] sat|14:00 패널:", text.replace("\n", " / ")[:300])
    assert "큰별 한국사" in text and "완독 (남은 0%)" in text and "남은 0 / 90 페이지" in text
    assert "wk-cell-badge done" in frame.locator("td[data-key='sat|14:00']").inner_html()
    _shot_frame(page, frame, frame_el, "verify_v38_plan_bottle_pc_complete.png")

    # 4) 고정 칸 — 월 08:00 VOCA
    text = _open_cell(page, frame, "mon|08:00")
    print("[PC] mon|08:00 패널:", text.replace("\n", " / ")[:200])
    assert "고정 시간" in text and "VOCA" in text

    # 5) 빈 칸 — 일 22:00
    text = _open_cell(page, frame, "sun|22:00")
    print("[PC] sun|22:00 패널:", text.replace("\n", " / ")[:200])
    assert "학습 내용 없음" in text

    # 6) 칸 안 잔량 배지(누르기 전에도 보임)
    badge = frame.locator("td[data-key='mon|09:00'] .wk-cell-badge").inner_text()
    print("[PC] mon|09:00 배지:", badge)
    assert badge == "남은 88%"

    # 7) 클릭 반응 속도(서버 왕복 없이 즉시)
    ms = frame.evaluate(
        """() => {
          const t0 = performance.now();
          document.querySelector("td[data-key='mon|10:00']").click();
          const shown = !document.getElementById('plan-detail').hidden;
          return {ms: performance.now() - t0, shown: shown,
                  text: document.getElementById('plan-detail').innerText.slice(0, 60)};
        }"""
    )
    print("[PC] 클릭→패널 표시:", ms)
    assert ms["shown"] and ms["ms"] < 100
    assert "워드마스터" in ms["text"]

    page.close()


def verify_phone(browser, base: str) -> None:
    page = browser.new_page(viewport=PHONE, device_scale_factor=2, is_mobile=True, has_touch=True)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    _admin_login(page, base)
    _pick_student(page, "홍길동")
    frame = _grid_frame(page)
    frame_el = frame.frame_element()
    page.wait_for_timeout(800)

    # 가로 스크롤 안에서도 학습 칸을 탭하면 패널이 열린다
    text = _open_cell(page, frame, "mon|09:00", tap=True)
    print("[폰] mon|09:00 패널:", text.replace("\n", " / ")[:300])
    assert "마플 수1" in text and "남은 525 / 600 문항" in text
    box = frame.locator("#plan-detail").bounding_box()
    print("[폰] 패널 폭:", box and round(box["width"]), "viewport:", PHONE["width"])
    assert box and box["width"] <= PHONE["width"]
    _shot_frame(page, frame, frame_el, "verify_v38_plan_bottle_phone_study.png")
    _shot_phone_panel(page, frame, "verify_v38_plan_bottle_phone_panel.png")

    text = _open_cell(page, frame, "wed|19:00", tap=True)
    print("[폰] wed|19:00 패널:", text.replace("\n", " / ")[:200])
    assert "연결된 교재 병이 아직 없습니다" not in text      # 홍길동은 탐구2 병도 있다
    _shot_phone_panel(page, frame, "verify_v38_plan_bottle_phone_study2.png")

    _pick_student(page, "김인재")
    frame = _grid_frame(page)
    frame_el = frame.frame_element()
    page.wait_for_timeout(800)
    text = _open_cell(page, frame, "sat|14:00", tap=True)
    print("[폰] 김인재 sat|14:00 패널:", text.replace("\n", " / ")[:200])
    assert "연결된 교재 병이 아직 없습니다" in text
    _shot_phone_panel(page, frame, "verify_v38_plan_bottle_phone_nobottle.png")

    assert not errors, errors
    page.close()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    _seed()
    proc = start_server(PORT, DATA, FAKE_NOW)
    try:
        base = f"http://127.0.0.1:{PORT}"
        with sync_playwright() as p:
            browser = p.chromium.launch()
            verify_pc(browser, base)
            verify_phone(browser, base)
            browser.close()
        print("v3.8 화면 검증 통과")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            proc.kill()


if __name__ == "__main__":
    main()
