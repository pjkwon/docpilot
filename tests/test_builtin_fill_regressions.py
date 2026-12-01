"""내장 템플릿을 실제로 채워 확인한 빌더 버그의 회귀 테스트 (2026-12-01 전수조사에서 발견, v0.2.6부터 있던 것).

- 표 셀 속 자리: 표를 품은 바깥 문단이 셀 글자까지 모아 첫 칸에 몰아넣어 minutes 머리 표가 한 칸으로 합쳐졌음
- 한 문단의 여러 자리: 첫 번째만 채워 gonmun 하단 5개가 {{}}로 남았음
- HTML 목록 글머리표: 새 글머리표 id가 0이 되고 본문 서식(heading type=NONE idRef=0)을 글머리표 서식으로 착각해 재사용
- 값 속 역슬래시: 문자열 치환이라 정규식 이스케이프로 해석됐음
"""
from __future__ import annotations

import sys
import warnings
import zipfile
from pathlib import Path

from lxml import etree

from docpilot import describe_template, extract_placeholders, fill_template

_HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
_HH = "{http://www.hancom.co.kr/hwpml/2011/head}"


def _fill(name: str, overrides: dict, out: Path) -> tuple[Path, list[str]]:
    vals = {s["name"]: ("" if s["optional"] else f"<{s['name']}>") for s in describe_template(name)["sections"]}
    vals.update(overrides)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        path = fill_template(name, vals, out)
    return path, [str(w.message) for w in caught if "채워지지 않은" in str(w.message)]


def _section(path: Path):
    return etree.fromstring(zipfile.ZipFile(path).read("Contents/section0.xml"))


def _text(el) -> str:
    return "".join(t.text or "" for t in el.iter(f"{_HP}t"))


def test_table_cells_are_filled_in_place(tmp_path):
    out, unfilled = _fill("minutes", {}, tmp_path / "m.hwpx")
    assert not unfilled
    cells = [_text(tc) for tc in _section(out).iter(f"{_HP}tc")]
    assert cells == [
        "일시", "<YYYY년 MM월 DD일 HH:MM>", "장소", "<장소>",
        "참석자", "<참석자 목록>", "작성자", "<작성자>",
    ]


def test_all_placeholders_in_one_paragraph_are_filled(tmp_path):
    out, unfilled = _fill("gonmun", {"홈페이지": "www.example.kr"}, tmp_path / "g.hwpx")
    assert not unfilled and extract_placeholders(out) == []
    text = _text(_section(out))
    assert "시행 : <시행번호> ( <시행일자> )" in text
    assert "주소  <주소>  /  www.example.kr" in text
    assert "전송 <팩스번호>  /  <이메일>" in text


def test_html_list_gets_bullet_paragraph_format(tmp_path):
    out, _ = _fill("report", {"결론 내용": "<ul><li>하나</li><li>둘</li></ul>"}, tmp_path / "r.hwpx")
    with zipfile.ZipFile(out) as z:
        header = etree.fromstring(z.read("Contents/header.xml"))
    para_prs = {p.get("id"): p for p in header.iter(f"{_HH}paraPr")}
    bullet_ids = {b.get("id") for b in header.iter(f"{_HH}bullet")}
    assert bullet_ids and "0" not in bullet_ids

    items = [p for p in _section(out) if _text(p) in ("하나", "둘")]
    assert len(items) == 2
    for p in items:
        heading = para_prs[p.get("paraPrIDRef")].find(f"{_HH}heading")
        assert heading.get("type") == "BULLET" and heading.get("idRef") in bullet_ids


def test_backslash_in_value_is_literal(tmp_path):
    path_value = r"C:\Users\me\1\report.hwpx"
    out, _ = _fill("report", {"섹션1 내용": path_value}, tmp_path / "r.hwpx")
    assert path_value in _text(_section(out))


def test_convert_starts_its_own_hangul_instance(tmp_path, monkeypatch):
    """pyhwpx 기본값(new=False)은 실행 중인 한글에 붙어 사용자 창을 숨기고 quit()으로 닫았다."""
    from unittest.mock import MagicMock, patch

    from docpilot.builder import hwp_convert

    monkeypatch.setattr(sys, "platform", "win32")
    src = tmp_path / "a.hwpx"
    src.write_bytes(b"x")
    out = tmp_path / "a.docx"
    module = MagicMock()
    module.Hwp.return_value.save_as.side_effect = lambda path, format: Path(path).write_bytes(b"d")
    with patch.dict("sys.modules", {"pyhwpx": module}):
        hwp_convert.convert_to_docx(src, out)
    module.Hwp.assert_called_once_with(new=True, visible=False)
    module.Hwp.return_value.quit.assert_called_once()


def test_documents_dir_falls_back_off_windows(monkeypatch, tmp_path):
    from docpilot import paths

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    assert paths.documents_dir() == tmp_path / "Documents"


def test_documents_dir_uses_known_folder_on_windows():
    import pytest

    if sys.platform != "win32":
        pytest.skip("Windows 전용")
    import os
    from docpilot.paths import documents_dir

    docs = documents_dir()
    assert docs.is_absolute() and docs.exists()
    # 리디렉션이 없으면 ~/Documents, 있으면 그 위치 — 어느 쪽이든 사용자 홈 아래 또는 다른 드라이브의 실제 폴더
    assert os.path.isdir(docs)
