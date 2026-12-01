"""실제 한글 HWPX 형식(Contents/section0.xml + header.xml, hwpml/2011 네임스페이스)에서의
템플릿 자동 생성·Reference Mode.

다른 템플릿 생성 테스트는 예전 단일 파일 형식(content.hml, 2012 네임스페이스) 가짜 파일만 써서,
실제 한글 파일에서 "content.hml not found"·문단 0개로 실패하던 것을 잡지 못했다. 여기서는 내장
report 템플릿(실제 형식)을 채워 만든 문서를 샘플로 쓴다.
"""
from __future__ import annotations

import warnings
import zipfile
from pathlib import Path

import pytest

from docpilot import extract_placeholders, fill_template
from docpilot.template_generator.extractor import extract

_HP_2011 = "http://www.hancom.co.kr/hwpml/2011/paragraph"


def _filled_report(path: Path, title: str, sec1: str, sec2: str) -> Path:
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


@pytest.fixture()
def real_samples(tmp_path: Path) -> list[Path]:
    return [
        _filled_report(tmp_path / "a.hwpx", "공급망 점검 보고", "추진 현황", "향후 계획"),
        _filled_report(tmp_path / "b.hwpx", "품질 개선 보고", "추진 현황", "향후 계획"),
    ]


def _fill_all(template: Path, out: Path) -> str:
    keys = extract_placeholders(template)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        # 값에 <, &를 쓰면 XML에서 &lt; 등으로 바뀌어 원문 비교가 안 되므로 대괄호를 쓴다
        fill_template(template, {k: f"[{k} 새 내용]" for k in keys}, out)
    unfilled = [w for w in caught if "채워지지 않은" in str(w.message)]
    assert not unfilled, unfilled
    with zipfile.ZipFile(out) as z:
        return z.read("Contents/section0.xml").decode("utf-8")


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

    section = _fill_all(template, tmp_path / "out.hwpx")
    assert "[추진 현황 새 내용]" in section


def test_reference_mode_template_on_real_document(real_samples, tmp_path):
    """플레이스홀더 없는 실제 문서 → (LLM이 추론했다고 가정한) 섹션 자리를 넣은 템플릿 → 채우기."""
    from docpilot.template_generator.generator import _build_template

    template = _build_template(real_samples[0], ["검토 배경", "검토 결과"], tmp_path / "ref.hwpx")
    assert extract_placeholders(template) == ["검토 배경", "검토 결과"]

    section = _fill_all(template, tmp_path / "out.hwpx")
    assert "[검토 배경 새 내용]" in section and "{{검토 배경}}" not in section


def test_injected_paragraph_uses_body_style_without_page_controls(real_samples, tmp_path):
    from lxml import etree

    from docpilot.template_generator.generator import _build_template

    template = _build_template(real_samples[0], ["검토 배경"], tmp_path / "ref.hwpx")
    with zipfile.ZipFile(template) as z:
        root = etree.fromstring(z.read("Contents/section0.xml"))
    hp = f"{{{_HP_2011}}}"
    para = next(p for p in root.iter(f"{hp}p") if "{{검토 배경}}" in "".join(p.itertext()))

    run = para.find(f"{hp}run")
    assert run is not None and run.find(f"{hp}t").text == "{{검토 배경}}"  # p > run > t 구조
    assert para.find(f".//{hp}secPr") is None  # 첫 문단의 쪽 설정을 복제하지 않음
    body = next(p for p in root.iter(f"{hp}p") if "본문입니다" in "".join(p.itertext()))
    assert para.get("paraPrIDRef") == body.get("paraPrIDRef")
    assert run.get("charPrIDRef") == body.find(f"{hp}run").get("charPrIDRef")
