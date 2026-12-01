from __future__ import annotations

import zipfile
from pathlib import Path

from docpilot.exceptions import TemplateError
from docpilot.template_generator.analyzer import (
    AnalysisResult,
    DEFAULT_CONFIDENCE_THRESHOLD,
    analyze,
)

_CONTENT_PATH = "Contents/content.hml"  # 예전 단일 파일 형식


def generate(
    samples: list[str | Path],
    output: str | Path,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
    use_llm: bool | None = None,
    llm_mapper=None,
) -> Path:
    """
    Generate a template from sample documents.

    Output format is determined by the output file extension (.hwpx or .docx).

    Flow:
      1. Analyze samples for common section structure.
      2. If confidence >= threshold → generate template directly.
      3. If confidence < threshold:
           - use_llm=True  → use LLM to infer sections, then generate
           - use_llm=False → raise TemplateError (caller should add more samples)
           - use_llm=None  → print confidence and raise (interactive use)

    Returns path to the generated template file.
    """
    output = Path(output)

    if output.suffix.lower() == ".docx":
        return _generate_docx(samples, output, confidence_threshold, use_llm, llm_mapper)

    result = analyze(samples, confidence_threshold)

    if result.confidence >= confidence_threshold:
        return _build_template(samples[0], result.common_sections, output)

    # Confidence too low
    msg = (
        f"공통 패턴 신뢰도: {result.confidence:.0%} "
        f"(임계값: {confidence_threshold:.0%}). "
        f"감지된 섹션: {result.common_sections or '없음'}"
    )

    if use_llm is None:
        raise TemplateError(
            msg,
            detail="use_llm=True로 LLM 보조를 활성화하거나 샘플을 추가하세요",
        )

    if not use_llm:
        raise TemplateError(msg, detail="샘플을 추가하거나 임계값을 낮추세요")

    # LLM-assisted mode
    sections = _infer_sections_with_llm(samples, result, llm_mapper)
    return _build_template(samples[0], sections, output)


def _infer_sections_with_llm(
    samples: list[str | Path],
    result: AnalysisResult,
    llm_mapper,
) -> list[str]:
    if llm_mapper is None:
        raise TemplateError(
            "LLM 보조 모드에는 llm_mapper가 필요합니다",
            detail="ClaudeMapper 또는 OpenAIMapper 인스턴스를 전달하세요",
        )

    from docpilot.mapping.base import TemplateSection

    all_headings = []
    for headings in result.per_document_sections.values():
        all_headings.extend(headings)

    content = (
        f"다음은 {result.total_documents}개 문서에서 추출한 제목 후보 목록입니다:\n"
        + "\n".join(f"- {h}" for h in sorted(set(all_headings)))
    )

    mapping = llm_mapper.map(
        content=content,
        sections=[
            TemplateSection(
                name="sections",
                description=(
                    "위 목록에서 문서 템플릿의 공통 섹션으로 적합한 항목을 골라 "
                    "JSON 배열 형태의 문자열로 반환하세요. 예: [\"서론\", \"본론\", \"결론\"]"
                ),
            )
        ],
    )

    import json
    raw = mapping.sections.get("sections", "[]")
    try:
        sections = json.loads(raw)
        if not isinstance(sections, list):
            raise ValueError
        return [str(s) for s in sections]
    except (json.JSONDecodeError, ValueError) as e:
        raise TemplateError("LLM이 유효한 섹션 목록을 반환하지 않았습니다", detail=raw) from e


def _build_template(
    base_hwpx: str | Path,
    sections: list[str],
    output: Path,
) -> Path:
    """
    Copy the first sample HWPX as a structural base, then inject
    {{section_name}} placeholders as new paragraphs at the end of the content
    (the last section file, for multi-section documents).
    """
    try:
        from lxml import etree
    except ImportError as e:
        raise TemplateError("lxml is required: pip install lxml") from e

    import tempfile

    from docpilot.template_generator.extractor import section_names

    base_hwpx = Path(base_hwpx)
    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)

        try:
            with zipfile.ZipFile(base_hwpx, "r") as zf:
                zf.extractall(tmp_path)
                sections_in_zip = section_names(zf)
        except zipfile.BadZipFile as e:
            raise TemplateError("Invalid base HWPX file", detail=str(e)) from e

        content_file = tmp_path / _CONTENT_PATH
        if not content_file.exists() and sections_in_zip:
            content_file = tmp_path / sections_in_zip[-1]  # 문서 끝 = 마지막 구역
        if not content_file.exists():
            raise TemplateError("content.hml or section0.xml not found in base HWPX")

        tree = etree.parse(str(content_file))
        root = tree.getroot()

        _inject_placeholders(root, sections)

        tree.write(
            str(content_file),
            xml_declaration=True,
            encoding="UTF-8",
            pretty_print=False,
        )

        _pack(tmp_path, output)

    return output


def _inject_placeholders(root, sections: list[str]) -> None:
    from docpilot.template_generator.extractor import detect_hp_ns

    hp = detect_hp_ns(root)
    hp_p = f"{{{hp}}}p"

    body = root.find(f".//{{{hp}}}body")
    if body is None:
        body = root.find(f".//{{{hp}}}sec")
    if body is None:
        body = root  # 실제 형식: section*.xml의 루트(hs:sec)가 곧 본문

    style = _body_style(root, hp)
    base_id = _max_para_id(root, hp_p)

    for i, section in enumerate(sections):
        body.append(_new_paragraph(hp, str(base_id + 10000 + i), style, f"{{{{{section}}}}}"))


def _new_paragraph(hp: str, para_id: str, style: dict[str, str], text: str):
    """문단 하나 — <hp:p 속성><hp:run charPrIDRef><hp:t>text</hp:t></hp:run></hp:p>.

    기존 문단을 통째로 복제하지 않는다: 문서 첫 문단의 run에는 쪽 설정(secPr)·단 설정 같은
    컨트롤이 들어 있어서, 복제하면 구역 정의가 중복된다.
    """
    from lxml import etree

    p = etree.Element(f"{{{hp}}}p", nsmap={"hp": hp})
    p.set("id", para_id)
    for attr in ("paraPrIDRef", "styleIDRef"):
        p.set(attr, style.get(attr, "0"))
    p.set("pageBreak", "0")
    p.set("columnBreak", "0")
    p.set("merged", "0")
    run = etree.SubElement(p, f"{{{hp}}}run")
    run.set("charPrIDRef", style.get("charPrIDRef", "0"))
    t = etree.SubElement(run, f"{{{hp}}}t")
    t.text = text
    return p


def _body_style(root, hp: str) -> dict[str, str]:
    """본문 문단 서식 ID — 표 밖 문단 중 글자 수 합계가 가장 많은 (문단·스타일·글자) 서식 조합.

    문단 개수로 세면 "제목 1개 + 본문 1개" 구성에서 제목과 본문이 동점이 되어 제목 서식이
    뽑힐 수 있다. 제목은 짧고 본문은 길므로 글자 수로 센다.
    """
    from collections import Counter

    from docpilot.template_generator.extractor import own_elements

    hp_p, hp_run, hp_t = f"{{{hp}}}p", f"{{{hp}}}run", f"{{{hp}}}t"
    counts: Counter = Counter()
    for para in root.iter(hp_p):
        if _para_in_table(para):
            continue
        text_runs = [
            r for r in own_elements(para, hp_run, hp_p)
            if any((t.text or "").strip() for t in r.findall(hp_t))
        ]
        if not text_runs:
            continue
        chars = sum(len((t.text or "").strip()) for r in text_runs for t in r.findall(hp_t))
        counts[(
            para.get("paraPrIDRef", "0"),
            para.get("styleIDRef", "0"),
            text_runs[0].get("charPrIDRef", "0"),
        )] += chars
    if not counts:
        return {}
    para_pr, style_ref, char_pr = counts.most_common(1)[0][0]
    return {"paraPrIDRef": para_pr, "styleIDRef": style_ref, "charPrIDRef": char_pr}


def _para_in_table(element) -> bool:
    """element가 표 셀 안에 있으면 True를 반환한다."""
    parent = element.getparent()
    while parent is not None:
        if parent.tag.endswith("}tc") or parent.tag.endswith("}subList"):
            return True
        parent = parent.getparent()
    return False


def _max_para_id(root, hp_p: str) -> int:
    """문서 내 최대 문단 id를 반환한다."""
    max_id = 0
    for para in root.iter(hp_p):
        try:
            pid = int(para.get("id", "0"))
            max_id = max(max_id, pid)
        except ValueError:
            pass
    return max_id


def _pack(src: Path, output: Path) -> None:
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
        mimetype = src / "mimetype"
        if mimetype.exists():
            zf.write(mimetype, "mimetype", compress_type=zipfile.ZIP_STORED)
        for file in sorted(src.rglob("*")):
            if not file.is_file() or file.name == "mimetype":
                continue
            zf.write(file, file.relative_to(src))


# ---------------------------------------------------------------------------
# DOCX template generation
# ---------------------------------------------------------------------------

def _generate_docx(
    samples: list[str | Path],
    output: Path,
    confidence_threshold: float,
    use_llm: bool | None,
    llm_mapper,
) -> Path:
    from docpilot.template_generator.docx_extractor import extract_docx

    result = analyze(samples, confidence_threshold, extractor=extract_docx)

    if result.confidence >= confidence_threshold:
        return _build_docx_template(samples[0], result.common_sections, output)

    msg = (
        f"공통 패턴 신뢰도: {result.confidence:.0%} "
        f"(임계값: {confidence_threshold:.0%}). "
        f"감지된 섹션: {result.common_sections or '없음'}"
    )

    if use_llm is None:
        raise TemplateError(
            msg,
            detail="use_llm=True로 LLM 보조를 활성화하거나 샘플을 추가하세요",
        )
    if not use_llm:
        raise TemplateError(msg, detail="샘플을 추가하거나 임계값을 낮추세요")

    sections = _infer_sections_with_llm(samples, result, llm_mapper)
    return _build_docx_template(samples[0], sections, output)


def _build_docx_template(
    base_docx: str | Path,
    sections: list[str],
    output: Path,
) -> Path:
    """Copy the first sample DOCX as a structural base, then append
    {{section_name}} placeholder paragraphs at the end."""
    try:
        import docx as python_docx
    except ImportError as e:
        raise TemplateError("python-docx is required: pip install python-docx") from e

    base_docx = Path(base_docx)
    output.parent.mkdir(parents=True, exist_ok=True)

    try:
        doc = python_docx.Document(str(base_docx))
    except Exception as e:
        raise TemplateError("Failed to open base DOCX", detail=str(e)) from e

    # Find a non-heading body paragraph to use as style template
    body_style = None
    for para in doc.paragraphs:
        if para.text.strip() and not (para.style and para.style.name.startswith("Heading")):
            body_style = para.style
            break

    for section in sections:
        new_para = doc.add_paragraph(f"{{{{{section}}}}}")
        if body_style is not None:
            try:
                new_para.style = body_style
            except Exception:
                pass

    try:
        doc.save(str(output))
    except Exception as e:
        raise TemplateError("Failed to save DOCX template", detail=str(e)) from e

    return output
