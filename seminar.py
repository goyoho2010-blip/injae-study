"""설명회 참석 신청 — 1회용 행사 신청·명단(기존 study_students 표를 그대로 빌린다).

SQL을 새로 만들지 않는다. study_students 한 줄을 이렇게 쓴다:
  id          seminar_<uuid>
  class_no    __seminar_202612__
  grade       회차 라벨 — '고1 목 6시' 또는 '고2 목 7시30분'
  name        신청자 이름
  note        메모(선택 — 학부모 동반·연락처 등)
  active      False            (9 to 10 명부에는 늘 빠진다)
  created_at  신청 시각(ISO 8601, +09:00)

`storage.py`의 list_students 등 일반 학생 조회는 id가 seminar_로 시작하거나
class_no가 CLASS_NO인 행을 늘 빼고 돌려준다. 그래서 9 to 10 화면·통계에는 섞이지 않는다.
"""

from __future__ import annotations

import csv
import io
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Mapping

TITLE = "겨울방학 자기주도 학습플랜 설명회"
ORGANIZER = "횡성인재육성관 고등부"
APPLY_URL = "https://injae-study.streamlit.app/?mode=seminar"
ID_PREFIX = "seminar_"
CLASS_NO = "__seminar_202612__"
KST = timezone(timedelta(hours=9))

NAME_MAX = 40
NOTE_MAX = 100

SESSIONS = (
    {"key": "g1", "grade": "고1 목 6시", "label": "고1 · 목요일 6시", "heading": "고1 목요일 6시"},
    {"key": "g2", "grade": "고2 목 7시30분", "label": "고2 · 목요일 7시 30분", "heading": "고2 목요일 7시 30분"},
)
GRADES = tuple(s["grade"] for s in SESSIONS)

CSV_COLUMNS = ("회차", "이름", "메모", "신청시각")
CSV_FILE_NAME = "겨울방학_설명회_신청명단.csv"


# ── 회차 ────────────────────────────────────────────────────────────
def session_for(value: Any) -> dict | None:
    """회차 — grade 라벨('고1 목 6시') 또는 key('g1')·표시 라벨로 찾는다."""
    text = str(value or "").strip()
    if not text:
        return None
    for session in SESSIONS:
        if text in (session["grade"], session["key"], session["label"], session["heading"]):
            return session
    return None


def grade_label(grade: Any) -> str:
    """저장된 grade 값을 화면 표시용('고1 · 목요일 6시')으로."""
    session = session_for(grade)
    return session["label"] if session else str(grade or "").strip()


def is_seminar_id(value: Any) -> bool:
    return str(value or "").strip().startswith(ID_PREFIX)


def is_seminar_row(row: Mapping) -> bool:
    """study_students 한 줄이 설명회 신청인지 — seminar_ 접두사 또는 전용 class_no."""
    if not isinstance(row, Mapping):
        return False
    return is_seminar_id(row.get("id")) or str(row.get("class_no") or "").strip() == CLASS_NO


def clean_application(grade: Any, name: Any, note: Any = "") -> dict:
    """신청 한 건 정리·검증. 문제가 있으면 ValueError(그대로 보여 줄 안내문)."""
    session = session_for(grade)
    if not session:
        raise ValueError("참석 회차를 골라 주세요.")
    clean_name = " ".join(str(name or "").split())
    if not clean_name:
        raise ValueError("참석자 이름을 적어 주세요.")
    if len(clean_name) > NAME_MAX:
        raise ValueError(f"이름은 {NAME_MAX}자까지 적을 수 있습니다.")
    clean_note = " ".join(str(note or "").split())
    if len(clean_note) > NOTE_MAX:
        raise ValueError(f"메모는 {NOTE_MAX}자까지 적을 수 있습니다.")
    return {"grade": session["grade"], "name": clean_name, "note": clean_note}


# ── 신청 시각(한국 시각) ─────────────────────────────────────────────
def now_kst() -> datetime:
    """지금 한국 시각(aware). 시험(INJAE_FAKE_NOW)에서는 그 값을 한국 시각으로 쓴다.

    Streamlit Cloud 서버는 UTC일 수 있어, 저장하는 신청시각은 늘 한국 시각(+09:00)으로 남긴다.
    """
    fake = os.environ.get("INJAE_FAKE_NOW", "").strip()
    if fake:
        try:
            value = datetime.fromisoformat(fake.replace("/", "-"))
            return value if value.tzinfo else value.replace(tzinfo=KST)
        except ValueError:
            pass
    return datetime.now(timezone.utc).astimezone(KST)


def now_stamp() -> str:
    """저장용 신청시각 — ISO 8601(예: 2026-12-16T20:30:00+09:00)."""
    return now_kst().isoformat(timespec="seconds")


def parse_created(value: Any) -> datetime | None:
    """저장된 신청시각(문자열 또는 불러온 값) → 한국 시각 aware datetime."""
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value).strip()
        if not text:
            return None
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt.astimezone(KST)


def format_created(value: Any) -> str:
    dt = parse_created(value)
    return dt.strftime("%Y-%m-%d %H:%M") if dt else ""


def created_sort_key(value: Any) -> float:
    dt = parse_created(value)
    return dt.timestamp() if dt else 0.0


# ── 인원·복사용 텍스트·CSV ───────────────────────────────────────────
def count_by_session(apps: Iterable[Mapping]) -> list[dict]:
    """회차별 신청 인원 — SESSIONS 순서대로 [{'key','grade','label','heading','count'}]."""
    rows = list(apps or [])
    out = []
    for session in SESSIONS:
        count = sum(1 for app in rows
                    if str(app.get("grade") or "").strip() == session["grade"]
                    or session_for(app.get("grade")) is session)
        out.append(dict(session, count=count))
    return out


def export_text(apps: Iterable[Mapping]) -> str:
    """복사용 신청 명단 텍스트 — 카톡·문자에 그대로 붙여 넣는 형식."""
    rows = list(apps or [])
    lines = [f"[{TITLE} 신청 명단] (총 {len(rows)}명)"]
    for session in SESSIONS:
        mine = [a for a in rows if str(a.get("grade") or "").strip() == session["grade"]]
        lines.append("")
        lines.append(f"■ {session['heading']} ({len(mine)}명)")
        if not mine:
            lines.append("- 없음")
            continue
        for index, app in enumerate(mine, start=1):
            note = str(app.get("note") or "").strip()
            lines.append(f"{index}. {str(app.get('name') or '').strip()}"
                         + (f" ({note})" if note else ""))
    return "\n".join(lines)


def csv_bytes(apps: Iterable[Mapping]) -> bytes:
    """CSV(엑셀에서 한글 안 깨지게 UTF-8 BOM). 열: 회차·이름·메모·신청시각."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(CSV_COLUMNS)
    for app in apps or []:
        writer.writerow([grade_label(app.get("grade")), app.get("name", ""),
                         app.get("note", ""), format_created(app.get("created_at"))])
    return buf.getvalue().encode("utf-8-sig")
