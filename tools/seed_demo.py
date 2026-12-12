"""데모용 로컬 DB 채우기 — 실서버에 올리기 전에 화면을 그대로 확인할 때 쓴다.

실행: python3 tools/seed_demo.py [데이터폴더]
기본 폴더: work/injae-study/.demo-data (앱 실행 시 INJAE_DATA_DIR 로 지정)

- 이번 주·다음 주 반별 교과시간(📌 고정), 30분 플랜, 교재 병 3~4개와 차감 기록
- 오늘 하루 시작/마감(지각 포함), 보류 교재 1개, 미실행 경고 교재 1개
- 학습효율 3대 기능 확인용: 🏆 완독 교재(트로피 선반), 📝 어제 마감 1줄 메모,
  🔥 연속 정시 스트릭(김인재 5일·이하늘 2일, 홍길동은 오늘 지각으로 끊김)
- 이미 있는 데모 DB는 지우고 새로 만든다(데모 전용 폴더만).
"""

from __future__ import annotations

import os
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import bottles as bt                # noqa: E402
import plan_service as ps           # noqa: E402
import timetable as tt              # noqa: E402
import weekly as wk                 # noqa: E402
from storage import Store           # noqa: E402

DEFAULT_DIR = ROOT / ".demo-data"
TODAY = date(2026, 12, 14)          # 월요일 — 이번 주 2026-12-14

# 자기주도 학습 플랜(엑셀형) — (시간칸, 과목, 목표량, 단위)
WEEKLY_ROWS = {
    "mon": [("09:00", "math", 30, "문항"), ("10:00", "english", 40, "단어"),
            ("11:00", "korean", 3, "지문"), ("13:00", "math", 20, "문항"),
            ("22:00", "korean", 2, "지문")],
    "tue": [("09:00", "math", 30, "문항"), ("10:00", "korean", 3, "지문"),
            ("11:00", "english", 40, "단어"), ("13:00", "korean", 2, "지문"),
            ("22:00", "english", 30, "단어")],
    "wed": [("09:00", "korean", 3, "지문"), ("10:00", "math", 30, "문항"),
            ("11:00", "english", 40, "단어"), ("14:00", "inquiry1", 10, "페이지"),
            ("19:00", "inquiry2", 8, "페이지")],
    "thu": [("09:00", "math", 30, "문항"), ("10:00", "english", 40, "단어"),
            ("11:00", "korean", 3, "지문"), ("13:00", "math", 20, "문항"),
            ("22:00", "korean", 2, "지문")],
    "fri": [("09:00", "english", 40, "단어"), ("10:00", "korean", 3, "지문"),
            ("11:00", "math", 30, "문항"), ("14:00", "inquiry1", 10, "페이지"),
            ("19:00", "inquiry2", 8, "페이지")],
    "sat": [("09:00", "math", 20, "문항"), ("10:00", "english", 30, "단어"),
            ("11:00", "korean", 2, "지문")],
}


def _backdate(store: Store, bottles: list, day: date) -> None:
    """데모용 — 방금 만든 병의 생성일을 '그 주'로 맞춘다(시험 시계와 실제 날짜 차이로
    미실행 경고가 뜨지 않게). 로컬 SQLite 데모에서만 쓴다."""
    if store.mode != "로컬 SQLite" or not bottles:
        return
    import sqlite3

    with sqlite3.connect(store.db) as conn:
        for bottle in bottles:
            conn.execute("UPDATE study_bottles SET created_at=? WHERE id=?",
                         (f"{day.isoformat()}T00:00:00", bottle["id"]))


def demo_weekly(store: Store, student: dict, week: date, books: dict[str, str],
                confirm: bool = True) -> dict:
    """엑셀형 주간 플랜 채우기 — 목표량이 있는 교재는 병으로 연결한다."""
    plan = store.get_plan_full(student["id"], week)
    cells = plan["weekly"]["cells"]
    for day, rows in WEEKLY_ROWS.items():
        for row, subject, qty, unit in rows:
            cells = wk.set_cell(cells, day, row, subject, books.get(subject, ""),
                                f"{qty}{unit}", qty, unit)
    weekly = dict(plan["weekly"])
    weekly["cells"] = cells
    if confirm:
        result = wk.ensure_bottles(store, student["id"], cells, weekly.get("links"))
        _backdate(store, result["created"], TODAY)
        weekly.update({"status": wk.STATUS_CONFIRMED,
                       "confirmed_at": "2026-12-13T21:40:00",
                       "links": result["links"]})
    else:
        weekly["status"] = wk.STATUS_DRAFT
        weekly["confirmed_at"] = ""
    plan["weekly"] = weekly
    store.save_plan(student["id"], week, plan)
    return plan


def demo_plan(week: date, pin: bool = True) -> dict:
    plan = ps.default_plan()
    books = {
        "math": "마플 수1", "english": "워드마스터", "korean": "매3비",
        "inquiry1": "완자 통합사회", "history": "큰별 한국사", "inquiry2": "완자 통합과학",
    }
    weeks = {
        "mon": {"1": "math", "2": "math", "3": "english", "4": "korean",
                "5": "english", "6": "math", "7": "korean",
                "8": "math", "9": "korean", "10": "english", "11": "inquiry1"},
        "tue": {"1": "math", "2": "english", "3": "korean", "4": "math",
                "5": "math", "6": "english", "7": "korean",
                "8": "english", "9": "math", "10": "korean", "11": "inquiry1"},
        "wed": {"1": "korean", "2": "english", "3": "math", "4": "english",
                "5": "korean", "6": "math", "7": "english",
                "8": "inquiry1", "9": "inquiry2", "10": "inquiry1", "11": "inquiry2"},
        "thu": {"1": "math", "2": "korean", "3": "english", "4": "math",
                "5": "korean", "6": "english", "7": "math",
                "8": "korean", "9": "english", "10": "math", "11": "history"},
        "fri": {"1": "english", "2": "math", "3": "korean", "4": "english",
                "5": "math", "6": "korean", "7": "english",
                "8": "inquiry2", "9": "inquiry1", "10": "inquiry2", "11": "inquiry1"},
        "sat": {"1": "math", "2": "english", "3": "korean"},
    }
    for day_key, rows in weeks.items():
        for period_id, subject in rows.items():
            plan = tt.set_hours(plan, week + timedelta(days=ps.DAY_KEYS.index(day_key)),
                                period_id, subject, books.get(subject, ""), target="week")
    if pin:
        plan = tt.pin(plan, week)
    return plan


def demo_slots(week: date) -> dict:
    slots: dict[str, list[dict]] = {}
    for i in range(5):
        day = (week + timedelta(days=i)).isoformat()
        slots[day] = [
            {"start": "09:00", "end": "10:30", "subject": "math",
             "textbook": "마플 수1", "goal": "1회 30문항"},
            {"start": "10:30", "end": "12:00", "subject": "english",
             "textbook": "워드마스터", "goal": "Day 12"},
            {"start": "13:00", "end": "14:00", "subject": "korean",
             "textbook": "매3비", "goal": "3지문"},
        ]
        if i in (2, 4):  # 수·금 오후 자율
            slots[day].append({"start": "14:00", "end": "15:30", "subject": "inquiry1",
                               "textbook": "완자 통합사회", "goal": "2단원 정리"})
    return slots


def seed(data_dir: str) -> Store:
    if os.path.isdir(data_dir):
        for name in ("injae_study.db",):
            path = os.path.join(data_dir, name)
            if os.path.exists(path):
                os.remove(path)
    store = Store(data_dir=data_dir)
    store.upsert_students([
        {"name": "홍길동", "school": "횡성고등학교", "grade": "고1", "class_no": "1-3", "phone4": "1234"},
        {"name": "김인재", "school": "횡성여자고등학교", "grade": "고2", "class_no": "2-1", "phone4": "5678"},
        {"name": "이하늘", "school": "횡성고등학교", "grade": "고3", "class_no": "3-2", "phone4": "4321"},
    ])
    students = {s["name"]: s for s in store.list_students(active_only=False)}
    week = ps.week_start(TODAY)

    # ── 홍길동: 교재 4개, 수학 미실행 주의, 영어 보류, 오늘 지각 시작 ──
    hong = students["홍길동"]
    plan = demo_plan(week)
    plan["slots"] = {**demo_slots(week), **demo_slots(week + timedelta(days=7))}
    store.save_plan(hong["id"], week, plan)
    store.save_plan(hong["id"], week + timedelta(days=7), plan)

    math = store.add_bottle(hong["id"], "math", "마플 수1", "문항", 600)
    english = store.add_bottle(hong["id"], "english", "워드마스터", "단어", 400)
    korean = store.add_bottle(hong["id"], "korean", "매3비", "지문", 120)
    inquiry = store.add_bottle(hong["id"], "inquiry1", "완자 통합사회", "페이지", 320)
    history = store.add_bottle(hong["id"], "history", "큰별 한국사", "페이지", 90)
    store.add_bottle_log(hong["id"], math["id"], week, 40, "마감 정산")
    store.add_bottle_log(hong["id"], math["id"], week + timedelta(days=1), 35, "마감 정산")
    store.add_bottle_log(hong["id"], english["id"], week + timedelta(days=2), 30, "마감 정산")
    store.add_bottle_log(hong["id"], korean["id"], TODAY, 6, "중간 차감")
    store.add_bottle_log(hong["id"], inquiry["id"], week + timedelta(days=3), 18, "마감 정산")
    # 🏆 완독 트로피: 큰별 한국사 90페이지를 12/8에 다 비움
    store.add_bottle_log(hong["id"], history["id"], week + timedelta(days=1), 90, "마감 정산")
    store.pause_bottle(english["id"], bt.pause_until(TODAY, 3))

    store.save_session(hong["id"], TODAY, started_at="09:12", start_deadline="09:00",
                       start_late=True, start_late_min=12)
    store.save_session(hong["id"], TODAY - timedelta(days=1), started_at="08:55",
                       start_deadline="09:00", start_late=False, start_late_min=0,
                       closed_at="22:40", close_deadline="22:50", close_late=False,
                       close_late_min=0, close_pct=88,
                       close_memo="수1 지수법칙 계산 실수 — 오늘 예제 3번부터 다시")
    store.save_session(hong["id"], TODAY - timedelta(days=2), started_at="09:20",
                       start_deadline="09:00", start_late=True, start_late_min=20,
                       closed_at="23:05", close_deadline="22:50", close_late=True,
                       close_late_min=15, close_pct=75)
    # 자기주도 학습 플랜(엑셀형) — 이번 주 확정 · 다음 주(2주차)는 비워 지난주 복사 화면을 보여 준다
    demo_weekly(store, hong, week, {"math": "마플 수1", "english": "워드마스터",
                                   "korean": "매3비", "inquiry1": "완자 통합사회",
                                   "inquiry2": "완자 통합과학"}, confirm=True)
    store.save_plan(hong["id"], week + timedelta(days=7), ps.default_plan())

    # ── 김인재: 교재 4개(1권 완독), 월~금 정시 5일 연속 ──
    kim = students["김인재"]
    kim_plan = demo_plan(week)
    kim_plan["slots"] = {**demo_slots(week), **demo_slots(week + timedelta(days=7))}
    store.save_plan(kim["id"], week, kim_plan)
    kim_math = store.add_bottle(kim["id"], "math", "수학의 정석", "문항", 500)
    kim_korean = store.add_bottle(kim["id"], "korean", "매3문", "지문", 80)
    kim_english = store.add_bottle(kim["id"], "english", "EBS 리딩", "지문", 60)
    store.add_bottle_log(kim["id"], kim_math["id"], TODAY, 32, "마감 정산")
    store.add_bottle_log(kim["id"], kim_korean["id"], week + timedelta(days=2), 80, "마감 정산")
    store.add_bottle_log(kim["id"], kim_english["id"], TODAY - timedelta(days=1), 12, "마감 정산")
    for offset in range(5):        # 12/7(월)~12/11(금) 모두 정시 시작·정시 마감
        day = week + timedelta(days=offset)
        memo = ""
        if day == TODAY - timedelta(days=1):
            memo = "영어 빈칸 추론에서 시간 부족 — 내일 5문항 시간 재기"
        elif day == TODAY:
            memo = "미적분 접선 조건 놓침 — 주말에 3문항 다시 풀기"
        store.save_session(kim["id"], day, started_at="08:48", start_deadline="09:00",
                           start_late=False, start_late_min=0,
                           closed_at="22:35" if day == TODAY else "22:40",
                           close_deadline="22:50", close_late=False, close_late_min=0,
                           close_pct=95 if day == TODAY else 88, close_memo=memo)
    demo_weekly(store, kim, week, {"math": "수학의 정석", "english": "EBS 리딩",
                                   "korean": "매3문",
                                   "inquiry1": "EBS 수능기출 코어 통합사회",
                                   "inquiry2": "자이스토리 통합과학"}, confirm=True)

    # ── 이하늘: 교재 2개, 수·목 정시 2일 연속(오늘은 아직 시작 전) ──
    haneul = students["이하늘"]
    haneul_plan = demo_plan(week)
    haneul_plan["slots"] = demo_slots(week)
    store.save_plan(haneul["id"], week, haneul_plan)
    haneul_math = store.add_bottle(haneul["id"], "math", "기출의 미래", "문항", 400)
    store.add_bottle(haneul["id"], "history", "큰별 한국사", "페이지", 200)
    store.add_bottle_log(haneul["id"], haneul_math["id"], TODAY, 20, "중간 차감")
    for offset in (2, 3):          # 12/9(수)·12/10(목)
        day = week + timedelta(days=offset)
        store.save_session(haneul["id"], day, started_at="08:55", start_deadline="09:00",
                           start_late=False, start_late_min=0, closed_at="22:40",
                           close_deadline="22:50", close_late=False, close_late_min=0,
                           close_pct=82,
                           close_memo=("통합사회 2단원 개념 정리 못함 — 오늘 아침 20분"
                                       if day == TODAY - timedelta(days=1) else ""))
    demo_weekly(store, haneul, week, {"math": "기출의 미래", "english": "워드마스터 수능2000",
                                     "korean": "마더텅 수능기출",
                                     "inquiry1": "EBS 수능기출 코어 통합사회",
                                     "inquiry2": "자이스토리 통합과학"}, confirm=True)

    # 기본 시간표 저장(예전 화면 호환)
    for student in students.values():
        store.save_default_schedule(student["id"], {"class_no": student["class_no"]})
    return store


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else str(DEFAULT_DIR)
    seed(target)
    print(f"데모 데이터: {target}")
