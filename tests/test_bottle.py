"""병 그림(HTML/CSS) — 남은 양·상태·차감 애니메이션·이스케이프."""

from __future__ import annotations

import bottle


def _item(**kwargs):
    base = {"id": "b1", "label": "수학", "textbook": "마플 수1", "remaining": 525,
            "total": 600, "deducted": 75, "unit": "문항", "level": 0.875,
            "color": "#f97316", "status": {"kind": "ok", "label": "진행 중"}}
    base.update(kwargs)
    return base


def test_card_shows_remaining_and_subject():
    html = bottle.bottle_card(_item())
    assert "마플 수1" in html and "수학" in html
    assert "남은 525 / 600 문항" in html
    assert "88%" in html
    assert "정산 75문항" in html


def test_card_complete_message():
    html = bottle.bottle_card(_item(remaining=0, deducted=600, level=0.0,
                                    status={"kind": "done", "label": "완료"}))
    assert "완료" in html and "병을 다 비웠습니다" in html


def test_card_escapes_html():
    html = bottle.bottle_card(_item(textbook="<script>alert(1)</script>", label="수학"))
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_level_sets_water_height():
    html = bottle.bottle_card(_item(level=0.5))
    assert "height:50.0%" in html
    html = bottle.bottle_card(_item(level=0.0, remaining=0, deducted=600))
    assert "height:0.0%" in html


def test_bottles_html_animates_only_when_level_changes():
    changed = bottle.bottles_html([_item()], {"b1": 1.0})
    assert "@keyframes fill_" in changed
    assert "from{height:100.0%}to{height:87.5%}" in changed
    same = bottle.bottles_html([_item()], {"b1": 0.875})
    assert "@keyframes" not in same


def test_bottles_html_marks_status_badges():
    html = bottle.bottles_html([
        _item(id="w", status={"kind": "watch", "label": "미실행 2일"}),
        _item(id="p", status={"kind": "paused", "label": "보류 중 (D-3)"}),
    ])
    assert "bottle-badge b-watch" in html and "미실행 2일" in html
    assert "bottle-badge b-paused" in html and "보류 중 (D-3)" in html


def test_total_zero_is_safe():
    html = bottle.bottle_card(_item(total=0, remaining=0, level=0, unit=""))
    assert "총량 미설정" in html


def test_progress_bar_and_day_bars():
    bar = bottle.progress_bar_html(50, 200)
    assert "width:25.0%" in bar
    assert "empty-note" in bottle.day_bars_html([])
    bars = bottle.day_bars_html([{"weekday": "월", "minutes": 90}, {"weekday": "화", "minutes": 0}])
    assert "90분" in bars and "월" in bars
