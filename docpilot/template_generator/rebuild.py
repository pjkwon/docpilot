"""플레이스홀더 없는 원본 문서로 템플릿 만들기 — Reference Mode와 템플릿 자동 생성이 같이 쓴다.

두 방식 (``reference_mode``):

style  — 같은 스타일의 새 문서. 원본의 글꼴·문단 서식·쪽 설정은 그대로 쓰고 본문은 새로 만든다:
         섹션마다 제목 문단(원본 제목 서식, 글자 = 섹션 이름) + ``{{섹션}}`` 문단(원본 본문 서식).
         첫 섹션 이름이 "제목"류면 그 섹션은 문서 제목 자리(원본 문서 제목 서식) 하나로 만든다.
layout — 원본 배치 유지. 원본의 제목 문단은 그대로 두고, 각 섹션 제목과 다음 섹션 제목 사이 본문
         (표·그림 포함)을 ``{{제목 글자}}`` 문단 하나로 바꾼다. 첫 섹션 제목 앞(문서 제목·작성일 등)은
         그대로 둔다. 섹션 이름을 문서의 제목에서 바로 얻으므로 LLM 추론이 필요 없다.

제목 찾기: 14pt 이상 굵은 글씨이거나 스타일 이름에 "제목"·"개요"·"head"·"title"이 있는 최상위 문단
(``ParagraphInfo.is_heading_candidate``). 그중 서식이 문서 안에서 두 번 이상 쓰인 첫 제목부터를 섹션
제목으로 보고, 그 앞의 제목(한 번만 쓰인 서식 — 문서 제목·부제)은 머리 부분으로 본다. 반복되는 제목
서식이 없으면 첫 제목 후보만 문서 제목, 나머지를 섹션 제목으로 본다.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from docpilot.template_generator.extractor import ParagraphInfo

REFERENCE_MODES = ("style", "layout")

_TITLE_KEYS = {"제목", "문서제목", "보고서제목", "문서명", "title"}


@dataclass(eq=False)
class Block:
    """본문 최상위 요소 하나 (문단·표 등)."""

    el: object
    info: ParagraphInfo | None = None  # 글자 없는 문단·표는 None
    fmt: tuple = ()  # 제목 서식 비교용 키 (스타일·글자 서식 — 같은 단계 제목이라도 문단 서식은 다를 수 있음)
    body_fmt: tuple = ()  # 본문 서식 비교용 키 — fmt + 문단 서식(정렬·여백 등)
    has_object: bool = False  # 표·그림 등 글자 외 내용
    locked: bool = False  # 쪽 설정·구역 나누기 등 — 지우거나 바꾸지 않는다

    @property
    def is_heading(self) -> bool:
        return self.info is not None and self.info.is_heading_candidate

    @property
    def has_content(self) -> bool:
        return self.info is not None or self.has_object


def classify(blocks: list[Block]) -> tuple[Block | None, list[Block]]:
    """(문서 제목, 섹션 제목들). 판단 기준은 모듈 설명 참고."""
    headings = [b for b in blocks if b.is_heading]
    counts = Counter(b.fmt for b in headings)
    first = next((i for i, b in enumerate(headings) if counts[b.fmt] >= 2), None)
    if first is None:
        return (headings[0] if headings else None), headings[1:]
    return (headings[0] if first > 0 else None), headings[first:]


def pick_heading(section_heads: list[Block]) -> Block | None:
    """style 모드의 섹션 제목 서식 — 글자가 가장 큰 (같으면 가장 많이 쓰인) 섹션 제목, 즉 최상위 단계."""
    if not section_heads:
        return None
    counts = Counter(b.fmt for b in section_heads)
    return max(section_heads, key=lambda b: (b.info.font_size or 0, counts[b.fmt]))


def pick_body(blocks: list[Block]) -> Block | None:
    """본문 서식 — 제목이 아닌 글자 문단 중 글자 수 합계가 가장 많은 서식의 첫 문단.

    문단 개수로 세면 "제목 1개 + 본문 1개" 구성에서 제목과 본문이 동점이 될 수 있어 글자 수로 센다.
    문단 서식까지 비교한다 — 글자 서식이 같아도 가운데 정렬된 작성일 줄이 본문으로 뽑히지 않게.
    """
    chars: Counter = Counter()
    first: dict[tuple, Block] = {}
    for b in blocks:
        if b.info is None or b.is_heading:
            continue
        key = b.body_fmt or b.fmt
        chars[key] += len(b.info.text)
        first.setdefault(key, b)
    if not chars:
        return None
    return first[chars.most_common(1)[0][0]]


def is_title_key(name: str) -> bool:
    """섹션 이름이 문서 제목 자리를 뜻하는지 ("제목", "보고서 제목" …)."""
    n = re.sub(r"\s+", "", name).lower()
    return n in _TITLE_KEYS or n.endswith("제목")


def clean_key(text: str) -> str:
    """제목 글자 → 플레이스홀더 키. 중괄호·앞의 ?(선택 표시)·줄바꿈을 없앤다."""
    key = re.sub(r"\s+", " ", text.replace("{", "").replace("}", "")).strip()
    return key.lstrip("?").strip() or "섹션"


def unique_key(key: str, used: set[str]) -> str:
    candidate, n = key, 2
    while candidate in used:
        candidate = f"{key} ({n})"
        n += 1
    used.add(candidate)
    return candidate


def layout_spans(blocks: list[Block], section_heads: list[Block]) -> list[tuple[Block, list[Block]]]:
    """(섹션 제목, 바꿀 본문 블록들) 목록.

    본문은 제목 다음부터 다음 섹션 제목 전까지 중 내용(글자·표·그림)이 있는 첫 블록~마지막 블록이다.
    그 사이 빈 문단은 같이 바꾸고, 끝에 남는 빈 문단은 간격 유지용으로 둔다. locked 블록은 뺀다.
    본문이 없는 제목(바로 하위 제목이 오는 상위 제목)은 목록에 없다.
    """
    heads = {id(b) for b in section_heads}
    idxs = [i for i, b in enumerate(blocks) if id(b) in heads]
    spans = []
    for n, hi in enumerate(idxs):
        end = idxs[n + 1] if n + 1 < len(idxs) else len(blocks)
        body = blocks[hi + 1:end]
        content = [k for k, b in enumerate(body) if b.has_content and not b.locked]
        if not content:
            continue
        span = [b for b in body[content[0]:content[-1] + 1] if not b.locked]
        spans.append((blocks[hi], span))
    return spans


def build_style_template(base: str | Path, sections: list[str], output: str | Path) -> Path:
    """같은 스타일의 새 문서 템플릿 (.hwpx/.docx — base 확장자를 따름)."""
    base, output = Path(base), Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if base.suffix.lower() == ".docx":
        from docpilot.template_generator.rebuild_docx import build_style
    else:
        from docpilot.template_generator.rebuild_hwpx import build_style
    return build_style(base, list(sections), output)


def build_layout_template(base: str | Path, output: str | Path) -> list[str]:
    """원본 배치를 유지한 템플릿을 output에 쓰고, 넣은 플레이스홀더 키를 문서 순서대로 반환한다."""
    base, output = Path(base), Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if base.suffix.lower() == ".docx":
        from docpilot.template_generator.rebuild_docx import build_layout
    else:
        from docpilot.template_generator.rebuild_hwpx import build_layout
    return build_layout(base, output)
