"""새 버전 알림 — PyPI·홈 폴더를 건드리지 않고 시험한다."""
from __future__ import annotations

import importlib.util
import json
import time

import pytest

from docpilot import update_check as uc


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    monkeypatch.delenv("DOCPILOT_NO_UPDATE_CHECK", raising=False)
    monkeypatch.setattr(uc, "_cache_path", lambda: tmp_path / "latest.json")
    monkeypatch.setattr(uc, "_notice_shown", False)

    def _no_network():
        raise AssertionError("테스트 중 PyPI를 호출하면 안 된다")

    monkeypatch.setattr(uc, "_fetch_latest", _no_network)
    return tmp_path


def _write_cache(tmp_path, latest, age=0.0):
    (tmp_path / "latest.json").write_text(
        json.dumps({"latest": latest, "checked_at": time.time() - age}), encoding="utf-8"
    )


def test_no_cache_means_no_notice():
    assert uc.update_message("0.3.0") is None


def test_newer_in_cache_gives_notice(_isolated):
    _write_cache(_isolated, "0.3.1")
    msg = uc.update_message("0.3.0")
    assert msg and "0.3.1" in msg and "0.3.0" in msg and "pip install -U" in msg


def test_same_or_older_gives_none(_isolated):
    _write_cache(_isolated, "0.3.0")
    assert uc.update_message("0.3.0") is None
    assert uc.update_message("0.3.1.dev2") is None  # 개발판이 최신 정식판보다 앞서면 알리지 않음


def test_unparseable_installed_version_is_silent(_isolated):
    _write_cache(_isolated, "0.3.1")
    assert uc.update_message("not a version") is None


def test_corrupt_cache_is_ignored(_isolated):
    (_isolated / "latest.json").write_text("{not json", encoding="utf-8")
    assert uc.update_message("0.3.0") is None


def test_disabled_by_env(_isolated, monkeypatch):
    _write_cache(_isolated, "9.9.9")
    monkeypatch.setenv("DOCPILOT_NO_UPDATE_CHECK", "1")
    assert uc.update_message("0.3.0") is None
    assert uc.refresh_cache() is None


def test_notice_only_once_per_process(_isolated, monkeypatch):
    _write_cache(_isolated, "9.9.9")
    monkeypatch.setattr(uc, "installed_version", lambda: "0.3.0")
    assert uc.take_notice() is not None
    assert uc.take_notice() is None


def test_refresh_uses_fresh_cache_without_network(_isolated):
    _write_cache(_isolated, "0.3.1", age=60)
    assert uc.refresh_cache() == "0.3.1"  # _fetch_latest가 호출되면 AssertionError


def test_refresh_fetches_when_stale_and_writes_cache(_isolated, monkeypatch):
    _write_cache(_isolated, "0.3.0", age=uc._TTL_SECONDS + 60)
    monkeypatch.setattr(uc, "_fetch_latest", lambda: "0.4.0")
    assert uc.refresh_cache() == "0.4.0"
    assert json.loads((_isolated / "latest.json").read_text(encoding="utf-8"))["latest"] == "0.4.0"


def test_network_failure_falls_back_to_stale_cache(_isolated, monkeypatch):
    _write_cache(_isolated, "0.3.1", age=uc._TTL_SECONDS + 60)
    monkeypatch.setattr(uc, "_fetch_latest", lambda: None)
    assert uc.refresh_cache() == "0.3.1"


def test_network_failure_without_cache_is_none(monkeypatch):
    monkeypatch.setattr(uc, "_fetch_latest", lambda: None)
    assert uc.refresh_cache() is None


@pytest.mark.skipif(importlib.util.find_spec("mcp") is None, reason="mcp 미설치")
def test_mcp_tool_response_gets_notice_and_signature_survives(_isolated, monkeypatch):
    import asyncio

    from docpilot import mcp_server

    _write_cache(_isolated, "9.9.9")
    monkeypatch.setattr(uc, "installed_version", lambda: "0.3.0")

    tools = {t.name: t for t in asyncio.run(mcp_server.mcp.list_tools())}
    assert {"describe_template", "fill_template", "convert_document", "retrieve_context",
            "generate_template"} <= set(tools)
    # 데코레이터가 도구 인자 스키마를 망가뜨리지 않았는지
    assert "template" in tools["fill_template"].inputSchema["properties"]

    out = mcp_server.convert_document("C:/없는/파일.hwp")
    assert "파일을 찾을 수 없습니다" in out and "9.9.9" in out
    assert "9.9.9" not in mcp_server.convert_document("C:/없는/파일.hwp")  # 두 번째부터는 붙지 않음
