"""`.env` 로딩 — import 시점이 아니라 설정값을 처음 읽을 때, 현재 작업 폴더 기준으로 한 번만 읽는다.

예전엔 `import docpilot`이 패키지 설치 위치에서 위로 올라가며 `.env`를 찾았다. 그래서 editable 설치(개발용)
에서는 docpilot을 import한 다른 프로젝트가 docpilot 레포의 `.env`를 받아 썼고, 전역 설치에서는 사용자
프로젝트의 `.env`를 찾지 못했다.
"""
from __future__ import annotations

import os

_loaded = False


def load_env() -> None:
    """현재 작업 폴더에서 위로 올라가며 찾은 첫 `.env`를 프로세스당 한 번 읽는다.

    이미 설정된 환경변수는 덮어쓰지 않는다 (python-dotenv 기본 동작).
    """
    global _loaded
    if _loaded:
        return
    _loaded = True
    from dotenv import find_dotenv, load_dotenv
    load_dotenv(find_dotenv(usecwd=True))


def getenv(name: str, default: str | None = None) -> str | None:
    """`os.environ.get()`과 같되, 처음 호출될 때 `.env`를 먼저 읽는다."""
    load_env()
    return os.environ.get(name, default)
