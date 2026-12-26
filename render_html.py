"""화면 조각(HTML) — 정규 시간표·주간 30분 플랜·월간 플래너·하루 상세·상태 안내.

계산은 plan_service / timetable / planner / bottles가 하고, 여기서는 마크업만 만든다.
"""

from __future__ import annotations

import json
from typing import Any, Iterable, Mapping

import brand
import plan_bottles as pb
import planner
import plan_service as ps
import timetable as tt
import weekly as wk
from bottle import esc

ROW_SPECS = (
    ("1~3교시", "09:00~12:00", "09:00", "12:00"),
    ("점심", "12:00~12:50", "12:00", "12:50"),
    ("4교시", "13:00~14:00", "13:00", "14:00"),
    ("5~7교시", "14:00~17:00", "14:00", "17:00"),
    ("저녁", "17:00~17:50", "17:00", "17:50"),
    ("8~11교시", "18:00~22:50", "18:00", "22:50"),
)



def hero(title: str, subtitle: str = "", right: str = "") -> str:
    return (
        f"<div class='hero'><div class='hero-logo'>{brand.hwangseong()}</div>"
        f"<div class='hero-main'><div class='hero-kicker'>고등부 자기주도 학습 · 9 TO 10</div>"
        f"<h2>{esc(title)}</h2><div class='hero-sub'>{esc(subtitle)}</div></div>"
        f"<div class='hero-right'>{right}<div class='hero-logo2'>{brand.daesung()}</div></div></div>")


def _pct_text(value: Any, dash: str = "—") -> str:
    return dash if value is None else f"{float(value):.0f}%"


def badge(text: str, kind: str = "") -> str:
    cls = f"badge {kind}".strip()
    return f"<span class='{cls}'>{esc(text)}</span>"


# ── 정규 시간표 ──────────────────────────────────────────────────────
def _hours_text(info: Mapping, block: Mapping) -> str:
    parts = []
    for pid in tt.periods_in(block):
        row = (info.get("hours") or {}).get(pid) or {}
        subject = row.get("subject") or ""
        if not subject:
            continue
        label = ps.SUBJECT_LABELS.get(subject, subject)
        book = row.get("textbook") or ""
        parts.append(f"{label}<small>{(' · ' + esc(book)) if book else ''}</small>")
    return " <span class='tt-sep'>/</span> ".join(parts)


def regular_timetable_html(plan: Any, week: Any, today: Any = None) -> str:
    """정규 시간표(첨부와 같은 표) — 요일 × 교시, 의무/선택·휴관 표시."""
    plan = ps.normalize_plan(plan)
    # 일요일은 늘 휴무라 표에서 빼고 각주로 알린다(표가 읽기 쉽게).
    days = [tt.day_info(plan, d) for d in ps.week_days(week)][:6]
    today_iso = ps.date_key(today)
    head = "".join(
        f"<th class='{'is-today' if d['date'] == today_iso else ''}'>"
        f"{esc(d['weekday'])}<small>{int(d['date'][8:10])}</small></th>" for d in days)
    rows = []
    for label, span, start, end in ROW_SPECS:
        cells = []
        for info in days:
            if info["closed"]:
                cells.append(None)  # 아래에서 rowspan으로 한 번만 그린다
                continue
            if label in ("점심", "저녁"):
                cells.append(f"<td class='tt-meal'>{esc(label)}<small>{span}</small></td>")
                continue
            block = next((b for b in info["blocks"]
                          if ps.parse_time(b["start"]) == ps.parse_time(start)
                          and ps.parse_time(b["end"]) == ps.parse_time(end)), None)
            if not block:
                cells.append("<td class='tt-none'>—</td>")
                continue
            mode = "duty" if block["mode"] == tt.MODE_DUTY else "opt"
            cells.append(
                f"<td class='tt-cell {tt.ACTIVITY_CLASS.get(block['activity'], '')}'>"
                f"<div class='tt-act'>{esc(block['activity'])}"
                f"<span class='mode m-{mode}'>{esc(block['mode'])}</span></div>"
                f"<div class='tt-hours'>{_hours_text(info, block) or '<span class=tt-empty>교과 미입력</span>'}</div>"
                f"</td>")
        # 휴관·휴무 칸은 세로로 합친다
        merged, index = [], 0
        while index < len(cells):
            cell = cells[index]
            if cell is not None:
                merged.append(cell)
                index += 1
                continue
            run = 1
            while index + run < len(cells) and cells[index + run] is None:
                run += 1
            info = days[index]
            merged.append(f"<td class='tt-closed' rowspan='{run}'>"
                          f"<b>{'휴관' if info['holiday'] else '휴무'}</b>"
                          f"<small>{esc(info['reason'])}</small></td>")
            index += run
        rows.append(f"<tr><th class='tt-rowhead'>{esc(label)}<small>{span}</small></th>{''.join(merged)}</tr>")
    return (f"<div class='tt-wrap'><table class='tt-table'><thead><tr><th>교시</th>{head}</tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table>"
            f"<div class='tt-legend2'>"
            f"<span class='lg2'><i class='i-duty'></i>의무</span>"
            f"<span class='lg2'><i class='i-opt'></i>선택(희망)</span>"
            f"<span class='lg2'><i class='i-closed'></i>휴관(공휴일·명절·국경일)</span>"
            f"<span class='tt-note'>{esc(tt.REGULAR_NOTE)} · 일요일은 휴무</span></div></div>")


def hours_grid_html(plan: Any, week: Any) -> str:
    """반별·주간 교과시간 — 교시 × 요일(월~토). 고정 중이면 고정 일정을 보여 준다."""
    plan = ps.normalize_plan(plan)
    days = [tt.day_info(plan, d) for d in ps.week_days(week)][:6]
    head = "".join(f"<th>{esc(d['weekday'])}<small>{int(d['date'][8:10])}</small></th>" for d in days)
    body = []
    for period in tt.PERIODS:
        cells = []
        for info in days:
            if info["closed"]:
                cells.append("<td class='hg-closed'>휴관</td>")
                continue
            row = (info["hours"] or {}).get(period["id"]) or {}
            subject = row.get("subject") or ""
            if not subject:
                cells.append("<td class='hg-empty'>—</td>")
                continue
            color = ps.SUBJECT_COLORS.get(subject, "#334155")
            book = row.get("textbook") or ""
            cells.append(f"<td><span class='hg-sub' style='color:{color}'>"
                         f"{esc(ps.SUBJECT_LABELS.get(subject, subject))}</span>"
                         f"{('<small>' + esc(book) + '</small>') if book else ''}</td>")
        body.append(f"<tr><th class='hg-time'>{esc(period['label'])}<small>{period['start']}~{period['end']}</small></th>"
                    f"{''.join(cells)}</tr>")
    return (f"<div class='hg-wrap'><table class='hg-table'><thead><tr><th>교시</th>{head}</tr></thead>"
            f"<tbody>{''.join(body)}</tbody></table></div>")


# ── 30분 플랜 ────────────────────────────────────────────────────────
def week_slots_html(plan: Any, week: Any, today: Any = None) -> str:
    """주간 플래너 — 요일별 30분 블록 목록과 합계."""
    plan = ps.normalize_plan(plan)
    days = [ps.parse_date(d) for d in ps.week_days(week)]
    today_iso = ps.date_key(today)
    cols = []
    for day in days:
        summary = planner.day_summary(plan, day)
        blocks = summary["blocks"]
        rows = "".join(
            f"<li><b>{esc(b['start'])}~{esc(b['end'])}</b>"
            f"<span class='sl-sub' style='color:{ps.SUBJECT_COLORS.get(b['subject'], '#334155')}'>"
            f"{esc(ps.SUBJECT_LABELS.get(b['subject'], b['subject']))}</span>"
            f"{('<span class=sl-book>' + esc(b['textbook']) + '</span>') if b['textbook'] else ''}"
            f"{('<span class=sl-goal>' + esc(b['goal']) + '</span>') if b['goal'] else ''}</li>"
            for b in blocks)
        if summary["closed"]:
            body = f"<div class='sl-closed'>휴관<small>{esc(summary['reason'])}</small></div>"
        elif not blocks:
            body = "<div class='sl-empty'>계획 없음</div>"
        else:
            body = f"<ul class='sl-list'>{rows}</ul>"
        cols.append(
            f"<div class='sl-col{' is-today' if summary['date'] == today_iso else ''}'>"
            f"<div class='sl-head'>{esc(summary['weekday'])}<small>{day.day}일</small></div>"
            f"<div class='sl-total'>{ps.minutes_label(summary['minutes'])}</div>"
            f"{body}</div>")
    return f"<div class='sl-wrap'>{''.join(cols)}</div>"


def day_slots_html(plan: Any, day: Any) -> str:
    """하루 30분 블록 목록(시간순)."""
    summary = planner.day_summary(plan, day)
    if summary["closed"]:
        return f"<div class='warn'>휴관일입니다 — {esc(summary['reason'])}</div>"
    if not summary["blocks"]:
        return "<div class='empty-note'>이 날 30분 플랜이 없습니다. 아래에서 추가해 보세요.</div>"
    rows = "".join(
        f"<div class='slot-row'><div class='slot-time'>{esc(b['start'])}<br><small>{esc(b['end'])}</small></div>"
        f"<div class='slot-bar' style='border-color:{ps.SUBJECT_COLORS.get(b['subject'], '#334155')}'>"
        f"<b style='color:{ps.SUBJECT_COLORS.get(b['subject'], '#334155')}'>"
        f"{esc(ps.SUBJECT_LABELS.get(b['subject'], b['subject']))}</b>"
        f"{('<span>' + esc(b['textbook']) + '</span>') if b['textbook'] else ''}"
        f"{('<em>' + esc(b['goal']) + '</em>') if b['goal'] else ''}</div>"
        f"<div class='slot-min'>{ps.duration(ps.parse_time(b['start']), ps.parse_time(b['end']))}분</div></div>"
        for b in summary["blocks"])
    return (f"<div class='day-slots'>{rows}</div>"
            f"<div class='slot-sum'>하루 계획 <b>{ps.minutes_label(summary['minutes'])}</b> · "
            f"자습 가능 {ps.minutes_label(summary['self_study_minutes'])}</div>")


def month_grid_html(cells: Iterable[Iterable[Mapping | None]], selected: str = "",
                    today: Any = None) -> str:
    """월간 플래너 달력 — 날짜·휴관·계획 시간. 고른 날짜는 테두리로 표시."""
    today_iso = ps.date_key(today)
    head = "".join(f"<div class='mg-head'>{label}</div>" for label in ps.DAY_LABELS)
    weeks = []
    for row in cells or []:
        cols = []
        for cell in row:
            if not cell:
                cols.append("<div class='mg-cell mg-blank'></div>")
                continue
            cls = "mg-cell"
            if cell["weekend"]:
                cls += " mg-weekend"
            if cell["closed"]:
                cls += " mg-closed"
            if cell["date"] == selected:
                cls += " mg-selected"
            if cell["date"] == today_iso:
                cls += " mg-today"
            marks = ""
            if cell["closed"]:
                marks = f"<div class='mg-holiday'>{esc(cell['reason'].split(' (')[0])}</div>"
            elif cell["count"]:
                marks = (f"<div class='mg-plan'>{ps.minutes_label(cell['minutes'])} · "
                         f"{cell['count']}개</div>")
            cols.append(f"<div class='{cls}'><div class='mg-date'>{cell['day']}"
                        f"<small>{esc(cell['weekday'])}</small></div>{marks}</div>")
        weeks.append(f"<div class='mg-week'>{''.join(cols)}</div>")
    return f"<div class='mg'><div class='mg-heads'>{head}</div>{''.join(weeks)}</div>"


# ── 상태 안내 ────────────────────────────────────────────────────────
def notice_html(notice: Mapping) -> str:
    """시작/마감 안내 — 지각이면 주황 경고, 제시간이면 초록."""
    kind = "late" if notice.get("kind") == "late" else "ok"
    return (f"<div class='notice n-{kind}'><b>{esc(notice.get('title'))}</b>"
            f"<span>{esc(notice.get('detail'))}</span></div>")


def notices_html(notices: Iterable[Mapping]) -> str:
    return "".join(notice_html(n) for n in notices or [])


def status_banner_html(title: str, detail: str = "", kind: str = "info") -> str:
    return (f"<div class='notice n-{esc(kind)}'><b>{esc(title)}</b>"
            f"{('<span>' + esc(detail) + '</span>') if detail else ''}</div>")


def streak_card_html(info: Mapping) -> str:
    """🔥 연속 정시 스트릭 카드 — 학생 오늘 화면 상단."""
    days = int(info.get("days") or 0)
    detail = str(info.get("detail") or "")
    label = str(info.get("label") or f"{days}일 연속 정시")
    sub = f"<div class='streak-sub'>{esc(detail)}</div>" if detail else ""
    return (f"<div class='streak-card {'s-on' if days else 's-off'}'>"
            f"<div class='streak-flame'>🔥</div>"
            f"<div class='streak-body'><div class='streak-days'>{esc(label)}</div>"
            f"{sub}</div></div>")


def memo_card_html(memo: Mapping) -> str:
    """📝 마감 1줄 메모 — 다음 학습일 아침 '어제 남긴 복습 메모' 카드."""
    return (f"<div class='memo-card'><div class='memo-kicker'>📝 {esc(memo.get('kicker'))}</div>"
            f"<div class='memo-text'>{esc(memo.get('memo'))}</div>"
            f"<div class='memo-sub'>{esc(memo.get('date'))} 마감에 남김 · 오늘 바로 복습하세요</div>"
            f"</div>")


def memo_empty_html() -> str:
    return ("<div class='memo-card memo-empty'><div class='memo-kicker'>📝 내일 볼 1줄 메모</div>"
            "<div class='memo-text'>마감할 때 '오늘 막힌 부분 / 내일 볼 1줄 메모'를 적으면 "
            "다음 학습일 아침에 여기에 뜨고, 바로 복습으로 이어집니다.</div></div>")


def habit_row_html(streak_info: Mapping, memo: Mapping | None) -> str:
    """오늘 화면 맨 위 가로줄 — 🔥 연속 정시 카드 + 📝 복습 메모 카드(휴대폰에서는 세로)."""
    memo_html = memo_card_html(memo) if memo else memo_empty_html()
    return (f"<div class='habit-row'>{streak_card_html(streak_info)}"
            f"{memo_html}</div>")


def warning_card_html(text: str) -> str:
    return f"<div class='warn'>{esc(text)}</div>"


def duty_guide_html() -> str:
    rows = [
        ("오전 자율학습 (09:00~12:00, 1~3교시)", "희망자 선택", "월~금"),
        ("4교시 자율학습 (13:00~14:00)", "희망자 선택", "월~금"),
        ("특강 국영수 (14:00~17:00, 5~7교시)", "전원 의무 수강", "월·화·목"),
        ("자율학습 (14:00~17:00)", "희망자 선택", "수·금"),
        ("정규수업 (18:00~22:50, 8~11교시)", "전원 의무 수강", "월·화·목"),
        ("사과탐 특강 (18:00~22:50)", "희망자 선택", "수·금"),
        ("미니모의·더프 모의고사 (09:00~12:00)", "변형시간", "토"),
        ("귀가 / 자율학습 (18:00~22:50)", "선택", "토"),
    ]
    body = "".join(
        f"<tr><td>{esc(a)}</td><td><span class='mode m-{'duty' if b.startswith('전원') else 'opt'}'>"
        f"{esc(b)}</span></td><td>{esc(c)}</td></tr>" for a, b, c in rows)
    return (f"<div class='panel'><table class='guide-table'><thead><tr><th>시간</th>"
            f"<th>구분</th><th>요일</th></tr></thead><tbody>{body}</tbody></table></div>")


def deduction_history_html(logs: Iterable[Mapping], bottles_by_id: Mapping[str, Mapping]) -> str:
    entries = []
    for row in logs or []:
        bottle = bottles_by_id.get(str(row.get("bottle_id"))) or {}
        label = f"{ps.SUBJECT_LABELS.get(bottle.get('subject', ''), '')} {bottle.get('textbook', '')}".strip()
        entries.append(f"<li><b class='minus'>−{int(row.get('amount') or 0)}</b>"
                       f" <span>{esc(label)}</span>"
                       f"{(' · ' + esc(row.get('memo'))) if row.get('memo') else ''}"
                       f"<small>{esc(row.get('date'))} {esc(str(row.get('created_at') or '')[11:16])}</small></li>")
    if not entries:
        return "<div class='empty-note'>아직 차감 기록이 없습니다.</div>"
    return f"<div class='dd-logs'><ul>{''.join(entries)}</ul></div>"


def plan_minutes_bars(plan: Any, week: Any) -> str:
    from bottle import day_bars_html

    days = [{"weekday": ps.day_label(d), "minutes": planner.day_summary(plan, d)["minutes"]}
            for d in ps.week_days(week)]
    return day_bars_html(days)


# ── 자기주도 학습 플랜(엑셀형 주간표) ─────────────────────────────────
def week_tag(week: Any, today: Any = None) -> str:
    """'1주차 (이번 주)' / '2주차 (다음 주)' 처럼 주차를 붙인다."""
    start = ps.week_start(week)
    base = ps.week_start(today) if today else None
    if start is None:
        return ""
    if base is None:
        return ps.week_label(start)
    diff = round((start - base).days / 7)
    if diff == 0:
        return "1주차 (이번 주)"
    if diff == 1:
        return "2주차 (다음 주)"
    if diff > 1:
        return f"{diff + 1}주차"
    return f"{ps.week_label(start)} (지난 주)"


def _wk_cell_html(cell: Mapping | None, subject_colors: Mapping) -> tuple[str, str]:
    """칸 하나 → (클래스, 안쪽 HTML)."""
    if not cell:
        return "wkc", ""
    kind = cell.get("kind")
    if kind == wk.KIND_MEAL:
        return "wkc wkc-meal", esc(cell.get("textbook") or "식사")
    if kind == wk.KIND_VOCA:
        return "wkc wkc-voca", esc(cell.get("textbook") or wk.VOCA_TEXT)
    if kind == wk.KIND_INJAE:
        return "wkc wkc-injae", esc(cell.get("textbook") or wk.INJAE_TEXT)
    subject = str(cell.get("subject") or "")
    color = subject_colors.get(subject, "#475569")
    label = ps.SUBJECT_LABELS.get(subject, "")
    bits = []
    if label:
        bits.append(f"<b style='color:{esc(color)}'>{esc(label)}</b>")
    if cell.get("textbook"):
        bits.append(f"<span>{esc(cell['textbook'])}</span>")
    if cell.get("goal"):
        bits.append(f"<em>{esc(cell['goal'])}</em>")
    return "wkc wkc-study", f"<div class='wkc-in'>{''.join(bits)}</div>"


def weekly_grid_html(cells: Any, week: Any = None, today: Any = None,
                     confirmed: bool = False, show_guide: bool = True) -> str:
    """첨부 엑셀과 같은 모양의 주간 자기주도 학습표.

    좌상단 횡성인재육성관 로고 · 하단 대성학력개발연구소 로고 · 오른쪽 '하루 권장 학습 시간'.
    """
    grid = wk.matrix(cells)
    guide = {row: (title, sub, color) for row, title, sub, color in wk.DAILY_GUIDE_ROWS}
    cols = 7 + (1 if show_guide else 0)
    today_key = ps.day_key(today) if today else ""

    head = "".join(
        f"<th class='wk-day{' is-today' if day == today_key else ''}'>{esc(label)}</th>"
        for day, label in zip(grid["days"], grid["header"]))
    if show_guide:
        head += "<th class='wk-guide-head'>하루 권장 학습 시간</th>"

    body = []
    for row in grid["rows"]:
        tds = []
        for cell in row["cells"]:
            cls, inner = _wk_cell_html(cell, ps.SUBJECT_COLORS)
            tds.append(f"<td class='{cls}'>{inner}</td>")
        if show_guide:
            item = guide.get(row["key"])
            if item:
                title, sub, color = item
                sub_html = f"<small>{esc(sub)}</small>" if sub else ""
                tds.append(f"<td class='wk-guide g-{esc(color)}'>{esc(title)}{sub_html}</td>")
            else:
                tds.append("<td class='wk-guide'></td>")
        body.append(f"<tr><th class='wk-time'>{esc(row['label'])}</th>{''.join(tds)}</tr>")

    range_text = ps.week_label(week) if week else ""
    tag = week_tag(week, today) if week else ""
    state = ("<span class='wk-badge on'>확정</span>" if confirmed
             else "<span class='wk-badge'>작성 중</span>")
    legend = "".join(
        f"<span class='lg2'><i style='background:{esc(color)}'></i>{esc(label)}</span>"
        for sid, label, color in ps.SUBJECTS)
    logo_top = brand.hwangseong()
    logo_bottom = brand.daesung()
    return (
        f"<div class='wk'><div class='wk-top'><div class='wk-title'>"
        f"<div class='wk-logo'>{logo_top}</div>"
        f"<div class='wk-h1'>자기주도 학습 플랜</div></div>"
        f"<div class='wk-meta'>{state}<b>{esc(range_text)}</b>"
        f"{('<span>' + esc(tag) + '</span>') if tag else ''}</div></div>"
        f"<div class='wk-scroll'><table class='wk-table'><colgroup>"
        f"<col class='wk-c-time'>{'<col class=wk-c-day>' * 7}"
        f"{'<col class=wk-c-guide>' if show_guide else ''}</colgroup>"
        f"<thead><tr><th class='wk-time-head'>시간</th>{head}</tr></thead>"
        f"<tbody>{''.join(body)}</tbody></table></div>"
        f"<div class='wk-legend'>{legend}"
        f"<span class='lg2'><i class='i-fixed'></i>고정 칸(VOCA·점심·저녁·인재관)</span></div>"
        f"<div class='wk-bottom'>{logo_bottom}</div></div>")


# ── v3.8: 칸을 누르면 교재 병 변화상이 보이는 주간표(원장님 화면) ────────
INTERACTIVE_GRID_CSS = """
*{box-sizing:border-box}
html,body{margin:0;padding:0;background:transparent}
body{font-family:'Malgun Gothic','Apple SD Gothic Neo','Noto Sans KR',system-ui,-apple-system,sans-serif;
  color:#1f2937;font-size:12px;line-height:1.35}
.wk{background:#fff;border:1px solid #cbd5e1;border-radius:10px;padding:10px 12px 8px;
  box-shadow:0 3px 14px rgba(15,23,42,.06)}
.wk-top{display:flex;justify-content:space-between;align-items:flex-end;gap:10px;
  border-bottom:2px solid #0f172a;padding-bottom:6px;margin-bottom:8px;flex-wrap:wrap}
.wk-title{display:flex;align-items:center;gap:10px}
.wk-logo img{height:38px;display:block}
.wk-h1{font-size:20px;font-weight:900;letter-spacing:1px;color:#0f172a}
.wk-meta{display:flex;align-items:center;gap:8px;font-size:11px;color:#475569;flex-wrap:wrap}
.wk-meta b{font-size:12px;color:#0f172a}
.wk-badge{background:#eef2f8;color:#475569;font-weight:900;border-radius:999px;padding:2px 8px;font-size:10px}
.wk-badge.on{background:#dcfce7;color:#166534}
.wk-scroll{overflow-x:auto;-webkit-overflow-scrolling:touch}
table.wk-table{border-collapse:collapse;width:100%;min-width:780px;table-layout:fixed}
.wk-table th,.wk-table td{border:1px solid #94a3b8;padding:2px 4px;text-align:center;
  vertical-align:middle;font-size:11px;color:#1f2937!important;height:29px}
.wk-table thead th{background:#f1f5f9;font-weight:900;font-size:11.5px;color:#0f172a!important}
.wk-time{background:#f8fafc;font-size:9.5px;font-weight:800;color:#334155!important;white-space:nowrap}
col.wk-c-time{width:80px}
.wk-day.is-today{background:#fef3c7!important;color:#92400e!important}
.wk-guide-head{background:#fff7ed!important;font-size:9.5px!important;color:#9a3412!important}
.wk-guide{background:#fffdf7;font-size:9px;color:#78350f!important;text-align:left!important;padding:1px 4px!important}
.wk-guide small{display:block;color:#92400e;font-size:8.5px;font-weight:700}
.g-yellow{background:#fde047!important;color:#713f12!important;font-weight:900}
.g-blue{background:#bfdbfe!important;color:#1e3a8a!important;font-weight:900}
.g-red{background:#f87171!important;color:#7f1d1d!important;font-weight:900}
.wkc-voca{background:#ecfdf5;color:#047857!important;font-weight:900;font-size:10px!important}
.wkc-meal{background:#fffbeb;color:#92400e!important;font-weight:900;font-size:10px!important}
.wkc-injae{background:#fde047!important;color:#713f12!important;font-weight:900;font-size:10px!important}
.wkc-study{background:#f8fbff}
.wkc-in{display:flex;flex-direction:column;line-height:1.2}
.wkc-in b{font-size:10px}
.wkc-in span{font-size:9px;color:#334155!important}
.wkc-in em{font-size:8.5px;color:#64748b!important;font-style:normal}
.wk-legend{display:flex;gap:10px;flex-wrap:wrap;font-size:10px;color:#475569!important;margin-top:6px;align-items:center}
.lg2{display:inline-flex;align-items:center;gap:4px}
.lg2 i{width:10px;height:10px;border-radius:3px;display:inline-block}
.i-fixed{background:#fde047}
.wk-bottom{display:flex;justify-content:center;align-items:center;gap:8px;margin-top:8px;
  border-top:1px dashed #cbd5e1;padding-top:6px}
.wk-bottom img{height:26px}

/* v3.8 — 칸 클릭 → 교재 병 변화상 */
.wk-table td[data-key]{cursor:pointer;-webkit-tap-highlight-color:transparent;position:relative;
  user-select:none;-webkit-user-select:none}
.wk-table td[data-key]:focus{outline:2px solid #f59e0b;outline-offset:-2px}
.wk-table td.wkc-study{border:1px solid #93c5fd;background:#f8fbff;
  box-shadow:inset 0 0 0 1px rgba(147,197,253,.45)}
.wk-table td.wkc-study:hover{background:#e8f2ff}
.wk-table td.wkc-study.selected{outline:3px solid #f59e0b;outline-offset:-3px;background:#fff7df!important}
.wkc-study.has-badge .wkc-in{padding-top:10px}
.wk-cell-badge{position:absolute;right:2px;top:2px;display:inline-block;font-size:8px;font-weight:900;
  background:#1d4ed8;color:#fff!important;border-radius:999px;padding:1px 5px;line-height:1.35;
  white-space:nowrap;pointer-events:none;box-shadow:0 1px 2px rgba(15,23,42,.25)}
.wk-cell-badge.done{background:#047857}
.wk-hint{font-size:11px;color:#475569;margin:6px 2px 0;line-height:1.45}
.wk-hint b{color:#1d4ed8}

.wk-detail{margin-top:10px;background:#fff;border:1px solid #cbd5e1;border-radius:12px;
  padding:12px 14px;box-shadow:0 3px 14px rgba(15,23,42,.08)}
.wk-detail[hidden]{display:none}
.wd-head{display:flex;justify-content:space-between;align-items:flex-start;gap:10px;
  border-bottom:2px solid #0f172a;padding-bottom:6px;margin-bottom:8px;flex-wrap:wrap}
.wd-when{font-size:11px;font-weight:800;color:#b45309}
.wd-title{font-size:17px;font-weight:900;color:#0f172a;line-height:1.25}
.wd-sub{font-size:11px;color:#475569;margin-top:2px}
.wd-close{background:#eef2f8;border:1px solid #cbd5e1;color:#334155;border-radius:8px;font-size:11px;
  font-weight:800;padding:4px 9px;cursor:pointer;white-space:nowrap}
.wd-note{font-size:11px;color:#1e3a8a;background:#eef4ff;border:1px solid #cddcf7;
  border-radius:8px;padding:6px 9px;margin-bottom:8px}
.wd-empty{font-size:13px;color:#64748b;text-align:center;padding:10px 6px 4px;font-weight:700}
.wd-empty-sub{font-size:11px;color:#94a3b8;text-align:center;padding-bottom:6px}
.wd-bottles{display:flex;flex-direction:column;gap:10px}
.pcard{display:flex;gap:12px;align-items:stretch;border:1px solid #dde5f1;border-radius:12px;
  padding:10px;background:#fbfdff}
.pcard-btl{flex:0 0 236px;display:flex;gap:10px;align-items:center;background:#0b1526;
  border:1px solid #24344d;border-radius:13px;padding:9px 10px;--accent:#4f83ff}
.btl{width:56px;margin:0;position:relative;flex:0 0 56px}
.btl-cap{width:24px;height:6px;margin:0 auto;background:#dbe4f2;border-radius:3px 3px 1px 1px;opacity:.85}
.btl-neck{width:20px;height:14px;margin:0 auto;border:2.5px solid #b9c7dd;border-bottom:none;
  border-radius:6px 6px 0 0;background:rgba(11,21,38,.7)}
.btl-body{position:relative;height:96px;border:2.5px solid #b9c7dd;border-radius:10px 10px 16px 16px;
  background:linear-gradient(180deg,rgba(11,21,38,.9),rgba(15,26,44,.62));overflow:hidden;
  box-shadow:inset 0 0 10px rgba(255,255,255,.07)}
.btl-body:after{content:"";position:absolute;inset:0;pointer-events:none;
  background:repeating-linear-gradient(180deg,transparent 0 23px,rgba(255,255,255,.09) 23px 24px)}
.btl-water{position:absolute;left:0;right:0;bottom:0;transition:height .5s ease;
  background:linear-gradient(180deg,var(--accent,#4f83ff) 0%,var(--accent,#4f83ff) 82%,rgba(255,255,255,.55) 100%)}
.btl-water:before{content:"";position:absolute;top:-4px;left:-3px;right:-3px;height:8px;
  border-radius:50%;background:var(--accent,#4f83ff);opacity:.95}
.btl-shine{position:absolute;left:6px;top:7px;width:6px;height:56%;border-radius:6px;
  background:linear-gradient(180deg,rgba(255,255,255,.5),rgba(255,255,255,0));transform:rotate(6deg)}
.pcard-info{flex:1 1 auto;min-width:0;text-align:left}
.p-name{font-size:13px;font-weight:900;color:#f8fafc!important;line-height:1.25;word-break:keep-all;
  overflow-wrap:anywhere}
.p-sub{font-size:10px;color:#94a3b8!important;margin-top:1px}
.p-pct{font-size:22px;font-weight:900;color:var(--accent,#fbbf24)!important;line-height:1.15;margin-top:2px}
.p-caption{font-size:10px;color:#cbd5e1!important;margin-top:1px}
.p-tail{font-size:10px;color:#94a3b8!important;margin-top:1px}
.p-badge{display:inline-block;margin-top:4px;font-size:10px;font-weight:900;padding:2px 7px;border-radius:999px}
.b-ok{background:#1e3a5f;color:#93c5fd}
.b-watch{background:#78350f;color:#fde68a}
.b-warn{background:#7f1d1d;color:#fecaca}
.b-paused{background:#3730a3;color:#c7d2fe}
.b-done{background:#064e3b;color:#a7f3d0}
.pcard-hist{flex:1 1 auto;min-width:0}
.wd-hist-head{font-size:11px;font-weight:900;color:#334155;margin-bottom:4px}
.wd-hist{list-style:none;margin:0;padding:0;max-height:170px;overflow-y:auto;font-size:11px}
.wd-hist li{display:flex;gap:6px;align-items:baseline;padding:2px 0;border-bottom:1px dashed #e8eef7;
  color:#334155}
.wd-hist .d{color:#64748b;font-size:10px;flex:0 0 auto;font-weight:700}
.wd-hist .minus{color:#b91c1c;font-weight:900;flex:0 0 auto}
.wd-hist .left{color:#1d4ed8;font-weight:800;flex:0 0 auto}
.wd-hist .memo{color:#94a3b8;font-size:10px;overflow:hidden;text-overflow:ellipsis;
  white-space:nowrap;min-width:0}
.wd-hist-none{font-size:11px;color:#94a3b8;padding:6px 0}
@media (max-width:640px){
  .wk{padding:8px 8px 6px}
  .wk-h1{font-size:15px;letter-spacing:0}
  .wk-logo img{height:28px}
  .wk-top{align-items:flex-start}
  .wk-meta{font-size:10px}
  .pcard{flex-direction:column;gap:8px;padding:8px}
  .pcard-btl{flex:0 0 auto}
  .wd-hist{max-height:150px}
}
"""

INTERACTIVE_GRID_JS = """
(function () {
  var DATA = window.__PLAN_BOTTLES__ || {};
  var detail = document.getElementById('plan-detail');
  var selected = null;

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null && text !== '') node.textContent = String(text);
    return node;
  }
  function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }
  function pct(value) { return Math.round(Number(value) || 0) + '%'; }
  function levelPct(value) {
    var n = Number(value) || 0;
    if (n < 0) n = 0;
    if (n > 1) n = 1;
    return (n * 100).toFixed(1) + '%';
  }
  function dateText(iso) {
    var s = String(iso || '');
    if (s.length >= 10) return s.slice(5, 7) + '.' + s.slice(8, 10);
    return s;
  }

  function buildBottle(b) {
    var card = el('div', 'pcard');
    card.setAttribute('data-bottle-id', b.id || '');
    var side = el('div', 'pcard-btl');
    side.style.setProperty('--accent', b.color || '#4f83ff');

    var btl = el('div', 'btl');
    btl.setAttribute('role', 'img');
    btl.setAttribute('aria-label', (b.textbook || '') + ' 병 남은 ' + pct(b.remaining_pct));
    btl.appendChild(el('div', 'btl-cap'));
    btl.appendChild(el('div', 'btl-neck'));
    var body = el('div', 'btl-body');
    var water = el('div', 'btl-water');
    water.style.height = levelPct(b.level);
    body.appendChild(water);
    body.appendChild(el('div', 'btl-shine'));
    btl.appendChild(body);
    side.appendChild(btl);

    var info = el('div', 'pcard-info');
    info.appendChild(el('div', 'p-name', b.textbook || '(교재명 없음)'));
    info.appendChild(el('div', 'p-sub', [b.subject_label, b.unit].filter(Boolean).join(' · ')));
    info.appendChild(el('div', 'p-pct', pct(b.remaining_pct)));
    info.appendChild(el('div', 'p-caption', '남은 ' + b.remaining + ' / ' + b.total + ' ' + (b.unit || '')));
    var tail = b.complete ? '병을 다 비웠습니다'
      : (b.deducted > 0 ? ('정산 ' + b.deducted + (b.unit || '')) : '아직 차감 없음');
    info.appendChild(el('div', 'p-tail', tail));
    var label = b.complete ? (b.complete_label || '완독 (남은 0%)') : (b.status_label || '진행 중');
    info.appendChild(el('span', 'p-badge b-' + (b.complete ? 'done' : (b.status_kind || 'ok')), label));
    side.appendChild(info);
    card.appendChild(side);

    var hist = el('div', 'pcard-hist');
    var rows = b.history || [];
    hist.appendChild(el('div', 'wd-hist-head',
      '날짜별 차감 이력 — 최근 ' + rows.length + '건'
      + (b.history_total > rows.length ? ' / 전체 ' + b.history_total + '건' : '')));
    if (!rows.length) {
      hist.appendChild(el('div', 'wd-hist-none', '아직 차감 기록이 없습니다.'));
    } else {
      var ul = el('ul', 'wd-hist');
      rows.forEach(function (h) {
        var li = el('li');
        li.appendChild(el('span', 'd', dateText(h.date)));
        li.appendChild(el('span', 'minus', '−' + (h.amount || 0)));
        li.appendChild(el('span', 'left', '남은 ' + (h.remaining || 0)));
        if (h.memo) li.appendChild(el('span', 'memo', h.memo));
        ul.appendChild(li);
      });
      hist.appendChild(ul);
    }
    card.appendChild(hist);
    return card;
  }

  function renderDetail(key) {
    var info = DATA[key];
    clear(detail);
    if (!info) { detail.hidden = true; return; }
    var head = el('div', 'wd-head');
    var left = el('div');
    left.appendChild(el('div', 'wd-when', (info.day_label || '') + '요일 · ' + (info.time_label || '')));
    var title = '', sub = '';
    if (info.kind === 'study') {
      title = (info.subject_label || '학습') + (info.textbook ? (' · ' + info.textbook) : '');
      sub = info.goal ? ('목표 ' + info.goal) : '';
    } else if (info.kind === 'empty') {
      title = '빈 칸';
    } else {
      title = info.note || '고정 시간';
    }
    left.appendChild(el('div', 'wd-title', title));
    if (sub) left.appendChild(el('div', 'wd-sub', sub));
    head.appendChild(left);
    var close = el('button', 'wd-close', '닫기 ✕');
    close.type = 'button';
    close.addEventListener('click', function () { select(null); });
    head.appendChild(close);
    detail.appendChild(head);

    if (info.kind === 'study') {
      if (info.bottles && info.bottles.length) {
        if (info.match === 'subject') {
          detail.appendChild(el('div', 'wd-note',
            '교재명이 딱 맞는 병이 없어 같은 과목(' + (info.subject_label || '')
            + ')의 교재 병을 보여 드립니다.'));
        }
        var wrap = el('div', 'wd-bottles');
        info.bottles.forEach(function (b) { wrap.appendChild(buildBottle(b)); });
        detail.appendChild(wrap);
      } else {
        detail.appendChild(el('div', 'wd-empty', '연결된 교재 병이 아직 없습니다.'));
        detail.appendChild(el('div', 'wd-empty-sub',
          '교재명이 같은(또는 같은 과목의) 교재 병이 등록되면 여기에 변화상이 보입니다.'));
      }
    } else if (info.kind === 'empty') {
      detail.appendChild(el('div', 'wd-empty', '학습 내용 없음 — 이 시간 칸에는 아직 계획이 없습니다.'));
    } else {
      detail.appendChild(el('div', 'wd-empty', '고정 시간 — 학습 교재 병이 연결되지 않는 고정 일정입니다.'));
      detail.appendChild(el('div', 'wd-empty-sub', info.note || '고정 일정'));
    }
    detail.hidden = false;
  }

  function select(key) {
    if (selected === key) key = null;
    var prev = document.querySelectorAll('.wk-table td.selected');
    for (var i = 0; i < prev.length; i++) prev[i].classList.remove('selected');
    selected = key || null;
    if (!selected) { clear(detail); detail.hidden = true; return; }
    var tds = document.querySelectorAll('.wk-table td[data-key]');
    for (var j = 0; j < tds.length; j++) {
      if (tds[j].getAttribute('data-key') === selected) tds[j].classList.add('selected');
    }
    renderDetail(selected);
  }
  window.__planSelectCell = select;

  var cells = document.querySelectorAll('.wk-table td[data-key]');
  for (var i = 0; i < cells.length; i++) {
    (function (td) {
      var key = td.getAttribute('data-key');
      td.addEventListener('click', function () { select(key); });
      td.addEventListener('keydown', function (e) {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(key); }
      });
    })(cells[i]);
  }
})();
"""


def _script_json(payload: Any) -> str:
    """JSON 직렬화 — `<script>` 안에서 깨지지 않게 `</`를 `<\\/`로 막는다."""
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return (text.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def _interactive_aria(info: Mapping, cell: Mapping | None) -> str:
    """칸 접근성 이름 — 누르면 무엇이 보이는지 한 줄로."""
    kind = info.get("kind") or pb.cell_kind(cell)
    when = f"{info.get('day_label') or ''}요일 {info.get('time_label') or ''}".strip()
    if kind == pb.KIND_STUDY:
        bits = [b for b in (info.get("subject_label"), info.get("textbook"), info.get("goal")) if b]
        return f"{when} 학습 칸 {' '.join(bits)} — 누르면 교재 병 변화상".strip()
    if kind == pb.KIND_EMPTY:
        return f"{when} 빈 칸 — 누르면 안내".strip()
    return f"{when} 고정 시간 {info.get('note') or ''} — 누르면 안내".strip()


def weekly_grid_iframe_height(cells: Any = None, show_guide: bool = True) -> int:
    """iframe 기본 높이(px) — 내용 자동 높이를 못 쓰는 옛 Streamlit에서 쓰는 넉넉한 값."""
    rows = len(wk.ROWS)
    return rows * 34 + 210


def interactive_weekly_grid_html(cells: Any, week: Any = None, today: Any = None,
                                 confirmed: bool = False, show_guide: bool = True,
                                 bottles: Any = None, all_logs: Any = None,
                                 matches: Mapping[str, Mapping] | None = None) -> str:
    r"""원장님 화면용 — 칸을 누르면 연결된 교재 병 변화상이 바로 보이는 주간표(완전한 HTML 문서).

    `st.markdown`은 `<script>`를 지우므로 이 HTML은 iframe 안에서 그린다. 서버 왕복 없이
    탭·클릭에 즉시 반응한다. 기본 모양은 `weekly_grid_html`과 같고, 칸마다 `data-key`·
    잔량 배지(`남은 XX%`)·상세 패널(`#plan-detail`)이 더해진다. 학생 입력 글자는 모두
    `html.escape`하고 데이터는 JSON(`</` → `<\/`)으로만 넣어 XSS를 막는다.
    """
    if matches is None:
        matches = pb.match_cells(cells, bottles or [], all_logs or [])
    grid = wk.matrix(cells)
    guide = {row: (title, sub, color) for row, title, sub, color in wk.DAILY_GUIDE_ROWS}
    today_key = ps.day_key(today) if today else ""

    head = "".join(
        f"<th class='wk-day{' is-today' if day == today_key else ''}'>{esc(label)}</th>"
        for day, label in zip(grid["days"], grid["header"]))
    if show_guide:
        head += "<th class='wk-guide-head'>하루 권장 학습 시간</th>"

    body = []
    for row in grid["rows"]:
        tds = []
        for day, cell in zip(grid["days"], row["cells"]):
            key = f"{day}|{row['key']}"
            info = matches.get(key) or {}
            kind = info.get("kind") or pb.cell_kind(cell)
            cls, inner = _wk_cell_html(cell, ps.SUBJECT_COLORS)
            badge = ""
            if kind == pb.KIND_STUDY and info.get("badge"):
                done = " done" if info.get("remaining_pct") == 0 else ""
                badge = f"<span class='wk-cell-badge{done}'>{esc(info['badge'])}</span>"
                cls = ("wkc wkc-study has-badge" if badge else cls)
            elif not cell:
                cls = "wkc wkc-empty"
            tds.append(
                f"<td class='{cls}' data-key='{esc(key)}' data-kind='{esc(kind)}' "
                f"tabindex='0' role='button' aria-label='{esc(_interactive_aria(info, cell))}'>"
                f"{badge}{inner}</td>")
        if show_guide:
            item = guide.get(row["key"])
            if item:
                title, sub, color = item
                sub_html = f"<small>{esc(sub)}</small>" if sub else ""
                tds.append(f"<td class='wk-guide g-{esc(color)}'>{esc(title)}{sub_html}</td>")
            else:
                tds.append("<td class='wk-guide'></td>")
        body.append(f"<tr><th class='wk-time'>{esc(row['label'])}</th>{''.join(tds)}</tr>")

    range_text = ps.week_label(week) if week else ""
    tag = week_tag(week, today) if week else ""
    state = ("<span class='wk-badge on'>확정</span>" if confirmed
             else "<span class='wk-badge'>작성 중</span>")
    legend = "".join(
        f"<span class='lg2'><i style='background:{esc(color)}'></i>{esc(label)}</span>"
        for sid, label, color in ps.SUBJECTS)
    payload = _script_json(matches)
    return (
        "<!DOCTYPE html><html lang='ko'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<style>{INTERACTIVE_GRID_CSS}</style></head><body>"
        f"<div class='wk'><div class='wk-top'><div class='wk-title'>"
        f"<div class='wk-logo'>{brand.hwangseong()}</div>"
        f"<div class='wk-h1'>자기주도 학습 플랜</div></div>"
        f"<div class='wk-meta'>{state}<b>{esc(range_text)}</b>"
        f"{('<span>' + esc(tag) + '</span>') if tag else ''}</div></div>"
        f"<div class='wk-scroll'><table class='wk-table'><colgroup>"
        f"<col class='wk-c-time'>{'<col class=wk-c-day>' * 7}"
        f"{'<col class=wk-c-guide>' if show_guide else ''}</colgroup>"
        f"<thead><tr><th class='wk-time-head'>시간</th>{head}</tr></thead>"
        f"<tbody>{''.join(body)}</tbody></table></div>"
        f"<div class='wk-legend'>{legend}"
        f"<span class='lg2'><i class='i-fixed'></i>고정 칸(VOCA·점심·저녁·인재관)</span></div>"
        f"<div class='wk-hint'>▸ <b>학습 칸</b>을 누르면 그 칸과 연결된 교재 <b>병 변화상</b>"
        f"(남은 양·진행률·차감 이력)이 바로 아래에 보입니다. "
        f"칸 안의 <b>남은 %</b>는 연결된 병의 잔량입니다.</div>"
        f"<div class='wk-bottom'>{brand.daesung()}</div></div>"
        f"<div id='plan-detail' class='wk-detail' hidden></div>"
        f"<script>window.__PLAN_BOTTLES__={payload};{INTERACTIVE_GRID_JS}</script>"
        "</body></html>")


def weekly_summary_html(cells: Any) -> str:
    """주간 합계 — 표 아래 한 줄 지표(휴대폰에서도 짧게)."""
    summary = wk.summary(cells)
    boxes = [("계획한 시간", ps.minutes_label(summary["minutes"])),
             ("채운 칸", f"{summary['custom_count']}칸"),
             ("계획한 날", f"{summary['planned_days']}/7일"),
             ("목표 교재", f"{len(summary['goal_bottles'])}권")]
    head = "".join(f"<div class='ws-box'><span>{esc(label)}</span><b>{esc(value)}</b></div>"
                   for label, value in boxes)
    subject = "".join(
        f"<div class='ws-sub' style='border-color:{esc(ps.SUBJECT_COLORS.get(sid, '#334155'))}'>"
        f"<span>{esc(ps.SUBJECT_LABELS[sid])}</span><b>{esc(ps.minutes_label(minutes))}</b></div>"
        for sid, minutes in summary["per_subject"].items() if minutes)
    return (f"<div class='ws'><div class='ws-row'>{head}</div>"
            f"{('<div class=\'ws-subs\'>' + subject + '</div>') if subject else ''}</div>")


def today_plan_html(cells: Any, day_key_value: str, closed_reason: str = "",
                    confirmed: bool = True) -> str:
    """오늘 화면 — 오늘 계획(엑셀 표에서 오늘 열만)."""
    rows = wk.day_cells(cells, day_key_value)
    if closed_reason:
        return status_banner_html("오늘은 휴관입니다", f"{closed_reason} · 인재관 수업·자습이 없습니다",
                                  "late")
    if not rows:
        return ("<div class='empty-note'>오늘 계획이 비어 있습니다. '주간 학습플랜' 탭에서 "
                "오늘 칸을 채우고 [주간 계획 확정]을 눌러 주세요.</div>")
    body = []
    for item in rows:
        cell = item["cell"]
        if cell.get("kind") == wk.KIND_MEAL:
            continue
        label = ps.SUBJECT_LABELS.get(str(cell.get("subject") or ""), "") or "고정"
        color = ps.SUBJECT_COLORS.get(str(cell.get("subject") or ""), "#475569")
        book = esc(cell.get("textbook") or "")
        goal = esc(cell.get("goal") or "")
        body.append(
            f"<div class='tp-row'><div class='tp-time'>{esc(item['label'])}</div>"
            f"<div class='tp-main' style='border-left-color:{esc(color)}'>"
            f"<b style='color:{esc(color)}'>{esc(label)}</b>"
            f"{('<span>' + book + '</span>') if book else ''}"
            f"{('<em>' + goal + '</em>') if goal else ''}</div></div>")
    if not body:
        return "<div class='empty-note'>오늘은 고정 칸(식사 등)만 있습니다.</div>"
    summary = wk.summary(cells)
    day_minutes = summary["per_day"].get(day_key_value, 0)
    note = "" if confirmed else "<div class='tp-note'>아직 [주간 계획 확정] 전입니다 — 확정하면 교과 병이 열립니다.</div>"
    return (f"<div class='tp'><div class='tp-list'>{''.join(body)}</div>"
            f"<div class='tp-sum'>오늘 계획 <b>{ps.minutes_label(day_minutes)}</b></div>{note}</div>")


def self_study_reference_html() -> str:
    """참고 카드 — 자기주도 학습표(기본 권장 시간표 틀)."""
    rows = "".join(f"<tr><th>{esc(a)}</th><td>{esc(b)}</td></tr>"
                   for a, b in wk.base_timetable_lines())
    return (f"<div class='ref-card'><table class='ref-table'>{rows}</table>"
            f"<div class='ref-note'>표의 노란 칸(인재관)과 점심·저녁·VOCA는 고정입니다. "
            f"나머지 칸에 내 교과·교재·목표량을 적으세요.</div></div>")


def recommended_books_html(subject: str = "") -> str:
    """참고 카드 — 추천 교재(과목별). subject를 주면 그 과목만."""
    keys = [subject] if subject in wk.RECOMMENDED else list(wk.RECOMMENDED)
    blocks = []
    for sid in keys:
        item = wk.RECOMMENDED[sid]
        color = ps.SUBJECT_COLORS.get(sid, "#334155")
        books = "".join(f"<span class='book-chip'>{esc(b)}</span>" for b in item["books"])
        name = ps.SUBJECT_LABELS.get(sid, sid)
        scope = f"<small>{esc(item['scope'])}</small>" if item.get("scope") else ""
        blocks.append(f"<div class='book-group'><div class='book-head' "
                      f"style='border-left-color:{esc(color)}'><b style='color:{esc(color)}'>"
                      f"{esc(name)}</b>{scope}</div><div class='book-chips'>{books}</div></div>")
    return f"<div class='ref-card'>{''.join(blocks)}</div>"


def tips_html() -> str:
    """참고 카드 — 학습플랜 작성의 팁 6가지(첨부 사진 원문)."""
    items = "".join(f"<li><span class='tip-no'>{i}</span>{esc(text)}</li>"
                    for i, text in enumerate(wk.TIPS, start=1))
    return (f"<div class='ref-card'><div class='ref-h'>💡 학습플랜 작성의 팁</div>"
            f"<ol class='tip-list'>{items}</ol></div>")


def daily_guide_html() -> str:
    """참고 카드 — 하루 권장 학습 시간(첨부 사진 원문)."""
    rows = "".join(
        f"<tr><td><span class='guide-chip g-{esc(color)}'>{esc(title)}</span></td>"
        f"<td>{esc(sub)}</td></tr>" for title, sub, color in wk.DAILY_GUIDE)
    return f"<div class='ref-card'><table class='ref-table guide'>{rows}</table></div>"
