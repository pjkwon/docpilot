"""HWPX용 style/layout 템플릿 빌더 — 방식 설명은 rebuild.py 참고.

실제 한글 형식(Contents/section*.xml, 서식은 header.xml의 ID 참조)과 예전 단일 파일 형식
(Contents/content.hml, 서식이 문단 안에 직접)을 둘 다 다룬다. 새 문단은 원본 문단을 복제해
글자만 바꾸므로 두 형식 모두 원본 서식(문단·스타일·글자 ID 또는 pPr)이 그대로 따라온다.
"""
from __future__ import annotations

import copy
import re
import tempfile
import zipfile
from pathlib import Path

from docpilot.builder.hwpx_builder import is_page_control
from docpilot.exceptions import TemplateError
from docpilot.template_generator.extractor import (
    detect_hp_ns,
    first_text_run,
    own_elements,
    paragraph_info,
    read_header_maps,
    section_names,
)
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

_LEGACY_CONTENT = "Contents/content.hml"
_HPF_PATH = "Contents/content.hpf"
_HEADER_PATH = "Contents/header.xml"
_RUN_TEXT_CHILDREN = {"t", "secPr", "ctrl"}  # 이것 외의 run 자식은 표·그림 등 객체


class _Part:
    """구역 파일 하나 — 파싱한 트리, 본문 컨테이너, 최상위 블록."""

    def __init__(self, path: Path, name: str, tree, hp: str, container, blocks: list[Block]):
        self.path, self.name, self.tree, self.hp = path, name, tree, hp
        self.container, self.blocks = container, blocks

    def write(self) -> None:
        self.tree.write(str(self.path), xml_declaration=True, encoding="UTF-8", pretty_print=False)


def build_style(base: Path, sections: list[str], output: Path) -> Path:
    with tempfile.TemporaryDirectory() as tmp:
        root_dir = Path(tmp)
        parts = _load(base, root_dir)
        all_blocks = [b for p in parts for b in p.blocks]
        title, heads = classify(all_blocks)
        body_tpl = pick_body(all_blocks) or pick_heading(heads) or title
        if body_tpl is None:
            raise TemplateError("원본에 글자가 있는 문단이 없어 서식을 가져올 수 없습니다", detail=str(base))
        head_tpl = pick_heading(heads) or body_tpl

        first = parts[0]
        hp = first.hp
        next_id = _max_para_id(first) + 1

        names = list(sections)
        title_key = names.pop(0) if names and is_title_key(names[0]) else None
        title_in_place = (
            title_key is not None and title is not None and title.locked
            and any(b is title for b in first.blocks)
        )

        # 원본 블록을 지우기 전에 복제본을 만든다 (템플릿 문단이 쪽 설정 문단일 수도 있음)
        new_paras = []
        if title_key is not None and not title_in_place:
            new_paras.append(_make_para((title or head_tpl).el, _ph(title_key), hp, next_id))
            next_id += 1
        for name in names:
            new_paras.append(_make_para(head_tpl.el, name, hp, next_id))
            new_paras.append(_make_para(body_tpl.el, _ph(name), hp, next_id + 1))
            next_id += 2

        # 첫 구역: 쪽 설정 문단만 (글자 없이) 남기고 비운다. 나머지 구역은 패키지에서 뺀다.
        for b in first.blocks:
            if b.locked:
                _strip_locked(b.el, hp, _ph(title_key) if title_in_place and b is title else None)
            else:
                first.container.remove(b.el)
        for para in new_paras:
            first.container.append(para)
        first.write()
        _drop_parts(root_dir, [p.name for p in parts[1:]])

        _pack(root_dir, output)
    return output


def build_layout(base: Path, output: Path) -> list[str]:
    with tempfile.TemporaryDirectory() as tmp:
        root_dir = Path(tmp)
        parts = _load(base, root_dir)
        all_blocks = [b for p in parts for b in p.blocks]
        _, heads = classify(all_blocks)
        if not heads:
            raise TemplateError(
                "원본에서 섹션 제목을 찾지 못해 원본 배치를 유지한 템플릿을 만들 수 없습니다",
                detail=(
                    f"{base} — 제목은 14pt 이상 굵은 글씨이거나 스타일 이름에 '제목'·'개요'가 있는 문단으로 "
                    "찾습니다. reference_mode='style'을 쓰거나 원본에 {{섹션명}}을 직접 넣으세요."
                ),
            )
        fallback = pick_body(all_blocks) or heads[0]

        used: set[str] = set()
        keys: list[str] = []
        for part in parts:
            spans = layout_spans(part.blocks, heads)
            if not spans:
                continue
            next_id = _max_para_id(part) + 1
            for head, span in spans:
                key = unique_key(clean_key(head.info.text), used)
                tpl = next((b for b in span if b.info is not None), fallback)
                new_p = _make_para(tpl.el, _ph(key), part.hp, next_id)
                next_id += 1
                span[0].el.addprevious(new_p)
                for b in span:
                    part.container.remove(b.el)
                keys.append(key)
            part.write()

        if not keys:
            raise TemplateError(
                "원본의 섹션 제목 아래에 바꿀 본문이 없습니다",
                detail=f"{base} — reference_mode='style'을 쓰거나 원본에 {{{{섹션명}}}}을 직접 넣으세요.",
            )
        _pack(root_dir, output)
    return keys


# ---------------------------------------------------------------------------
# 읽기
# ---------------------------------------------------------------------------

def _load(base: Path, root_dir: Path) -> list[_Part]:
    try:
        from lxml import etree
    except ImportError as e:
        raise TemplateError("lxml is required: pip install lxml") from e

    try:
        with zipfile.ZipFile(base, "r") as zf:
            zf.extractall(root_dir)
            names = section_names(zf) or ([_LEGACY_CONTENT] if _LEGACY_CONTENT in zf.namelist() else [])
            char_shapes, style_names = read_header_maps(zf)
    except zipfile.BadZipFile as e:
        raise TemplateError("Invalid HWPX file", detail=str(e)) from e
    if not names:
        raise TemplateError("HWPX 안에 본문(Contents/section0.xml 또는 content.hml)이 없습니다", detail=str(base))

    parts = []
    for name in names:
        path = root_dir / name
        tree = etree.parse(str(path))
        root = tree.getroot()
        hp = detect_hp_ns(root)
        container = _container(root, hp)
        blocks = [
            _block(el, hp, char_shapes, style_names)
            for el in container
            if el.tag == f"{{{hp}}}p"
        ]
        parts.append(_Part(path, name, tree, hp, container, blocks))
    return parts


def _container(root, hp: str):
    """최상위 문단을 담은 요소 — 실제 형식은 루트(hs:sec), 예전 형식은 hp:body/hp:sec."""
    for tag in ("sec", "body"):
        found = root.find(f".//{{{hp}}}{tag}")
        if found is not None:
            return found
    return root


def _block(el, hp: str, char_shapes: dict, style_names: dict) -> Block:
    from lxml import etree

    info = paragraph_info(el, hp, char_shapes, style_names)
    run = first_text_run(el, hp)
    fmt = (
        el.get("styleIDRef"),
        run.get("charPrIDRef") if run is not None else None,
        info.font_size if info else None,
        info.bold if info else False,
        info.style_id if info else None,
    )
    # 쪽·단·머리말 설정이 든 문단은 지우지 않는다 (locked)
    locked = has_object = False
    for r in own_elements(el, f"{{{hp}}}run", f"{{{hp}}}p"):
        for child in r:
            if is_page_control(child):
                locked = True
            elif etree.QName(child).localname not in _RUN_TEXT_CHILDREN:
                has_object = True  # 표·그림·도형·수식 등
    return Block(
        el=el, info=info, fmt=fmt, body_fmt=fmt + (el.get("paraPrIDRef"),),
        has_object=has_object, locked=locked,
    )


def _max_para_id(part: _Part) -> int:
    max_id = 0
    for para in part.tree.getroot().iter(f"{{{part.hp}}}p"):
        try:
            max_id = max(max_id, int(para.get("id", "0")))
        except ValueError:
            pass
    return max_id


# ---------------------------------------------------------------------------
# 문단 만들기·정리
# ---------------------------------------------------------------------------

def _ph(key: str | None) -> str:
    return f"{{{{{key}}}}}"


def _make_para(tpl_el, text: str, hp: str, para_id: int):
    """tpl_el의 서식(문단 속성·pPr, 첫 글자 run의 글자 서식)을 그대로 쓰는 글자 하나짜리 문단.

    쪽 설정(secPr)·표·그림 같은 나머지 내용과 줄 배치 정보(linesegarray)는 버린다 — 줄 배치는 한글이
    파일을 열 때 다시 계산한다.
    """
    from lxml import etree

    p = copy.deepcopy(tpl_el)
    if p.get("id") is not None:
        p.set("id", str(para_id))
    keep = first_text_run(p, hp)
    for child in list(p):
        name = etree.QName(child).localname
        if (name == "run" and child is not keep) or name in ("t", "linesegarray"):
            p.remove(child)
    t_tag = f"{{{hp}}}t"
    if keep is not None:
        for child in list(keep):
            keep.remove(child)
        t = etree.SubElement(keep, t_tag)
    else:  # 예전 형식: run 없이 hp:t가 문단 바로 아래
        t = etree.SubElement(p, t_tag)
    t.text = text
    return p


def _strip_locked(el, hp: str, text: str | None) -> None:
    """쪽 설정 문단에서 설정 컨트롤만 남긴다. text가 있으면 첫 글자 run에 그 글자를 남긴다."""
    from lxml import etree

    text_run = first_text_run(el, hp) if text is not None else None
    for child in list(el):
        name = etree.QName(child).localname
        if name == "linesegarray":
            el.remove(child)
        elif name != "run":
            continue
        elif child is text_run:
            for c in list(child):
                child.remove(c)
            etree.SubElement(child, f"{{{hp}}}t").text = text
        else:
            controls = [c for c in child if is_page_control(c)]
            if not controls:
                el.remove(child)
                continue
            for c in list(child):
                if c not in controls:
                    child.remove(c)


# ---------------------------------------------------------------------------
# 패키지
# ---------------------------------------------------------------------------

def _drop_parts(root_dir: Path, names: list[str]) -> None:
    """구역 파일을 지우고 content.hpf 목록과 header.xml의 구역 수(secCnt)를 맞춘다."""
    if not names:
        return
    from lxml import etree

    for name in names:
        (root_dir / name).unlink(missing_ok=True)

    hpf = root_dir / _HPF_PATH
    if hpf.exists():
        tree = etree.parse(str(hpf))
        dropped = [el for el in tree.getroot().iter() if el.get("href") in names]
        ids = {el.get("id") for el in dropped if el.get("id")}
        dropped += [el for el in tree.getroot().iter() if el.get("idref") in ids]
        for el in dropped:
            el.getparent().remove(el)
        tree.write(str(hpf), xml_declaration=True, encoding="UTF-8", standalone=True)

    header = root_dir / _HEADER_PATH
    if header.exists():
        text = header.read_text(encoding="utf-8")
        remaining = sum(1 for _ in (root_dir / "Contents").glob("section*.xml"))
        header.write_text(
            re.sub(r'(<[^>]*:head\b[^>]*\bsecCnt=")\d+(")', rf"\g<1>{remaining}\g<2>", text, count=1),
            encoding="utf-8",
        )


def _pack(src: Path, output: Path) -> None:
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
        mimetype = src / "mimetype"
        if mimetype.exists():
            zf.write(mimetype, "mimetype", compress_type=zipfile.ZIP_STORED)
        for file in sorted(src.rglob("*")):
            if not file.is_file() or file.name == "mimetype":
                continue
            zf.write(file, file.relative_to(src))
