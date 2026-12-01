from __future__ import annotations

from pathlib import Path

from docpilot.exceptions import TemplateError
from docpilot.template_generator.analyzer import (
    AnalysisResult,
    DEFAULT_CONFIDENCE_THRESHOLD,
    analyze,
)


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
    """첫 샘플의 서식(글꼴·문단 서식·쪽 설정)으로 같은 스타일의 새 템플릿을 만든다.

    섹션마다 제목 문단 + {{섹션}} 문단을 넣고, 첫 샘플의 원래 본문은 남기지 않는다
    (rebuild.build_style_template).
    """
    from docpilot.template_generator.rebuild import build_style_template
    return build_style_template(base_hwpx, sections, output)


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
    """첫 샘플 DOCX의 서식으로 같은 스타일의 새 템플릿을 만든다 (HWPX와 같은 방식)."""
    from docpilot.template_generator.rebuild import build_style_template
    return build_style_template(base_docx, sections, output)
