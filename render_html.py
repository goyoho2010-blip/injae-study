"""화면 조각(HTML) — 정규 시간표·주간 30분 플랜·월간 플래너·하루 상세·상태 안내.

계산은 plan_service / timetable / planner / bottles가 하고, 여기서는 마크업만 만든다.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping

import brand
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
