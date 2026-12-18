"""교과목·교재별 병(차감 정산) + 하루 시작/마감 루틴 + 미실행·보류 판정.

병의 뜻
- 교재를 등록할 때 **총 목표 분량 = 100%(가득 찬 병)** 을 정한다.
- 공부한 만큼 마감에서 차감 정산하면 **남은 분량만큼 병이 줄어든다**(가득 → 빔).
  `level = 남은 분량 / 총 분량` 이므로 물 높이가 곧 '남은 일'이다.
- 다 비우면(남은 0) 그 교재는 완료다.

하루 시작/마감
- 기준 시작 시각(기본 09:00)보다 늦게 시작을 누르면 **"늦었습니다 (지각)"**.
- 기준 마감 시각(기본 22:50)보다 늦게 마감을 누르면 **"늦었습니다 (마감 지각)"**.
- 판정은 `now`를 인자로 받는 순수 함수라 테스트에서 시각을 그대로 넣을 수 있다.

미실행·보류
- 마지막 차감 뒤 휴관일을 뺀 2일이 지나도록 차감이 없으면 '주의', 3일이면 '경고'와 제안.
- 학생이 ⏸️ 보류를 2~5일 골라 두면 그동안은 미실행 경고에서 빠지고 '보류 중 (D-N)'.

🏆 완독 트로피 · 🔥 연속 정시 · 📝 1줄 메모
- 잔량이 0이 된 병은 진행 중 목록에서 빠지고 `trophies()`로 트로피 선반에 영구 보관된다.
- `streak()` = 휴관일·일요일을 뺀 학습일에 '정시 시작 + 정시 마감'을 이어간 연속 일수.
- `review_memo()` = 가장 최근 학습일에 남긴 마감 1줄 메모(다음 학습일 복습 카드).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Iterable, Mapping

import clock
import plan_service as ps

PAUSE_MIN = 2
PAUSE_MAX = 5
DEFAULT_START = "09:00"
DEFAULT_CLOSE = "22:50"
DEFAULT_INACTIVE_DAYS = 2
DEFAULT_INACTIVE_WARN_DAYS = 3

DEFAULT_SETTINGS = {
    "start_time": DEFAULT_START,
    "close_time": DEFAULT_CLOSE,
    "inactive_days": DEFAULT_INACTIVE_DAYS,
    "inactive_warn_days": DEFAULT_INACTIVE_WARN_DAYS,
}


# ── 설정 ─────────────────────────────────────────────────────────────
def normalize_settings(raw: Any) -> dict:
    base = dict(DEFAULT_SETTINGS)
    if not isinstance(raw, Mapping):
        return base
    start = ps.parse_time(raw.get("start_time"), -1)
    close = ps.parse_time(raw.get("close_time"), -1)
    if start >= 0:
        base["start_time"] = ps.format_time(start)
    if close >= 0:
        base["close_time"] = ps.format_time(close)
    for key in ("inactive_days", "inactive_warn_days"):
        try:
            value = int(raw.get(key))
        except (TypeError, ValueError):
            continue
        base[key] = max(1, min(14, value))
    if base["inactive_warn_days"] < base["inactive_days"]:
        base["inactive_warn_days"] = base["inactive_days"] + 1
    return base


# ── 병 계산 ──────────────────────────────────────────────────────────
def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def stats(bottle: Mapping) -> dict:
    """병 하나의 수치 — 총량·차감·남은 양·비율·물 높이."""
    total = max(0, _int(bottle.get("total")))
    deducted = max(0, _int(bottle.get("deducted")))
    remaining = max(0, total - deducted)
    return {
        "total": total, "deducted": deducted, "remaining": remaining,
        "over": max(0, deducted - total),
        "pct": ps.pct(deducted, total) or 0.0,
        "level": (remaining / total) if total > 0 else 0.0,
        "complete": total > 0 and remaining == 0,
    }


def is_paused(bottle: Mapping, today: Any) -> bool:
    until = ps.parse_date(bottle.get("paused_until"))
    day = ps.parse_date(today)
    return bool(until and day and until >= day)


def pause_left(bottle: Mapping, today: Any) -> int:
    """보류 남은 날(D-N). 보류가 아니면 0."""
    until = ps.parse_date(bottle.get("paused_until"))
    day = ps.parse_date(today)
    if not until or not day or until < day:
        return 0
    return (until - day).days + 1


def validate_pause_days(days: Any) -> int:
    try:
        value = int(days)
    except (TypeError, ValueError):
        raise ValueError("보류 기간은 2일~5일 사이에서 골라 주세요.")
    if not (PAUSE_MIN <= value <= PAUSE_MAX):
        raise ValueError(f"보류는 {PAUSE_MIN}일~{PAUSE_MAX}일 사이에서만 고를 수 있습니다.")
    return value


def pause_until(today: Any, days: Any) -> date:
    """오늘부터 N일 보류 → 마지막 보류일. (3일 → 오늘+2일)"""
    value = validate_pause_days(days)
    day = ps.parse_date(today)
    if day is None:
        raise ValueError("날짜가 필요합니다.")
    return day + timedelta(days=value - 1)


def missed_days(start: Any, today: Any, closed=None) -> int:
    """마지막 차감일(또는 등록일) 다음부터 오늘까지, 휴관일을 뺀 날 수."""
    first = ps.parse_date(start)
    day = ps.parse_date(today)
    if first is None or day is None or day <= first:
        return 0
    total = 0
    cursor = first + timedelta(days=1)
    while cursor <= day:
        if not (closed and closed(cursor)):
            total += 1
        cursor += timedelta(days=1)
    return total


def status(bottle: Mapping, today: Any, settings: Mapping | None = None, closed=None) -> dict:
    """병 하나의 상태 — 완료 / 보류 중(D-N) / 미실행 주의·경고 / 정상."""
    conf = normalize_settings(settings)
    info = stats(bottle)
    if info["complete"]:
        return {"kind": "done", "label": "완료", "missed": 0, "pause_left": 0,
                "message": "병을 다 비웠습니다. 새 교재를 등록해 보세요."}
    if is_paused(bottle, today):
        left = pause_left(bottle, today)
        return {"kind": "paused", "label": f"보류 중 (D-{left})", "missed": 0, "pause_left": left,
                "message": f"보류 중입니다. {left}일 뒤에 다시 알려 드릴게요."}
    start = bottle.get("last_deduct") or bottle.get("created_at")
    missed = missed_days(start, today, closed)
    if missed >= conf["inactive_warn_days"]:
        return {"kind": "warn", "label": f"미실행 {missed}일", "missed": missed, "pause_left": 0,
                "message": (f"'{bottle.get('textbook') or '교재'}' {missed}일째 차감이 없어요. "
                            "분량을 줄이거나 ⏸️ 보류(2~5일)로 잠시 내려놓아도 됩니다.")}
    if missed >= conf["inactive_days"]:
        return {"kind": "watch", "label": f"미실행 {missed}일", "missed": missed, "pause_left": 0,
                "message": (f"'{bottle.get('textbook') or '교재'}' {missed}일째 차감이 없어요. "
                            "오늘 30분만 해도 병이 줄어듭니다.")}
    return {"kind": "ok", "label": "진행 중", "missed": missed, "pause_left": 0, "message": ""}


def decorate(bottles: Iterable[Mapping], today: Any, settings: Mapping | None = None,
             closed=None) -> list[dict]:
    """병 목록에 수치·상태를 붙여 화면이 바로 쓰게 한다."""
    out = []
    for bottle in bottles or []:
        item = dict(bottle)
        item.update(stats(bottle))
        item["status"] = status(bottle, today, settings, closed)
        out.append(item)
    return out


def warnings(bottles: Iterable[Mapping]) -> list[dict]:
    """미실행 경고·주의 병만."""
    return [b for b in bottles or [] if (b.get("status") or {}).get("kind") in ("watch", "warn")]


def paused(bottles: Iterable[Mapping]) -> list[dict]:
    return [b for b in bottles or [] if (b.get("status") or {}).get("kind") == "paused"]


def total_remaining(bottles: Iterable[Mapping]) -> int:
    return sum(max(0, _int(b.get("remaining"))) for b in bottles or [])


# ── 완독 트로피 · 진행 중 병 ─────────────────────────────────────────
def remaining_of(bottle: Mapping) -> int:
    """병의 남은 양 — 저장소가 계산한 remaining이 있으면 그것, 없으면 총량−차감."""
    if bottle.get("remaining") is not None:
        return max(0, _int(bottle.get("remaining")))
    return max(0, _int(bottle.get("total")) - _int(bottle.get("deducted")))


def in_progress(bottles: Iterable[Mapping]) -> list[dict]:
    """아직 채워야 할 병(잔량 > 0)만 — 화면의 '진행 중 교재 병'."""
    return [dict(b) for b in bottles or []
            if _int(b.get("total")) > 0 and remaining_of(b) > 0]


def trophies(bottles: Iterable[Mapping]) -> list[dict]:
    """잔량이 0이 된 병 = 완독 트로피. 완독일(최근)순으로 돌려준다.

    진행 중 목록에서 빠지는 대신 '🏆 완독 트로피 선반'에 남는다.
    """
    done = [dict(b) for b in bottles or []
            if _int(b.get("total")) > 0 and remaining_of(b) <= 0]
    done.sort(key=lambda b: (str(b.get("completed_at") or ""),
                             str(b.get("last_deduct") or ""),
                             str(b.get("created_at") or "")), reverse=True)
    return done


# ── 🔥 연속 정시 스트릭 · 📝 마감 1줄 메모 ───────────────────────
def is_study_day(day: Any, closed=None) -> bool:
    """학습일인가 — 일요일과 휴관일(공휴일·명절·국경일)은 아니다."""
    d = ps.parse_date(day)
    if d is None or d.weekday() == 6:
        return False
    return not (closed and closed(d))


def is_required_day(day: Any, closed=None) -> bool:
    """반드시 기록이 있어야 하는 날(월~금) — 토요일 자습·모의는 선택이라 빠져도 끊지 않는다."""
    d = ps.parse_date(day)
    return bool(d) and d.weekday() < 5 and not (closed and closed(d))


def on_time(session: Mapping | None) -> bool:
    """그날을 '정시 시작 + 정시 마감'으로 마쳤는가(지각 0분)."""
    if not session:
        return False
    if not session.get("started_at") or not session.get("closed_at"):
        return False
    return not bool(session.get("start_late")) and not bool(session.get("close_late"))


def _sessions_by_date(sessions: Iterable[Mapping] | None) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for row in sessions or []:
        iso = ps.date_key(row.get("date"))
        if iso:
            out[iso] = dict(row)
    return out


def streak_label(info: Mapping | None) -> str:
    days = _int((info or {}).get("days"))
    return f"🔥 {days}일 연속 정시" if days > 0 else "🔥 연속 정시 0일"


def streak(sessions: Iterable[Mapping] | None, today: Any, closed=None,
           lookback: int = 400) -> dict:
    """휴관일·일요일을 뺀 학습일에 '정시 시작 + 정시 마감'을 이어간 연속 일수(🔥).

    - 오늘이 학습일이고 아직 마감 전이면 **직전 학습일까지의 기록을 유지**한다.
    - 오늘 마감을 정시에 마치면 +1, 오늘 시작·마감이 지각이면 그날에 끊긴다(0부터).
    - 세션이 있는 학습일이 지각·미마감이면 끊긴다.
    - 기록이 아예 없는 날: 월~금은 끊고, 토요일(선택 자습·모의)은 건너뛴다.
    """
    day = ps.parse_date(today)
    if day is None:
        return {"days": 0, "today_counted": False, "today_state": "unknown",
                "last_date": "", "label": streak_label({"days": 0}),
                "detail": ""}
    by_date = _sessions_by_date(sessions)
    today_session = by_date.get(day.isoformat())
    days = 0
    today_counted = False
    cursor = day - timedelta(days=1)
    if not is_study_day(day, closed):
        state = "closed_day"
    elif today_session and (today_session.get("start_late") or today_session.get("close_late")):
        state = "late"
    elif on_time(today_session):
        days += 1
        today_counted = True
        state = "counted"
    elif today_session and today_session.get("closed_at"):
        state = "closed"
    elif today_session and today_session.get("started_at"):
        state = "running"
    else:
        state = "before_start"
    if state == "late":
        # 오늘 지각 = 연속 기록 초기화
        return {"days": 0, "today_counted": False, "today_state": state,
                "last_date": day.isoformat(), "label": streak_label({"days": 0}),
                "detail": "오늘 지각(시작 또는 마감)으로 연속 기록이 끊겼습니다 — 내일부터 다시 이어가세요."}

    last_date = day.isoformat() if today_counted else ""
    limit = day - timedelta(days=max(1, lookback))
    while cursor >= limit:
        if not is_study_day(cursor, closed):
            cursor -= timedelta(days=1)
            continue
        row = by_date.get(cursor.isoformat())
        if row and on_time(row):
            days += 1
            if not last_date:
                last_date = cursor.isoformat()
            cursor -= timedelta(days=1)
            continue
        if row or is_required_day(cursor, closed):
            # 그날 기록이 지각·미마감이거나, 월~금인데 기록이 없다
            break
        cursor -= timedelta(days=1)   # 토요일은 기록이 없어도 건너뛴다

    details = {
        "counted": "오늘 시작·마감 모두 정시 — 내일도 이어가세요.",
        "running": "오늘 시작은 정시 — 마감까지 정시면 +1 됩니다.",
        "before_start": "▶ 오늘 시작을 정시에 누르면 이어집니다.",
        "closed": "오늘 마감 기록이 정시가 아닙니다 — 내일부터 다시.",
        "closed_day": "휴관일·일요일은 연속 일수에 넣지 않습니다.",
        "unknown": "",
    }
    if days <= 0:
        detail = "오늘부터 '정시 시작 + 정시 마감'으로 연속 기록을 시작해 보세요."
    else:
        detail = details.get(state, "")
    return {"days": days, "today_counted": today_counted, "today_state": state,
            "last_date": last_date, "label": streak_label({"days": days}),
            "detail": detail}


def prior_study_day(day: Any, closed=None, lookback: int = 30) -> date | None:
    """그날 바로 앞의 학습일(휴관일·일요일은 건너뛴다)."""
    d = ps.parse_date(day)
    if d is None:
        return None
    cursor = d - timedelta(days=1)
    for _ in range(max(1, lookback)):
        if is_study_day(cursor, closed):
            return cursor
        cursor -= timedelta(days=1)
    return None


def review_memo(sessions: Iterable[Mapping] | None, today: Any, closed=None) -> dict | None:
    """가장 최근 학습일에 남긴 '마감 1줄 메모' — 다음 학습일 아침 복습 카드.

    문구는 실제 마지막 출석(세션이 있는 날)을 기준으로 정한다. 금요일에 남긴 메모를
    토요일 자습 없이 월요일에 보면 '어제 남긴 복습 메모'로 보인다.
    """
    day = ps.parse_date(today)
    if day is None:
        return None
    best: tuple[date, str] | None = None
    last_seen: date | None = None
    for row in sessions or []:
        written = ps.parse_date(row.get("date"))
        if written is None or written > day:
            continue
        if written < day and (last_seen is None or written > last_seen):
            last_seen = written
        text = str(row.get("close_memo") or "").strip()
        if not text:
            continue
        if best is None or written > best[0]:
            best = (written, text)
    if best is None:
        return None
    written, text = best
    if written == day:
        kicker = "오늘 남긴 복습 메모"
    elif last_seen == written:
        kicker = "어제 남긴 복습 메모"
    else:
        kicker = f"지난 {written.month}월 {written.day}일 남긴 복습 메모"
    return {"date": written.isoformat(), "memo": text, "kicker": kicker,
            "is_today": written == day, "from_previous_day": written < day}


# ── 하루 시작/마감과 지각 ────────────────────────────────────────────
def late_check(now: Any, deadline: Any) -> dict:
    """기준 시각보다 늦었는가. 같으면 제시간(늦지 않음)."""
    moment = now if isinstance(now, datetime) else ps.parse_date(now)
    if not isinstance(moment, datetime):
        moment = clock.now()
    limit = ps.parse_time(deadline, -1)
    if limit < 0:
        limit = ps.parse_time(DEFAULT_START)
    now_min = moment.hour * 60 + moment.minute
    diff = now_min - limit
    return {
        "late": diff > 0,
        "minutes": max(0, diff),
        "early_minutes": max(0, -diff),
        "deadline": ps.format_time(limit),
        "at": ps.format_time(now_min),
    }


def start_notice(now: Any, settings: Mapping | None = None) -> dict:
    """하루 시작 버튼을 눌렀을 때의 안내."""
    conf = normalize_settings(settings)
    check = late_check(now, conf["start_time"])
    if check["late"]:
        return {**check, "kind": "late", "title": "늦었습니다 (지각)",
                "detail": f"기준 {check['deadline']} · 지금 {check['at']} · {check['minutes']}분 늦음"}
    tail = f"{check['early_minutes']}분 일찍" if check["early_minutes"] else "정시"
    return {**check, "kind": "ok", "title": "제시간에 시작했습니다",
            "detail": f"기준 {check['deadline']} · 지금 {check['at']} · {tail}"}


def close_notice(now: Any, settings: Mapping | None = None) -> dict:
    """하루 마감 버튼을 눌렀을 때의 안내."""
    conf = normalize_settings(settings)
    check = late_check(now, conf["close_time"])
    if check["late"]:
        return {**check, "kind": "late", "title": "늦었습니다 (마감 지각)",
                "detail": f"마감 기준 {check['deadline']} · 지금 {check['at']} · {check['minutes']}분 늦음"}
    tail = f"{check['early_minutes']}분 일찍" if check["early_minutes"] else "정시"
    return {**check, "kind": "ok", "title": "제시간에 마감했습니다",
            "detail": f"마감 기준 {check['deadline']} · 지금 {check['at']} · {tail}"}


def session_notices(session: Mapping | None) -> list[dict]:
    """저장된 하루 세션에서 보여 줄 안내(시작·마감)."""
    if not session:
        return []
    out = []
    if session.get("started_at"):
        late = bool(session.get("start_late"))
        out.append({"kind": "late" if late else "ok",
                    "title": "늦었습니다 (지각)" if late else "제시간에 시작했습니다",
                    "detail": (f"기준 {session.get('start_deadline') or DEFAULT_START} · "
                               f"시작 {session.get('started_at')}"
                               + (f" · {int(session.get('start_late_min') or 0)}분 늦음" if late else ""))})
    if session.get("closed_at"):
        late = bool(session.get("close_late"))
        out.append({"kind": "late" if late else "ok",
                    "title": "늦었습니다 (마감 지각)" if late else "제시간에 마감했습니다",
                    "detail": (f"마감 기준 {session.get('close_deadline') or DEFAULT_CLOSE} · "
                               f"마감 {session.get('closed_at')}"
                               + (f" · {int(session.get('close_late_min') or 0)}분 늦음" if late else ""))})
    return out


def week_deductions(logs: Iterable[Mapping], start: Any, end: Any) -> dict[str, int]:
    """기간(양끝 포함) 교재별 차감 합계 — {bottle_id: 양}."""
    first, last = ps.date_key(start), ps.date_key(end)
    out: dict[str, int] = {}
    for row in logs or []:
        iso = ps.date_key(row.get("date"))
        if not iso or (first and iso < first) or (last and iso > last):
            continue
        key = str(row.get("bottle_id") or "")
        out[key] = out.get(key, 0) + max(0, _int(row.get("amount")))
    return out
