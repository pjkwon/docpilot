"""사용자 폴더 경로."""
from __future__ import annotations

import sys
from pathlib import Path

# FOLDERID_Documents — Windows 알려진 폴더 '문서'
_FOLDERID_DOCUMENTS = "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}"


def documents_dir() -> Path:
    """사용자의 실제 '문서' 폴더.

    Windows에서는 알려진 폴더 API로 구한다 — 문서 폴더가 OneDrive 등으로 리디렉션돼 있으면
    `~/Documents`는 탐색기의 '문서'와 다른 폴더라 사용자가 파일을 찾지 못한다.
    API를 못 쓰면 `~/Documents`.
    """
    if sys.platform == "win32":
        try:
            return Path(_known_folder(_FOLDERID_DOCUMENTS))
        except OSError:
            pass
    return Path.home() / "Documents"


def _known_folder(folder_id: str) -> str:
    import ctypes
    from ctypes import wintypes
    import uuid

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD), ("Data4", wintypes.BYTE * 8),
        ]

    u = uuid.UUID(folder_id)
    guid = GUID(u.fields[0], u.fields[1], u.fields[2], (wintypes.BYTE * 8).from_buffer_copy(u.bytes[8:]))
    out = ctypes.c_wchar_p()
    shell32 = ctypes.windll.shell32
    ole32 = ctypes.windll.ole32
    hr = shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out))
    try:
        if hr != 0 or not out.value:
            raise OSError(f"SHGetKnownFolderPath failed: {hr:#x}")
        return out.value
    finally:
        ole32.CoTaskMemFree(out)
