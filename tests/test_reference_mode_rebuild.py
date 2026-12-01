"""플레이스홀더 없는 원본 → 템플릿 (template_generator/rebuild*.py) 와 Reference Mode의 reference_mode 옵션.

style  — 같은 스타일의 새 문서: 원본 본문은 남지 않고, 섹션마다 제목(원본 제목 서식) + 자리(원본 본문 서식)
layout — 원본 배치 유지: 문서 제목·섹션 제목은 그대로, 제목 아래 본문(표 포함)만 {{제목}} 자리로
"""
from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from lxml import etree

from docpilot import extract_placeholders
from docpilot.exceptions import DocPilotError, TemplateError
from docpilot.template_generator.rebuild import build_layout_template, build_style_template
from tests.mocks.llm_mock import MockMapper
from tests.test_template_generator_real import fill_all, filled_report

_HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"


@pytest.fixture()
def report_doc(tmp_path: Path) -> Path:
    """제목(20pt 굵게) · 작성일/작성자(가운데) · "1. 추진 현황"/"2. 향후 계획"/"3. 결론"(14pt 굵게) + 본문."""
    return filled_report(tmp_path / "ref.hwpx", "공급망 점검 보고", "추진 현황", "향후 계획")


def _section_root(path: Path, name: str = "Contents/section0.xml"):
    with zipfile.ZipFile(path) as z:
        return etree.fromstring(z.read(name))


def _text(p) -> str:
    return "".join(t.text or "" for t in p.iter(f"{_HP}t"))


def _para(root, contains: str):
    return next(p for p in root.iter(f"{_HP}p") if contains in _text(p))


def _fmt(p) -> tuple:
    """(문단 서식, 스타일, 첫 글자 run의 글자 서식)."""
    run = next(r for r in p.findall(f"{_HP}run") if _text(r).strip())
    return p.get("paraPrIDRef"), p.get("styleIDRef"), run.get("charPrIDRef")


# ---------------------------------------------------------------------------
# HWPX — style
# ---------------------------------------------------------------------------

class TestHwpxStyle:
    def test_new_body_in_original_formats(self, report_doc, tmp_path):
        out = build_style_template(report_doc, ["검토 배경", "검토 결과"], tmp_path / "tpl.hwpx")
        assert extract_placeholders(out) == ["검토 배경", "검토 결과"]

        src, root = _section_root(report_doc), _section_root(out)
        text = _text(root)
        for old in ("공급망 점검 보고", "품질팀", "본문입니다", "1. 추진 현황"):
            assert old not in text  # 원본 내용은 남지 않음

        heading, body = _para(root, "검토 배경"), _para(root, "{{검토 배경}}")
        assert _text(heading) == "검토 배경"
        assert _fmt(heading) == _fmt(_para(src, "1. 추진 현황"))  # 원본 섹션 제목 서식
        assert _fmt(body) == _fmt(_para(src, "추진 현황 본문입니다"))  # 원본 본문 서식 (가운데 작성일 줄 아님)
        assert len(root.findall(f".//{_HP}secPr")) == 1  # 쪽 설정은 하나만 유지
        assert body.find(f"{_HP}run/{_HP}t") is not None  # p > run > t

    def test_title_key_goes_to_title_format(self, report_doc, tmp_path):
        out = build_style_template(report_doc, ["보고서 제목", "검토 배경"], tmp_path / "tpl.hwpx")
        root, src = _section_root(out), _section_root(report_doc)
        title = _para(root, "{{보고서 제목}}")
        assert _fmt(title) == _fmt(_para(src, "공급망 점검 보고"))
        assert not any(_text(p) == "보고서 제목" for p in root.iter(f"{_HP}p"))  # 제목 섹션엔 소제목 없음

    def test_fills_without_leftovers(self, report_doc, tmp_path):
        out = build_style_template(report_doc, ["검토 배경", "검토 결과"], tmp_path / "tpl.hwpx")
        section = fill_all(out, tmp_path / "filled.hwpx")
        assert "[검토 배경 새 내용]" in section

    def test_extra_section_files_are_dropped(self, report_doc, tmp_path):
        two = _with_second_section(report_doc, tmp_path / "two.hwpx")
        out = build_style_template(two, ["검토 배경"], tmp_path / "tpl.hwpx")
        with zipfile.ZipFile(out) as z:
            assert "Contents/section1.xml" not in z.namelist()
            hpf = z.read("Contents/content.hpf").decode("utf-8")
            header = z.read("Contents/header.xml").decode("utf-8")
        assert "section1" not in hpf and "section0" in hpf
        assert 'secCnt="1"' in header
        assert extract_placeholders(out) == ["검토 배경"]


def test_multiline_fill_in_first_paragraph_keeps_one_page_setup(report_doc, tmp_path):
    """쪽 설정(secPr)이 있는 첫 문단의 자리를 여러 줄로 채우면 줄마다 문단이 복제되는데,
    쪽 설정은 첫 문단에만 남아야 한다 (예전엔 줄 수만큼 중복). style 모드는 문서 제목 자리를
    이 문단에 넣으므로 제목이 여러 줄이면 이 경우가 된다."""
    from docpilot import fill_template

    with zipfile.ZipFile(report_doc) as z:
        files = {n: z.read(n) for n in z.namelist()}
    root = etree.fromstring(files["Contents/section0.xml"])
    first = next(p for p in root.iter(f"{_HP}p") if p.find(f".//{_HP}secPr") is not None)
    run = etree.SubElement(first, f"{_HP}run", charPrIDRef="0")
    etree.SubElement(run, f"{_HP}t").text = "{{제목줄}}"
    files["Contents/section0.xml"] = etree.tostring(root, xml_declaration=True, encoding="UTF-8")
    tpl = tmp_path / "first_para.hwpx"
    with zipfile.ZipFile(tpl, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", files.pop("mimetype"), compress_type=zipfile.ZIP_STORED)
        for n, data in files.items():
            z.writestr(n, data)

    out = fill_template(tpl, {"제목줄": "첫 줄\n둘째 줄\n셋째 줄"}, tmp_path / "out.hwpx")
    filled = _section_root(out)
    assert len(filled.findall(f".//{_HP}secPr")) == 1
    assert "셋째 줄" in _text(filled)


def _with_second_section(src: Path, dest: Path) -> Path:
    """src의 section0을 section1로 복제해 2구역 문서를 만든다 (content.hpf·secCnt 포함)."""
    with zipfile.ZipFile(src) as z:
        files = {n: z.read(n) for n in z.namelist()}
    hpf = etree.fromstring(files["Contents/content.hpf"])
    for el in list(hpf.iter()):
        if el.get("href") == "Contents/section0.xml" or el.get("idref") == "section0":
            dup = etree.fromstring(etree.tostring(el))
            for attr in ("id", "idref"):
                if dup.get(attr) == "section0":
                    dup.set(attr, "section1")
            if dup.get("href"):
                dup.set("href", "Contents/section1.xml")
            el.addnext(dup)
    files["Contents/content.hpf"] = etree.tostring(hpf, xml_declaration=True, encoding="UTF-8")
    files["Contents/section1.xml"] = files["Contents/section0.xml"]
    files["Contents/header.xml"] = files["Contents/header.xml"].replace(b'secCnt="1"', b'secCnt="2"')
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", files.pop("mimetype"), compress_type=zipfile.ZIP_STORED)
        for n, data in files.items():
            z.writestr(n, data)
    return dest


# ---------------------------------------------------------------------------
# HWPX — layout
# ---------------------------------------------------------------------------

class TestHwpxLayout:
    def test_keeps_headings_replaces_bodies(self, report_doc, tmp_path):
        out = tmp_path / "tpl.hwpx"
        keys = build_layout_template(report_doc, out)
        assert keys == ["1. 추진 현황", "2. 향후 계획", "3. 결론"]
        assert extract_placeholders(out) == keys

        src, root = _section_root(report_doc), _section_root(out)
        text = _text(root)
        for kept in ("공급망 점검 보고", "2026년 11월 30일", "품질팀", "1. 추진 현황", "3. 결론"):
            assert kept in text  # 문서 제목·작성일·섹션 제목은 그대로
        assert "본문입니다" not in text and "개선 추세" not in text  # 본문은 바뀜
        assert _fmt(_para(root, "{{1. 추진 현황}}")) == _fmt(_para(src, "추진 현황 본문입니다"))

    def test_fills_without_leftovers(self, report_doc, tmp_path):
        out = tmp_path / "tpl.hwpx"
        build_layout_template(report_doc, out)
        section = fill_all(out, tmp_path / "filled.hwpx")
        assert "[2. 향후 계획 새 내용]" in section

    def test_no_headings_raises(self, make_hwpx, tmp_path):
        plain = make_hwpx("plain.hwpx", content_xml=(
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<hml xmlns:hp="http://www.hancom.co.kr/hwpml/2012/paragraph"><hp:body><hp:sec>'
            "<hp:p><hp:t>제목 없는 글</hp:t></hp:p><hp:p><hp:t>본문만 있다</hp:t></hp:p>"
            "</hp:sec></hp:body></hml>"
        ).encode("utf-8"))
        with pytest.raises(TemplateError, match="섹션 제목을 찾지 못해"):
            build_layout_template(plain, tmp_path / "tpl.hwpx")


# ---------------------------------------------------------------------------
# DOCX
# ---------------------------------------------------------------------------

@pytest.fixture()
def docx_doc(tmp_path: Path) -> Path:
    import docx

    d = docx.Document()
    d.add_heading("공급망 점검 보고", level=0)  # Title 스타일 — 한 번만
    d.add_paragraph("작성일: 2026년 11월 30일")
    d.add_heading("1. 개요", level=1)
    d.add_paragraph("개요 본문입니다. 꽤 긴 본문 문장으로 본문 서식을 정한다.")
    d.add_table(rows=1, cols=2).cell(0, 0).text = "옛 표"
    d.add_heading("2. 결론", level=1)
    d.add_paragraph("결론 본문입니다.")
    path = tmp_path / "ref.docx"
    d.save(str(path))
    return path


class TestDocx:
    def test_style(self, docx_doc, tmp_path):
        import docx

        out = build_style_template(docx_doc, ["보고서 제목", "검토 배경"], tmp_path / "tpl.docx")
        d = docx.Document(str(out))
        paras = [(p.style.name, p.text) for p in d.paragraphs]
        assert paras == [
            ("Title", "{{보고서 제목}}"),
            ("Heading 1", "검토 배경"),
            ("Normal", "{{검토 배경}}"),
        ]
        assert not d.tables

    def test_layout(self, docx_doc, tmp_path):
        import docx

        out = tmp_path / "tpl.docx"
        assert build_layout_template(docx_doc, out) == ["1. 개요", "2. 결론"]
        d = docx.Document(str(out))
        assert [p.text for p in d.paragraphs] == [
            "공급망 점검 보고", "작성일: 2026년 11월 30일",
            "1. 개요", "{{1. 개요}}", "2. 결론", "{{2. 결론}}",
        ]
        assert not d.tables  # 본문 속 옛 표는 본문과 함께 바뀜
        assert extract_placeholders(out) == ["1. 개요", "2. 결론"]


# ---------------------------------------------------------------------------
# generate_from_content(reference_mode=...)
# ---------------------------------------------------------------------------

class _InferringMapper(MockMapper):
    """구조 추론 요청("sections" 단일 섹션)에는 섹션 이름 JSON을 돌려준다."""

    def map(self, content, sections, instructions=None):
        if len(sections) == 1 and sections[0].name == "sections":
            self.calls.append((content, sections))
            from docpilot.mapping.base import MappingResult
            return MappingResult(
                sections={"sections": '["검토 배경", "검토 결과"]'},
                model=self.model, input_tokens=1, output_tokens=1, elapsed_seconds=0.0,
            )
        return super().map(content, sections, instructions)


@pytest.fixture()
def inferring_pilot(pilot):
    pilot._mapper = _InferringMapper()
    return pilot


class TestReferenceModeOption:
    def test_style_is_default_and_infers_sections(self, inferring_pilot, report_doc, tmp_path):
        out = tmp_path / "out.hwpx"
        inferring_pilot.generate_from_content(content="새 내용", template=str(report_doc), output=str(out))
        calls = inferring_pilot._mapper.calls
        assert len(calls) == 2  # 구조 추론 + 내용 채우기
        assert [s.name for s in calls[1][1]] == ["검토 배경", "검토 결과"]
        text = _text(_section_root(out))
        assert "[검토 배경 내용]" in text and "본문입니다" not in text

    def test_layout_uses_headings_without_inference_call(self, inferring_pilot, report_doc, tmp_path):
        out = tmp_path / "out.hwpx"
        inferring_pilot.generate_from_content(
            content="새 내용", template=str(report_doc), output=str(out), reference_mode="layout",
        )
        calls = inferring_pilot._mapper.calls
        assert len(calls) == 1  # 내용 채우기만
        assert [s.name for s in calls[0][1]] == ["1. 추진 현황", "2. 향후 계획", "3. 결론"]
        text = _text(_section_root(out))
        assert "공급망 점검 보고" in text and "[3. 결론 내용]" in text and "본문입니다" not in text

    def test_text_reference_uses_report_formats_without_its_placeholders(self, inferring_pilot, tmp_path):
        ref = tmp_path / "ref.txt"
        ref.write_text("검토 배경\n배경 설명\n검토 결과\n결과 설명", encoding="utf-8")
        out = tmp_path / "out.hwpx"
        inferring_pilot.generate_from_content(content="새 내용", template=str(ref), output=str(out))
        assert extract_placeholders(out) == []  # 예전엔 report의 {{보고서 제목}} 등 10개가 남았음
        assert "[검토 결과 내용]" in _text(_section_root(out))

    def test_layout_on_text_reference_raises(self, inferring_pilot, tmp_path):
        ref = tmp_path / "ref.txt"
        ref.write_text("아무 내용", encoding="utf-8")
        with pytest.raises(DocPilotError, match="layout"):
            inferring_pilot.generate_from_content(
                content="x", template=str(ref), output=str(tmp_path / "o.hwpx"), reference_mode="layout",
            )

    def test_unknown_mode_raises(self, inferring_pilot, report_doc, tmp_path):
        with pytest.raises(DocPilotError, match="reference_mode"):
            inferring_pilot.generate_from_content(
                content="x", template=str(report_doc), output=str(tmp_path / "o.hwpx"), reference_mode="keep",
            )
