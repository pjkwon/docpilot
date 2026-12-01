"""DOCX용 style/layout 템플릿 빌더 — 방식 설명은 rebuild.py 참고.

새 문단은 원본 문단을 복제해 글자만 바꾼다: 문단 속성(w:pPr — 스타일·정렬·번호)과 첫 글자 run의
글자 서식(w:rPr)이 그대로 따라온다.
"""
from __future__ import annotations

import copy
from pathlib import Path

from docpilot.exceptions import TemplateError
from docpilot.template_generator.docx_extractor import docx_paragraph_info
from docpilot.template_generator.rebuild import (
    Block,
    classify,
    clean_key,
    is_title_key,
    layout_spans,
    pick_body,
    pick_heading,
    unique_key,
)

_W14_NS = "http://schemas.microsoft.com/office/word/2010/wordml"
_OBJECT_XPATH = ".//w:drawing | .//w:pict | .//w:object"


def build_style(base: Path, sections: list[str], output: Path) -> Path:
    from docx.oxml.ns import qn

    doc = _open(base)
    blocks = _blocks(doc)
    title, heads = classify(blocks)
    body_tpl = pick_body(blocks) or pick_heading(heads) or title
    if body_tpl is None:
        raise TemplateError("원본에 글자가 있는 문단이 없어 서식을 가져올 수 없습니다", detail=str(base))
    head_tpl = pick_heading(heads) or body_tpl

    names = list(sections)
    new_paras = []
    if names and is_title_key(names[0]):
        new_paras.append(_make_para((title or head_tpl).el, _ph(names.pop(0))))
    for name in names:
        new_paras.append(_make_para(head_tpl.el, name))
        new_paras.append(_make_para(body_tpl.el, _ph(name)))

    body = doc.element.body
    for b in blocks:
        body.remove(b.el)
    sect = body.find(qn("w:sectPr"))  # 마지막 구역의 쪽 설정 — 문서 전체에 적용된다
    for para in new_paras:
        if sect is not None:
            sect.addprevious(para)
        else:
            body.append(para)

    _save(doc, output)
    return output


def build_layout(base: Path, output: Path) -> list[str]:
    doc = _open(base)
    blocks = _blocks(doc)
    _, heads = classify(blocks)
    if not heads:
        raise TemplateError(
            "원본에서 섹션 제목을 찾지 못해 원본 배치를 유지한 템플릿을 만들 수 없습니다",
            detail=(
                f"{base} — 제목은 14pt 이상 굵은 글씨이거나 제목(Heading) 스타일 문단으로 찾습니다. "
                "reference_mode='style'을 쓰거나 원본에 {{섹션명}}을 직접 넣으세요."
            ),
        )
    fallback = pick_body(blocks) or heads[0]

    body = doc.element.body
    used: set[str] = set()
    keys: list[str] = []
    for head, span in layout_spans(blocks, heads):
        key = unique_key(clean_key(head.info.text), used)
        tpl = next((b for b in span if b.info is not None), fallback)
        span[0].el.addprevious(_make_para(tpl.el, _ph(key)))
        for b in span:
            body.remove(b.el)
        keys.append(key)

    if not keys:
        raise TemplateError(
            "원본의 섹션 제목 아래에 바꿀 본문이 없습니다",
            detail=f"{base} — reference_mode='style'을 쓰거나 원본에 {{{{섹션명}}}}을 직접 넣으세요.",
        )
    _save(doc, output)
    return keys


def _open(base: Path):
    try:
        import docx as python_docx
    except ImportError as e:
        raise TemplateError("python-docx is required: pip install python-docx") from e
    try:
        return python_docx.Document(str(base))
    except Exception as e:
        raise TemplateError("Failed to open base DOCX", detail=str(e)) from e


def _save(doc, output: Path) -> None:
    try:
        doc.save(str(output))
    except Exception as e:
        raise TemplateError("Failed to save DOCX template", detail=str(e)) from e


def _blocks(doc) -> list[Block]:
    """본문 최상위 요소 (마지막 w:sectPr 제외)."""
    from docx.oxml.ns import qn

    paragraphs = {p._p: p for p in doc.paragraphs}
    blocks = []
    for el in doc.element.body.iterchildren():
        if el.tag == qn("w:sectPr"):
            continue
        if el.tag != qn("w:p"):  # 표, 콘텐츠 컨트롤 등
            blocks.append(Block(el=el, has_object=el.tag in (qn("w:tbl"), qn("w:sdt"))))
            continue
        para = paragraphs.get(el)
        info = docx_paragraph_info(para) if para is not None else None
        style = para.style.name if para is not None and para.style is not None else ""
        fmt = (style, info.font_size if info else None, info.bold if info else False)
        blocks.append(Block(
            el=el,
            info=info,
            fmt=fmt,
            body_fmt=fmt + (_ppr_signature(el),),
            has_object=bool(el.xpath(_OBJECT_XPATH)),
            # 구역 나누기 문단 — 앞 구역의 쪽 설정을 갖고 있다
            locked=bool(el.xpath("./w:pPr/w:sectPr")),
        ))
    return blocks


def _ppr_signature(p_el) -> bytes:
    """문단 직접 서식(정렬·들여쓰기·번호 등) 비교용 — w:pPr를 직렬화한 값 (구역 설정 제외)."""
    from lxml import etree
    from docx.oxml.ns import qn

    ppr = p_el.find(qn("w:pPr"))
    if ppr is None:
        return b""
    ppr = copy.deepcopy(ppr)
    for child in ppr.findall(qn("w:sectPr")) + ppr.findall(qn("w:rPr")):
        ppr.remove(child)
    return etree.tostring(ppr)


def _ph(key: str) -> str:
    return f"{{{{{key}}}}}"


def _make_para(tpl_el, text: str):
    """tpl_el의 문단 속성과 첫 글자 run의 글자 서식을 쓰는 글자 하나짜리 문단."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    p = copy.deepcopy(tpl_el)
    for attr in ("paraId", "textId"):  # 문단 고유 ID — 복제본끼리 겹치지 않게 뺀다 (Word가 다시 붙임)
        p.attrib.pop(f"{{{_W14_NS}}}{attr}", None)
    ppr = p.find(qn("w:pPr"))
    if ppr is not None:
        for sect in ppr.findall(qn("w:sectPr")):
            ppr.remove(sect)

    text_run = next(
        (r for r in p.iter(qn("w:r")) if "".join(t.text or "" for t in r.iter(qn("w:t"))).strip()),
        None,
    )
    rpr = text_run.find(qn("w:rPr")) if text_run is not None else None
    rpr = copy.deepcopy(rpr) if rpr is not None else None

    for child in list(p):
        if child.tag != qn("w:pPr"):
            p.remove(child)
    run = OxmlElement("w:r")
    if rpr is not None:
        run.append(rpr)
    t = OxmlElement("w:t")
    t.text = text
    t.set(qn("xml:space"), "preserve")
    run.append(t)
    p.append(run)
    return p
