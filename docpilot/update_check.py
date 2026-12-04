"""PyPI에 더 새로운 버전이 있는지 알려 주는 가벼운 알림 (MCP 서버용).

PyPI 패키지는 설치한 시점의 버전에 고정되므로, 새 버전이 나와도 사용자는 모른다.
이 모듈은 PyPI를 하루에 한 번만 확인해 결과를 캐시 파일에 남기고, 도구 응답에는 캐시만 읽어
한 줄 알림을 붙인다 — 도구 호출이 네트워크 때문에 느려지거나 실패하지 않는다.

- 네트워크 실패·캐시 손상·`packaging` 없음 등 모든 문제는 조용히 무시한다 (알림이 없을 뿐).
- PyPI 요청에는 패키지 이름만 들어간다. 사용자 정보는 보내지 않는다.
- `DOCPILOT_NO_UPDATE_CHECK=1`이면 확인도 알림도 하지 않는다 (사내망 등).
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.request
from pathlib import Path

PACKAGE = "smart-docgen"
_URL = f"https://pypi.org/pypi/{PACKAGE}/json"
_TTL_SECONDS = 24 * 3600
_TIMEOUT_SECONDS = 3

_notice_shown = False


def _disabled() -> bool:
    return os.environ.get("DOCPILOT_NO_UPDATE_CHECK", "").strip().lower() in ("1", "true", "yes")


def _cache_path() -> Path:
    return Path.home() / ".cache" / PACKAGE / "latest_version.json"


def installed_version() -> str:
    from docpilot import __version__

    return __version__


def _read_cache() -> dict | None:
    try:
        data = json.loads(_cache_path().read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("latest"), str):
            return data
    except (OSError, ValueError):
        pass
    return None


def _write_cache(latest: str) -> None:
    try:
        path = _cache_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"latest": latest, "checked_at": time.time()}), encoding="utf-8")
    except OSError:
        pass


def _fetch_latest() -> str | None:
    """PyPI가 알려 주는 최신 정식 버전. 실패하면 None."""
    try:
        req = urllib.request.Request(_URL, headers={"User-Agent": PACKAGE})
        with urllib.request.urlopen(req, timeout=_TIMEOUT_SECONDS) as resp:  # noqa: S310 — 고정 https URL
            version = json.load(resp)["info"]["version"]
        return version if isinstance(version, str) else None
    except Exception:  # noqa: BLE001 — 어떤 실패든 알림만 포기한다
        return None


def refresh_cache(force: bool = False) -> str | None:
    """캐시가 오래됐으면 PyPI를 확인해 갱신하고, 알고 있는 최신 버전을 돌려준다 (네트워크를 쓸 수 있음)."""
    if _disabled():
        return None
    cached = _read_cache()
    fresh = cached is not None and time.time() - cached.get("checked_at", 0) < _TTL_SECONDS
    if fresh and not force:
        return cached["latest"]
    latest = _fetch_latest()
    if latest:
        _write_cache(latest)
        return latest
    return cached["latest"] if cached else None


def start_background_check() -> None:
    """서버 시작 때 호출 — 캐시 갱신을 백그라운드에서 해 두어 도구 호출이 기다리지 않게 한다."""
    if _disabled():
        return
    threading.Thread(target=refresh_cache, name="docpilot-update-check", daemon=True).start()


def _is_newer(latest: str, installed: str) -> bool:
    try:
        from packaging.version import InvalidVersion, Version
    except ImportError:
        return False
    try:
        return Version(latest) > Version(installed)
    except InvalidVersion:
        return False


def update_message(installed: str | None = None) -> str | None:
    """새 버전이 있으면 안내 문구, 없거나 모르면 None. 네트워크 없이 캐시만 읽는다."""
    if _disabled():
        return None
    cached = _read_cache()
    if cached is None:
        return None
    current = installed or installed_version()
    latest = cached["latest"]
    if not _is_newer(latest, current):
        return None
    return (
        f"[업데이트 알림] smart-docgen {latest} 버전이 나왔습니다 (현재 {current}). "
        f'업데이트: pip install -U "smart-docgen[mcp]" 실행 후 Claude Desktop을 다시 시작하세요.'
    )


def take_notice() -> str | None:
    """프로세스당 한 번만 알림을 돌려준다 (도구 응답마다 반복되지 않게). 알림 대상이 아니면 None."""
    global _notice_shown
    if _notice_shown:
        return None
    msg = update_message()
    if msg:
        _notice_shown = True
    return msg
