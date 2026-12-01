"""HWPX 문단 정보 추출 — 템플릿 자동 생성(analyzer)의 제목 후보 감지용.

두 형식을 읽는다:
  - 실제 한글 HWPX: Contents/section0.xml, section1.xml … + Contents/header.xml. 문단 네임스페이스는
    문서마다 다르고(한글은 hwpml/2011/paragraph), 글자 크기·굵기는 run의 charPrIDRef가 가리키는
    header.xml의 charPr에 있다.
  - 예전 단일 파일 형식: Contents/content.hml, 서식이 문단 안(hp:rPr/hp:sz, hp:b)에 직접 있음.
"""
from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

from docpilot.exceptions import TemplateError

_HH_NS = "http://www.hancom.co.kr/hwpml/2011/head"
_SECTION_RE = re.compile(r"^Contents/section(\d+)\.xml$")
_HEADER_PATH = "Contents/header.xml"

# HWPX font size is stored in 1/100 pt units; 1800 = 18pt (typical heading)
_HEADING_FONT_SIZE_THRESHOLD = 1400  # 14pt and above
# 스타일 이름에 이 단어가 있으면 제목 — "개요 1"~"개요 7"은 한글의 기본 제목(개요) 스타일
_HEADING_STYLE_KEYWORDS = ("head", "title", "제목", "개요")


@dataclass
class ParagraphInfo:
    text: str
    style_id: str | None = None
    font_size: int | None = None  # in 1/100 pt units
    bold: bool = False
    indent_level: int = 0

    @property
    def is_heading_candidate(self) -> bool:
        if self.bold and self.font_size and self.font_size >= _HEADING_FONT_SIZE_THRESHOLD:
            return True
        if self.style_id and any(
            kw in self.style_id.lower() for kw in _HEADING_STYLE_KEYWORDS
        ):
            return True
        return False


def extract(hwpx_path: str | Path) -> list[ParagraphInfo]:
    """Extract paragraph info from a single HWPX file."""
    hwpx_path = Path(hwpx_path)

    if not hwpx_path.exists():
        raise TemplateError("File not found", detail=str(hwpx_path))

    try:
        from lxml import etree
    except ImportError as e:
        raise TemplateError("lxml is required: pip install lxml") from e

    try:
        with zipfile.ZipFile(hwpx_path, "r") as zf:
            content_xmls = _find_contents(zf)
            header_xml = zf.read(_HEADER_PATH) if _HEADER_PATH in zf.namelist() else None
            roots = [etree.fromstring(x) for x in content_xmls]
            header_root = etree.fromstring(header_xml) if header_xml else None
    except zipfile.BadZipFile as e:
        raise TemplateError("Invalid HWPX file", detail=str(e)) from e
    except TemplateError:
        raise
    except Exception as e:
        raise TemplateError("Failed to parse HWPX XML", detail=str(e)) from e

    char_shapes, style_names = _parse_header(header_root)
    results: list[ParagraphInfo] = []
    for root in roots:
        results.extend(_parse_paragraphs(root, char_shapes, style_names))
    return results


def section_names(zf: zipfile.ZipFile) -> list[str]:
    """Contents/section0.xml, section1.xml … — 번호 순서대로."""
    found = [(int(m.group(1)), n) for n in zf.namelist() if (m := _SECTION_RE.match(n))]
    return [n for _, n in sorted(found)]


def _find_contents(zf: zipfile.ZipFile) -> list[bytes]:
    sections = section_names(zf)
    if sections:
        return [zf.read(n) for n in sections]
    legacy = [n for n in zf.namelist() if n.endswith("content.hml")]
    if legacy:
        return [zf.read(legacy[0])]
    raise TemplateError("HWPX 안에 본문(Contents/section0.xml 또는 content.hml)이 없습니다")


def detect_hp_ns(root) -> str:
    """문서가 쓰는 문단(hp) 네임스페이스 — 한글 버전에 따라 2011/2012가 다르다."""
    from docpilot.builder.hwpx_analyzer import _detect_hp_ns
    return _detect_hp_ns(root)


def _parse_header(header_root) -> tuple[dict[str, dict], dict[str, str]]:
    """header.xml → (charPr id → {height, bold, ...}, style id → 스타일 이름)."""
    if header_root is None:
        return {}, {}
    from docpilot.builder.hwpx_analyzer import _parse_char_shapes
    style_names = {
        el.get("id"): el.get("name", "")
        for el in header_root.iter(f"{{{_HH_NS}}}style")
        if el.get("id") is not None
    }
    return _parse_char_shapes(header_root), style_names


def own_elements(para, tag: str, hp_p: str) -> list:
    """para 안의 tag 요소 중 이 문단에 직접 속한 것만 — 표 셀 안의 중첩 문단 것은 제외."""
    result = []
    for el in para.iter(tag):
        owner = el.getparent()
        while owner is not None and owner.tag != hp_p:
            owner = owner.getparent()
        if owner is para:
            result.append(el)
    return result


def read_header_maps(zf: zipfile.ZipFile) -> tuple[dict[str, dict], dict[str, str]]:
    """zip 안의 header.xml → (charPr id → {height, bold, ...}, style id → 스타일 이름). 없으면 빈 dict."""
    if _HEADER_PATH not in zf.namelist():
        return {}, {}
    from lxml import etree
    return _parse_header(etree.fromstring(zf.read(_HEADER_PATH)))


def first_text_run(para, hp: str):
    """이 문단에 직접 속한 run 중 글자가 있는 첫 run (없으면 None)."""
    hp_p, hp_run = f"{{{hp}}}p", f"{{{hp}}}run"
    for run in own_elements(para, hp_run, hp_p):
        if "".join(run.itertext()).strip():
            return run
    return None


def paragraph_info(
    para,
    hp: str,
    char_shapes: dict[str, dict] | None = None,
    style_names: dict[str, str] | None = None,
) -> ParagraphInfo | None:
    """문단 하나의 글자·서식 정보. 이 문단에 직접 속한 글자가 없으면 None."""
    char_shapes = char_shapes or {}
    style_names = style_names or {}

    hp_p = f"{{{hp}}}p"
    hp_t = f"{{{hp}}}t"
    hp_pPr = f"{{{hp}}}pPr"
    hp_pStyle = f"{{{hp}}}pStyle"
    hp_rPr = f"{{{hp}}}rPr"
    hp_sz = f"{{{hp}}}sz"
    hp_b = f"{{{hp}}}b"
    hp_ind = f"{{{hp}}}ind"

    text = "".join("".join(el.itertext()) for el in own_elements(para, hp_t, hp_p)).strip()
    if not text:
        return None

    style_id: str | None = None
    font_size: int | None = None
    bold = False
    indent_level = 0

    # 실제 형식: 서식은 header.xml에 있고 문단·run은 ID로 참조한다
    style_ref = para.get("styleIDRef")
    if style_ref is not None and style_names.get(style_ref):
        style_id = style_names[style_ref]
    run = first_text_run(para, hp)
    shape = char_shapes.get(run.get("charPrIDRef", "")) if run is not None else None
    if shape is not None:
        if shape.get("height"):
            try:
                font_size = int(shape["height"])
            except ValueError:
                pass
        bold = bool(shape.get("bold"))

    # 예전 형식: 서식이 문단 안에 직접 있다
    pPr = para.find(f".//{hp_pPr}")
    if pPr is not None:
        pStyle = pPr.find(hp_pStyle)
        if pStyle is not None:
            style_id = pStyle.get("val") or pStyle.get(f"{{{hp}}}val") or style_id

        ind = pPr.find(hp_ind)
        if ind is not None:
            left = ind.get("left") or ind.get(f"{{{hp}}}left") or "0"
            try:
                indent_level = int(left) // 720  # 720 = one indent level in HWPX
            except ValueError:
                pass

    rPr = para.find(f".//{hp_rPr}")
    if rPr is not None:
        sz = rPr.find(hp_sz)
        if sz is not None:
            val = sz.get("val") or sz.get(f"{{{hp}}}val")
            if val:
                try:
                    font_size = int(val)
                except ValueError:
                    pass

        b = rPr.find(hp_b)
        if b is not None:
            bold = b.get("val", "true").lower() != "false"

    return ParagraphInfo(
        text=text,
        style_id=style_id,
        font_size=font_size,
        bold=bold,
        indent_level=indent_level,
    )


def _parse_paragraphs(
    root,
    char_shapes: dict[str, dict] | None = None,
    style_names: dict[str, str] | None = None,
) -> list[ParagraphInfo]:
    hp = detect_hp_ns(root)
    results: list[ParagraphInfo] = []
    for para in root.iter(f"{{{hp}}}p"):
        info = paragraph_info(para, hp, char_shapes, style_names)
        if info is not None:
            results.append(info)
    return results
