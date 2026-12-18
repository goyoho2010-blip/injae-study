"""보정 스크립트(tools/fix_kst_timestamps.py) 시험 — 임시 SQLite에서만 돌린다(실서버 아님)."""

from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import fix_kst_timestamps as fix  # noqa: E402
from storage import Store  # noqa: E402

CUTOFF = datetime(2026, 12, 19, 14, 0)     # v3.7 배포 시각(KST) 가정 → 옛 기록 기준은 12-19 05:00 UTC


@pytest.fixture()
def store(tmp_path):
    s = Store(data_dir=str(tmp_path / "fix-data"))
    s.upsert_students([{"name": "홍길동", "school": "횡성고", "grade": "고1",
                        "class_no": "1-3", "phone4": "1234"},
                       {"name": "김인재", "school": "횡성여고", "grade": "고2",
                        "class_no": "2-1", "phone4": "5678"}])
    return s


def _exec(store, sql, params=()):
    with sqlite3.connect(store.db) as conn:
        conn.execute(sql, params)
        conn.commit()


def _rows(store, sql, params=()):
    with sqlite3.connect(store.db) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(r) for r in conn.execute(sql, params)]


def _insert_session(store, sid, student_id, **fields):
    row = {"id": sid, "student_id": student_id, "date": "", "started_at": "",
           "start_deadline": "", "start_late": 0, "start_late_min": 0, "closed_at": "",
           "close_deadline": "", "close_late": 0, "close_late_min": 0, "close_pct": 0,
           "close_memo": ""}
    row.update(fields)
    cols = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    _exec(store, f"INSERT INTO study_day_sessions ({cols}) VALUES ({marks})", list(row.values()))


def _student_id(store, name):
    return store.find_student(name, "1234" if name == "홍길동" else "5678")["id"]


# ── sessions ─────────────────────────────────────────────────────────
def test_session_utc_times_shift_to_kst_and_late_recomputed(store):
    sid = _student_id(store, "홍길동")
    _insert_session(store, "sess1", sid, date="2026-12-14", started_at="00:05",
                    start_deadline="09:00", start_late=0, start_late_min=0,
                    closed_at="13:40", close_deadline="22:50", close_late=0,
                    close_late_min=0, close_pct=80, close_memo="지수법칙 복습")
    backend = fix.SqliteBackend(str(Path(store.root)))
    plan = fix.repair_sessions(_rows(store, "SELECT * FROM study_day_sessions"), CUTOFF)
    assert len(plan.updates) == 1 and not plan.inserts and not plan.deletes
    changes = plan.updates[0]["changes"]
    assert changes["started_at"] == "09:05"     # UTC 00:05 → KST 09:05
    assert changes["start_late"] is True and changes["start_late_min"] == 5
    assert changes["closed_at"] == "22:40"      # UTC 13:40 → KST 22:40
    assert "date" not in changes and "close_memo" not in changes and "close_pct" not in changes
    fix.apply_plan(backend, plan)
    row = _rows(store, "SELECT * FROM study_day_sessions WHERE id='sess1'")[0]
    assert row["start_late"] == 1 and row["start_late_min"] == 5
    assert row["close_late"] == 0 and row["close_late_min"] == 0
    assert row["close_pct"] == 80 and row["close_memo"] == "지수법칙 복습"


def test_session_0900_kst_start_is_on_time_after_repair(store):
    sid = _student_id(store, "홍길동")
    # UTC 00:00 = KST 09:00 → 정시 / 옛 기록은 UTC 00:00이라 정시로도 저장돼 있었지만 시각이 틀렸다
    _insert_session(store, "sess2", sid, date="2026-12-14", started_at="00:00",
                    start_deadline="09:00", start_late=0, start_late_min=0)
    plan = fix.repair_sessions(_rows(store, "SELECT * FROM study_day_sessions"), CUTOFF)
    changes = plan.updates[0]["changes"]
    assert changes["started_at"] == "09:00"
    assert not changes.get("start_late") and not changes.get("start_late_min")


def test_session_early_morning_moves_to_next_kst_date(store):
    sid = _student_id(store, "홍길동")
    # UTC 2026-12-17 23:30 = KST 2026-12-18 08:30 (v3.7 전에는 12-17 행, 23:30으로 저장)
    _insert_session(store, "sess3", sid, date="2026-12-17", started_at="23:30",
                    start_deadline="09:00", start_late=0, start_late_min=0)
    backend = fix.SqliteBackend(str(Path(store.root)))
    plan = fix.repair_sessions(_rows(store, "SELECT * FROM study_day_sessions"), CUTOFF)
    assert len(plan.updates) == 1 and plan.updates[0]["key_value"] == "sess3"
    fix.apply_plan(backend, plan)
    row = _rows(store, "SELECT * FROM study_day_sessions WHERE id='sess3'")[0]
    assert row["date"] == "2026-12-18" and row["started_at"] == "08:30"
    assert row["start_late"] == 0 and row["start_late_min"] == 0


def test_session_row_split_across_utc_date_boundary(store):
    sid = _student_id(store, "홍길동")
    # 한 UTC 행(12-17)에 12-17 저녁 마감(13:40 UTC=22:40 KST)과 12-18 아침 시작(23:30 UTC=08:30 KST)이 함께
    _insert_session(store, "sess4", sid, date="2026-12-17", started_at="23:30",
                    start_deadline="09:00", closed_at="13:40", close_deadline="22:50",
                    close_pct=70, close_memo="메모")
    backend = fix.SqliteBackend(str(Path(store.root)))
    plan = fix.repair_sessions(_rows(store, "SELECT * FROM study_day_sessions"), CUTOFF)
    assert len(plan.updates) == 1 and len(plan.inserts) == 1 and not plan.deletes
    assert plan.updates[0]["key_value"] == "sess4"
    fix.apply_plan(backend, plan)
    rows = {r["date"]: r for r in _rows(store, "SELECT * FROM study_day_sessions")}
    assert set(rows) == {"2026-12-17", "2026-12-18"}
    assert rows["2026-12-17"]["id"] == "sess4"
    assert rows["2026-12-17"]["closed_at"] == "22:40" and rows["2026-12-17"]["started_at"] == ""
    assert rows["2026-12-17"]["close_pct"] == 70 and rows["2026-12-17"]["close_memo"] == "메모"
    assert rows["2026-12-18"]["started_at"] == "08:30" and rows["2026-12-18"]["closed_at"] == ""
    assert rows["2026-12-18"]["id"] != "sess4"


def test_session_two_rows_merge_into_one_kst_date(store):
    sid = _student_id(store, "홍길동")
    # 12-18 08:30 시작(UTC 12-17 23:30 행) + 12-18 22:40 마감(UTC 12-18 13:40 행) → 12-18 한 행으로
    _insert_session(store, "morning", sid, date="2026-12-17", started_at="23:30",
                    start_deadline="09:00")
    _insert_session(store, "evening", sid, date="2026-12-18", closed_at="13:40",
                    close_deadline="22:50", close_pct=90, close_memo="저녁 마감")
    backend = fix.SqliteBackend(str(Path(store.root)))
    plan = fix.repair_sessions(_rows(store, "SELECT * FROM study_day_sessions"), CUTOFF)
    assert [d["key_value"] for d in plan.deletes] == ["morning"]
    assert len(plan.updates) == 1 and plan.updates[0]["key_value"] == "evening"
    fix.apply_plan(backend, plan)
    rows = _rows(store, "SELECT * FROM study_day_sessions")
    assert len(rows) == 1 and rows[0]["id"] == "evening"
    assert rows[0]["date"] == "2026-12-18"
    assert rows[0]["started_at"] == "08:30" and rows[0]["closed_at"] == "22:40"
    assert rows[0]["close_pct"] == 90 and rows[0]["close_memo"] == "저녁 마감"


def test_session_conflict_is_reported_and_left_alone(store):
    sid = _student_id(store, "홍길동")
    _insert_session(store, "a", sid, date="2026-12-17", started_at="23:30", start_deadline="09:00")
    _insert_session(store, "b", sid, date="2026-12-18", started_at="00:05", start_deadline="09:00")
    plan = fix.repair_sessions(_rows(store, "SELECT * FROM study_day_sessions"), CUTOFF)
    assert plan.counts.get("sessions_conflict") == 1
    assert not plan.updates and not plan.inserts and not plan.deletes
    assert any("확인 필요" in note for note in plan.notes)


def test_session_after_cutoff_is_untouched(store):
    sid = _student_id(store, "홍길동")
    # v3.7 배포(12-19 14:00 KST) 뒤 정상 기록: 15:10 KST = 벽시계 15:10 ≥ 기준(12-19 05:00 UTC)
    _insert_session(store, "new", sid, date="2026-12-19", started_at="15:10",
                    start_deadline="09:00", start_late=1, start_late_min=370)
    plan = fix.repair_sessions(_rows(store, "SELECT * FROM study_day_sessions"), CUTOFF)
    assert not plan.updates and plan.counts.get("sessions_already_kst") == 1


# ── 주간 플랜·시각 칸·차감 기록 ──────────────────────────────────────
def test_week_plan_confirmed_at_and_updated_at_shift(store):
    sid = _student_id(store, "홍길동")
    store.save_plan(sid, "2026-12-14", {"weekly": {"status": "confirmed",
                                                   "confirmed_at": "2026-12-14T00:05:00",
                                                   "cells": {}, "links": {}}})
    _exec(store, "UPDATE study_week_plans SET updated_at=? WHERE student_id=?",
          ("2026-12-14T00:05:00", sid))
    backend = fix.SqliteBackend(str(Path(store.root)))
    plan = fix.build_plan(backend, CUTOFF)
    fix.apply_plan(backend, plan)
    row = _rows(store, "SELECT * FROM study_week_plans WHERE student_id=?", (sid,))[0]
    plan_data = json.loads(row["plan"])
    assert plan_data["weekly"]["confirmed_at"] == "2026-12-14T09:05:00"
    assert row["updated_at"] == "2026-12-14T09:05:00"


def test_bottle_log_date_and_created_at_and_completed_at(store):
    sid = _student_id(store, "홍길동")
    bottle = store.add_bottle(sid, "math", "마플 수1", "문항", 10)
    store.add_bottle_log(sid, bottle["id"], "2026-12-17", 10, "마감 정산")
    # 옛 기록: UTC 12-17 23:30 (= 한국 12-18 08:30)에 기록 → date 12-17, created_at UTC 벽시계
    _exec(store, "UPDATE study_bottle_logs SET created_at=?, date=? WHERE bottle_id=?",
          ("2026-12-17T23:30:00", "2026-12-17", bottle["id"]))
    _exec(store, "UPDATE study_bottles SET completed_at=?, created_at=? WHERE id=?",
          ("2026-12-17", "2026-12-17T23:30:00", bottle["id"]))
    backend = fix.SqliteBackend(str(Path(store.root)))
    plan = fix.build_plan(backend, CUTOFF)
    fix.apply_plan(backend, plan)
    log = _rows(store, "SELECT * FROM study_bottle_logs WHERE bottle_id=?", (bottle["id"],))[0]
    assert log["date"] == "2026-12-18"
    assert log["created_at"] == "2026-12-18T08:30:00"
    b = _rows(store, "SELECT * FROM study_bottles WHERE id=?", (bottle["id"],))[0]
    assert b["completed_at"] == "2026-12-18"
    assert b["created_at"] == "2026-12-18T08:30:00"


def test_seminar_row_is_never_shifted(store):
    _exec(store, "INSERT INTO study_students(id,name,school,grade,class_no,phone4,schedule,"
                 "active,note,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
          ("seminar_abc123", "학부모", "", "고1 목 6시", "__seminar_202612__", None,
           "{}", 0, "", "2026-12-16T20:30:00+09:00"))
    backend = fix.SqliteBackend(str(Path(store.root)))
    plan = fix.build_plan(backend, CUTOFF)
    assert not any(u["table"] == "study_students" and u["key_value"] == "seminar_abc123"
                   for u in plan.updates)
    assert plan.counts.get("timestamps_seminar_skipped") == 1


def test_cli_dry_run_changes_nothing_and_apply_writes(store, capsys):
    sid = _student_id(store, "홍길동")
    _insert_session(store, "sess1", sid, date="2026-12-14", started_at="00:05",
                    start_deadline="09:00")
    before = _rows(store, "SELECT * FROM study_day_sessions WHERE id='sess1'")[0]
    assert fix.main(["--data-dir", store.root, "--before", "2026-12-18T14:00"]) == 0
    after_preview = _rows(store, "SELECT * FROM study_day_sessions WHERE id='sess1'")[0]
    assert after_preview == before, "미리보기는 아무것도 바꾸지 않는다"
    assert "미리보기" in capsys.readouterr().out
    assert fix.main(["--data-dir", store.root, "--before", "2026-12-18T14:00", "--apply"]) == 0
    after = _rows(store, "SELECT * FROM study_day_sessions WHERE id='sess1'")[0]
    assert after["started_at"] == "09:05" and after["start_late"] == 1
    assert after["start_late_min"] == 5
