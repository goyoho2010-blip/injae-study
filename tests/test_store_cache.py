"""get_store 캐시 버전 — 핫리로드 때 이전 Store 인스턴스가 재사용되지 않는지 확인한다."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _app_module():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import app  # noqa: PLC0415

    return app


def test_store_version_includes_storage_fingerprint():
    app = _app_module()
    v = app._store_version()
    assert v.startswith(app.STORE_SCHEMA_VERSION + "-")
    assert len(v.split("-")[-1]) == 10


def test_get_store_cache_key_changes_with_version(tmp_path, monkeypatch):
    app = _app_module()
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    app.get_store.clear()

    old = app.get_store("", "", str(tmp_path), version="v-old")
    new = app.get_store("", "", str(tmp_path), version="v-new")
    assert old is not new

    same = app.get_store("", "", str(tmp_path), version="v-new")
    assert same is new
    assert hasattr(new, "overview_bundle")
    app.get_store.clear()


def test_get_store_requires_version():
    import inspect

    app = _app_module()
    param = inspect.signature(app.get_store.__wrapped__ if hasattr(app.get_store, "__wrapped__") else app.get_store).parameters["version"]
    assert param.default is inspect.Parameter.empty
    assert not "version".startswith("_")
