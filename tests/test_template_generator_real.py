"""실제 한글 HWPX 형식(Contents/section0.xml + header.xml, hwpml/2011 네임스페이스)에서의
제목 감지·템플릿 자동 생성.

다른 템플릿 생성 테스트는 예전 단일 파일 형식(content.hml, 2012 네임스페이스) 가짜 파일만 써서,
실제 한글 파일에서 "content.hml not found"·문단 0개로 실패하던 것을 잡지 못했다. 여기서는 내장
report 템플릿(실제 형식)을 채워 만든 문서를 샘플로 쓴다. Reference Mode(style/layout) 빌더 테스트는
test_reference_mode_rebuild.py.
"""
from __future__ import annotations

import warnings
import zipfile
from pathlib import Path

import pytest

from docpilot import extract_placeholders, fill_template
from docpilot.template_generator.extractor import extract

_HP_2011 = "http://www.hancom.co.kr/hwpml/2011/paragraph"


def filled_report(path: Path, title: str, sec1: str, sec2: str) -> Path:
    """내장 report를 채운 실제 형식 문서 — 플레이스홀더 없는 원본 역할."""
    fill_template("report", {
        "보고서 제목": title,
        "작성일: YYYY년 MM월 DD일": "2026년 11월 30일",
        "작성자/부서": "품질팀",
        "섹션1 제목": sec1,
        "섹션1 내용": f"{title}의 {sec1} 본문입니다.",
        "섹션2 제목": sec2,
        "섹션2 내용": f"{title}의 {sec2} 본문입니다.",
        "표 삽입 위치": "",
        "결론": "결론",
        "결론 내용": "개선 추세가 이어진다.",
    }, path)
    return path


def fill_all(template: Path, out: Path) -> str:
    """템플릿의 모든 키를 "[키 새 내용]"으로 채우고 section0.xml을 돌려준다. 남은 자리가 있으면 실패."""
    keys = extract_placeholders(template)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        # 값에 <, &를 쓰면 XML에서 &lt; 등으로 바뀌어 원문 비교가 안 되므로 대괄호를 쓴다
        fill_template(template, {k: f"[{k} 새 내용]" for k in keys}, out)
    unfilled = [w for w in caught if "채워지지 않은" in str(w.message)]
    assert not unfilled, unfilled
    with zipfile.ZipFile(out) as z:
        return z.read("Contents/section0.xml").decode("utf-8")


@pytest.fixture()
def real_samples(tmp_path: Path) -> list[Path]:
    return [
        filled_report(tmp_path / "a.hwpx", "공급망 점검 보고", "추진 현황", "향후 계획"),
        filled_report(tmp_path / "b.hwpx", "품질 개선 보고", "추진 현황", "향후 계획"),
    ]


def test_sample_is_real_format(real_samples):
    with zipfile.ZipFile(real_samples[0]) as z:
        names = z.namelist()
        section = z.read("Contents/section0.xml").decode("utf-8")
    assert "Contents/section0.xml" in names and "Contents/content.hml" not in names
    assert _HP_2011 in section


def test_extract_reads_headings_from_header_char_shapes(real_samples):
    headings = [p.text for p in extract(real_samples[0]) if p.is_heading_candidate]
    assert headings[0] == "공급망 점검 보고"  # 20pt 굵게 (header.xml의 charPr)
    assert any("추진 현황" in h for h in headings)
    assert not any("본문입니다" in h for h in headings)


def test_generate_template_from_real_samples(real_samples, tmp_path):
    from docpilot.template_generator import generate

    template = generate(samples=real_samples, output=tmp_path / "tpl.hwpx")
    keys = extract_placeholders(template)
    assert {"추진 현황", "향후 계획", "결론"} <= set(keys)

    with zipfile.ZipFile(template) as z:
        tpl_section = z.read("Contents/section0.xml").decode("utf-8")
    # 첫 샘플의 내용이 템플릿에 남지 않는다 (같은 스타일의 새 문서)
    assert "본문입니다" not in tpl_section and "공급망 점검 보고" not in tpl_section

    section = fill_all(template, tmp_path / "out.hwpx")
    assert "[추진 현황 새 내용]" in section
