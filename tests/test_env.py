"""`.env` 로딩 — import만으로는 읽지 않고, 설정값을 처음 읽을 때 현재 작업 폴더 기준으로 읽는다."""
from __future__ import annotations

import os
import subprocess
import sys

_MARKER = "DOCPILOT_ENV_TEST_MARKER"


def test_dotenv_is_read_from_cwd_on_first_setting_lookup_not_on_import(tmp_path):
    (tmp_path / ".env").write_text(f"{_MARKER}=from-cwd\n", encoding="utf-8")
    code = (
        "import os, docpilot\n"
        f"print(os.environ.get({_MARKER!r}))\n"
        "from docpilot._env import getenv\n"
        f"print(getenv({_MARKER!r}))\n"
    )
    env = {k: v for k, v in os.environ.items() if k != _MARKER}
    out = subprocess.run(
        [sys.executable, "-c", code], cwd=tmp_path, env=env,
        capture_output=True, text=True, check=True,
    ).stdout.split()

    assert out == ["None", "from-cwd"]
