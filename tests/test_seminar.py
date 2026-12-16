"""설명회 참석 신청(v3.4) — 1회용 신청·명단·삭제와 기존 9 to 10 명부 격리.

study_students 표를 그대로 빌려 쓰되(id=seminar_…, class_no=__seminar_202612__, active=False),
list_students 등 일반 학생 조회·통계에는 절대 섞이지 않는지 확인한다.
화면은 Streamlit AppTest로 `?mode=seminar`(학생·학부모) · `?mode=seminar_admin` · 원장님 탭을 실행한다.
"""

from __future__ import annotations

import csv
import io
import sqlite3
import sys
from pathlib import Path

import pytest

import seminar as sm
import seminar_view as sv
import theme

ROOT = Path(__file__).resolve().parents[1]
AppTest = pytest.importorskip("streamlit.testing.v1").AppTest


# ── 회차·검증·시각 ────────────────────────────────────────────────────
def test_sessions_match_the_given_times():
    assert sm.GRADES == ("고1 목 6시", "고2 목 7시30분")
    assert sm.grade_label("고1 목 6시") == "고1 · 목요일 6시"
    assert sm.grade_label("고2 목 7시30분") == "고2 · 목요일 7시 30분"
    assert sm.session_for("g1")["grade"] == "고1 목 6시"
    assert sm.session_for("없는 회차") is None
    assert sm.is_seminar_row({"id": "seminar_abc"}) and sm.is_seminar_row({"class_no": sm.CLASS_NO})
    assert not sm.is_seminar_row({"id": "s1", "class_no": "1-3"})


def test_clean_application_validation():
    clean = sm.clean_application("고1 목 6시", "  박  학부모 ", " 학부모   동반 ")
    assert clean == {"grade": "고1 목 6시", "name": "박 학부모", "note": "학부모 동반"}
    assert sm.clean_application("고2 목 7시30분", "최학생")["note"] == ""

    with pytest.raises(ValueError) as info:
        sm.clean_application(None, "홍길동")
    assert "회차" in str(info.value)
    with pytest.raises(ValueError) as info:
        sm.clean_application("고1 목 6시", "   ")
    assert "이름" in str(info.value)
    with pytest.raises(ValueError):
        sm.clean_application("고1 목 6시", "가" * (sm.NAME_MAX + 1))
    with pytest.raises(ValueError):
        sm.clean_application("고1 목 6시", "홍길동", "메" * (sm.NOTE_MAX + 1))


def test_now_stamp_is_kst_and_parses_supabase_utc(monkeypatch):
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-16T20:30:00")
    assert sm.now_stamp() == "2026-12-16T20:30:00+09:00"
    assert sm.format_created("2026-12-16T20:30:00+09:00") == "2026-12-16 20:30"
    # 수파베이스(timestamptz)가 UTC(+00:00)로 돌려줘도 한국 시각으로 보여 준다
    assert sm.format_created("2026-12-16T11:30:00+00:00") == "2026-12-16 20:30"
    assert sm.format_created("2026-12-16 20:30:00") == "2026-12-16 20:30"
    assert sm.format_created("") == ""


# ── 저장소(SQLite) ────────────────────────────────────────────────────
def test_add_seminar_application_uses_hidden_study_students_row(store):
    app = store.add_seminar_application("고2 목 7시30분", "최학생", "횡성고")
    assert app["id"].startswith("seminar_")
    assert app["grade"] == "고2 목 7시30분" and app["name"] == "최학생" and app["note"] == "횡성고"
    assert app["session_label"] == "고2 · 목요일 7시 30분"
    assert app["created_at"].endswith("+09:00")
    with sqlite3.connect(store.db) as conn:
        row = conn.execute(
            "SELECT class_no, active, grade, note FROM study_students WHERE id=?",
            (app["id"],)).fetchone()
    assert row == (sm.CLASS_NO, 0, "고2 목 7시30분", "횡성고")


def test_list_seminar_applications_sorted_and_filtered(store, monkeypatch):
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-16T20:10:00")
    store.add_seminar_application("고1 목 6시", "가먼저")
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-16T20:12:00")
    store.add_seminar_application("고2 목 7시30분", "나둘째")
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-16T20:11:00")
    store.add_seminar_application("고1 목 6시", "다셋째")
    assert [x["name"] for x in store.list_seminar_applications()] == ["가먼저", "다셋째", "나둘째"]
    assert [x["name"] for x in store.list_seminar_applications("고1 목 6시")] == ["가먼저", "다셋째"]
    assert [x["name"] for x in store.list_seminar_applications("g2")] == ["나둘째"]


def test_delete_seminar_application_only_removes_that_row(store, two_students):
    student = two_students[0]
    first = store.add_seminar_application("고1 목 6시", "박학부모")
    second = store.add_seminar_application("고2 목 7시30분", "최학생")
    removed = store.delete_seminar_application(first["id"])
    assert removed["name"] == "박학부모"
    assert [x["id"] for x in store.list_seminar_applications()] == [second["id"]]
    with pytest.raises(ValueError):
        store.delete_seminar_application(first["id"])
    with pytest.raises(ValueError):
        store.delete_seminar_application(student["id"])      # 9 to 10 학생은 이 함수로 못 지운다
    assert store.get_student(student["id"]) is not None


def test_clear_seminar_applications_keeps_students_and_records(store, two_students):
    student = two_students[0]
    store.add_bottle(student["id"], "math", "마플 수1", "문항", 100)
    store.add_seminar_application("고1 목 6시", "박학부모")
    store.add_seminar_application("고2 목 7시30분", "최학생")
    assert store.clear_seminar_applications() == 2
    assert store.list_seminar_applications() == []
    assert sorted(s["name"] for s in store.list_students(active_only=False)) == ["김인재", "홍길동"]
    assert len(store.list_bottles(student["id"])) == 1
    assert store.clear_seminar_applications() == 0


def test_seminar_rows_never_appear_in_student_listings(store, two_students):
    student = two_students[0]
    app = store.add_seminar_application("고1 목 6시", "박학부모", "학부모 동반")
    assert [s["name"] for s in store.list_students(active_only=True)] == ["홍길동", "김인재"]
    assert [s["name"] for s in store.list_students(active_only=False)] == ["홍길동", "김인재"]
    assert store.get_student(app["id"]) is None
    assert store.find_student_candidates("박학부모", "") == []
    assert store.find_student("박학부모", "0000") is None
    assert all(s["id"] != app["id"] for s in store.list_students(active_only=False))
    # 숨기기(deactivate_missing)도 설명회 신청 행을 건드리지 않는다
    store.deactivate_missing([student["id"]])
    assert [a["id"] for a in store.list_seminar_applications()] == [app["id"]]
    assert [s["name"] for s in store.list_students(active_only=True)] == ["홍길동"]


def test_seminar_applicant_name_does_not_block_student_registration(store, two_students):
    app = store.add_seminar_application("고1 목 6시", "박산")
    saved = store.add_student({"name": "박산", "school": "횡성고", "grade": "고2",
                               "class_no": "2-1", "phone4": "3456"})
    assert not saved["id"].startswith("seminar_") and saved["id"] != app["id"]
    assert sorted(s["name"] for s in store.list_students(active_only=False)) == ["김인재", "박산", "홍길동"]


def test_export_text_and_csv_format(store, monkeypatch):
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-16T20:10:00")
    store.add_seminar_application("고1 목 6시", "박학부모", "학부모 동반")
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-16T20:15:00")
    store.add_seminar_application("고2 목 7시30분", "최학생")
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-16T20:20:00")
    store.add_seminar_application("고1 목 6시", "김학생", "횡성고")
    apps = store.list_seminar_applications()

    text = sm.export_text(apps)
    assert text.splitlines()[0] == "[겨울방학 자기주도 학습플랜 설명회 신청 명단] (총 3명)"
    assert "■ 고1 목요일 6시 (2명)" in text and "■ 고2 목요일 7시 30분 (1명)" in text
    assert "1. 박학부모 (학부모 동반)" in text and "2. 김학생 (횡성고)" in text
    assert "1. 최학생" in text

    data = sm.csv_bytes(apps)
    assert data.startswith("\ufeff".encode("utf-8")), "엑셀에서 한글이 깨지지 않게 UTF-8 BOM"
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
    assert rows[0] == ["회차", "이름", "메모", "신청시각"]
    assert rows[1] == ["고1 · 목요일 6시", "박학부모", "학부모 동반", "2026-12-16 20:10"]
    assert rows[2] == ["고2 · 목요일 7시 30분", "최학생", "", "2026-12-16 20:15"]
    assert rows[3] == ["고1 · 목요일 6시", "김학생", "횡성고", "2026-12-16 20:20"]

    counts = sm.count_by_session(apps)
    assert [(c["grade"], c["count"]) for c in counts] == [("고1 목 6시", 2), ("고2 목 7시30분", 1)]


# ── 화면(AppTest) ────────────────────────────────────────────────────
@pytest.fixture()
def app_env(tmp_path, monkeypatch):
    data_dir = tmp_path / "appdata"
    monkeypatch.setenv("INJAE_DATA_DIR", str(data_dir))
    monkeypatch.setenv("APP_PASSWORD", "2580")
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-16T20:10:00")
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from storage import Store

    store = Store(data_dir=str(data_dir))
    store.upsert_students([
        {"name": "홍길동", "school": "횡성고", "grade": "고1", "class_no": "1-3", "phone4": "1234"},
    ])
    return {"store": store}


def _app(mode: str | None = None):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    if mode:
        at.query_params["mode"] = mode
    at.run()
    return at


def _texts(at) -> str:
    return " ".join((m.value or "") for m in at.markdown) + " " + " ".join((c.value or "") for c in at.caption)


def _admin_login(at, password: str = "2580"):
    at.text_input(key="study_admin_pw").set_value(password)
    at.button(key="FormSubmitter:study_admin_gate-🔐 관리자 화면 열기").click().run()
    return at


def _submit_button(at):
    return at.button(key=f"FormSubmitter:seminar_apply_form-{sv.APPLY_BUTTON}")


def test_hero_heading_anchor_hidden_so_title_lines_center():
    """Streamlit이 <h2> 뒤에 붙이는 제목 링크(헤더 앵커)는 마지막 줄 폭을 차지해
    두 줄 제목의 아래 줄만 왼쪽으로 밀린다. 히어로 배너 안에서는 감춰야 한다."""
    css = theme.CSS
    assert ".login-hero [data-testid=\"stHeaderActionElements\"]" in css
    assert '.login-hero h2 a[href^="#"]' in css
    assert "display:none!important" in css.split(".login-hero h2 a[href^=\"#\"]", 1)[1].split("}", 1)[0]
    # 제목·상단 라벨·안내 모두 가운데 정렬을 명시한다
    assert "text-align:center" in css.split(".login-hero h2{", 1)[1].split("}", 1)[0]
    assert "text-align:center" in css.split(".lh-sub{", 1)[1].split("}", 1)[0]


def test_seminar_apply_page_renders_without_login(app_env):
    app_env["store"].add_seminar_application("고1 목 6시", "이먼저")
    at = _app("seminar")
    assert not at.exception
    assert [r.key for r in at.radio] == ["seminar_grade"]
    assert at.radio(key="seminar_grade").options == ["고1 · 목요일 6시", "고2 · 목요일 7시 30분"]
    assert at.radio(key="seminar_grade").value is None
    assert [t.key for t in at.text_input] == ["seminar_name", "seminar_note"]
    assert _submit_button(at)
    texts = _texts(at)
    # 히어로 제목·안내는 두 줄을 <br>로 직접 정한다(카톡 인앱 브라우저에서 낱말 중간 줄바꿈 방지)
    assert " ".join(sv.HERO_TITLE_LINES) == sm.TITLE, "히어로 두 줄을 합치면 원래 제목과 같아야 한다"
    assert "<br>".join(sv.HERO_TITLE_LINES) in texts
    assert "<br>".join(sv.HERO_SUB_LINES) in texts
    # 안내 문구는 '학년마다 내용이 다르니 본인 학년과 이름을 쓰고 저장'으로 간다
    assert sv.HERO_SUB_LINES == ("학년마다 내용이 조금 다릅니다.", "본인 학년과 이름을 쓰고 저장하세요.")
    assert sv.APPLY_BUTTON == "✅ 참석 신청 저장"
    # 로그인·관리자 접속 없이 바로 신청, 다른 신청자·학생 이름은 보이지 않는다
    assert "login_name" not in [t.key for t in at.text_input]
    assert not [b for b in at.button if "관리자" in (b.label or "")]
    assert "이먼저" not in texts and "홍길동" not in texts


def test_seminar_apply_submits_and_shows_only_own_confirmation(app_env):
    store = app_env["store"]
    store.add_seminar_application("고1 목 6시", "이먼저")
    at = _app("seminar")
    at.radio(key="seminar_grade").set_value("고2 · 목요일 7시 30분")
    at.text_input(key="seminar_name").set_value("박학부모")
    at.text_input(key="seminar_note").set_value("학부모 동반")
    _submit_button(at).click().run()
    assert not at.exception

    mine = [a for a in store.list_seminar_applications() if a["name"] == "박학부모"]
    assert len(mine) == 1
    assert mine[0]["grade"] == "고2 목 7시30분" and mine[0]["note"] == "학부모 동반"
    assert mine[0]["id"].startswith("seminar_")

    texts = _texts(at)
    assert "참석 신청이 접수되었습니다" in texts
    assert "박학부모" in texts and "고2 · 목요일 7시 30분" in texts and "학부모 동반" in texts
    assert "이먼저" not in texts, "다른 신청자 이름은 보이지 않는다"
    assert [t.key for t in at.text_input] == [], "완료 화면에는 신청 폼이 없다"

    at.button(key="seminar_apply_again").click().run()
    assert not at.exception
    assert at.radio(key="seminar_grade").value is None
    assert at.text_input(key="seminar_name").value == ""


def test_seminar_apply_requires_session_and_name(app_env):
    store = app_env["store"]
    at = _app("seminar")
    _submit_button(at).click().run()
    assert not at.exception
    assert any("회차를 골라 주세요" in (e.value or "") for e in at.error)
    assert store.list_seminar_applications() == []

    at.radio(key="seminar_grade").set_value("고1 · 목요일 6시")
    _submit_button(at).click().run()
    assert not at.exception
    assert any("이름을 적어 주세요" in (e.value or "") for e in at.error)
    assert store.list_seminar_applications() == []


def test_seminar_admin_route_needs_password_then_shows_list(app_env, monkeypatch):
    store = app_env["store"]
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-16T20:10:00")
    store.add_seminar_application("고1 목 6시", "박학부모", "학부모 동반")
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-16T20:15:00")
    store.add_seminar_application("고2 목 7시30분", "최학생")

    at = _app("seminar_admin")
    assert not at.exception
    assert [t.key for t in at.text_input] == ["study_admin_pw"], "암호 전에는 명단이 보이지 않는다"
    assert not at.dataframe
    _admin_login(at, "0000")
    assert not at.session_state.get("study_admin_ok")
    assert not at.dataframe

    _admin_login(at, "2580")
    assert not at.exception
    assert at.session_state["study_admin_ok"] is True
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["전체 신청"] == "2명"
    assert metrics["고1 · 목요일 6시"] == "1명" and metrics["고2 · 목요일 7시 30분"] == "1명"
    table = str(at.dataframe[0].value)
    for needle in ("박학부모", "학부모 동반", "최학생", "2026-12-16 20:10"):
        assert needle in table
    codes = [c.value or "" for c in at.code]
    assert sm.APPLY_URL in codes
    copy_text = next(c for c in codes if c.startswith("[겨울방학"))
    assert "(총 2명)" in copy_text and "1. 박학부모 (학부모 동반)" in copy_text and "1. 최학생" in copy_text
    assert any("CSV" in (b.label or "") for b in at.download_button)


def test_seminar_admin_delete_one_and_clear_all(app_env, monkeypatch):
    store = app_env["store"]
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-16T20:10:00")
    first = store.add_seminar_application("고1 목 6시", "박학부모")
    monkeypatch.setenv("INJAE_FAKE_NOW", "2026-12-16T20:15:00")
    second = store.add_seminar_application("고2 목 7시30분", "최학생")

    at = _app("seminar_admin")
    _admin_login(at)
    at.selectbox(key="seminar_delete_pick_0").set_value(first["id"]).run()
    at.button(key="seminar_delete_btn_0").click().run()
    assert not at.exception
    assert [x["id"] for x in store.list_seminar_applications()] == [second["id"]]
    assert any("삭제 완료" in (s.value or "") for s in at.success)

    # 전체 삭제 — 동의 체크 전에는 버튼이 잠겨 있다
    assert at.button(key="seminar_clear_btn_1").disabled is True
    at.checkbox(key="seminar_clear_confirm_1").check().run()
    at.button(key="seminar_clear_btn_1").click().run()
    assert not at.exception
    assert store.list_seminar_applications() == []
    assert any("명단 전체 삭제 완료" in (s.value or "") for s in at.success)
    assert [s["name"] for s in store.list_students(active_only=False)] == ["홍길동"], "학생 명부는 그대로"


def test_admin_tab_lists_seminar_applicants_without_mixing_students(app_env):
    store = app_env["store"]
    store.add_seminar_application("고1 목 6시", "박학부모", "학부모 동반")
    at = _app("admin")
    _admin_login(at)
    assert not at.exception
    assert "📋 설명회 신청" in [t.label for t in at.tabs]
    overview = str(at.dataframe[0].value)
    assert "홍길동" in overview and "박학부모" not in overview, "설명회 신청은 9 to 10 현황에 섞이지 않는다"
    assert "박학부모" in str(at.dataframe[-1].value) and "학부모 동반" in str(at.dataframe[-1].value)
    roster_choices = at.selectbox(key="roster_delete_pick_0").options
    assert "박학부모" not in " ".join(roster_choices) and len(roster_choices) == 1
