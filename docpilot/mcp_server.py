from __future__ import annotations

import functools
import json
from pathlib import Path

from mcp.server.fastmcp import FastMCP

_pilot = None


@functools.cache
def _get_embed_fn():
    """DOCPILOT_EMBED로 고른 embed_fn을 프로세스당 한 번만 만든다.

    retrieve_context와 generate_template(_get_pilot)이 같은 함수를 써야 인덱싱·검색 모델이 일치하고,
    도구 호출마다 임베딩 모델을 다시 로드하지 않는다.
    """
    return _resolve_embed_fn()


def _resolve_embed_fn():
    """
    DOCPILOT_EMBED 환경변수에 따라 embed_fn을 반환합니다.

    값 형식:
      (미설정)            → default_embed_fn() — multilingual-e5-base 자동
      bge                 → bge_embed_fn()
      bge:cuda            → bge_embed_fn(device="cuda")
      openai              → openai_embed_fn()  (OPENAI_API_KEY 필요)
      openai:text-embedding-3-large → openai_embed_fn(model=...)
      voyage              → voyage_embed_fn()  (VOYAGE_API_KEY 필요)
      voyage:voyage-3-lite → voyage_embed_fn(model=...)
      sentence            → sentence_embed_fn()
      sentence:intfloat/multilingual-e5-large → sentence_embed_fn(model=...)
    """
    from docpilot.search.embedding import (
        bge_embed_fn, default_embed_fn, openai_embed_fn, voyage_embed_fn, sentence_embed_fn,
    )

    from docpilot._env import getenv

    raw = (getenv("DOCPILOT_EMBED") or "").strip()
    if not raw:
        return default_embed_fn()

    provider, _, option = raw.partition(":")
    provider = provider.lower()

    match provider:
        case "bge":
            return bge_embed_fn(device=option or "cpu")
        case "openai":
            return openai_embed_fn(model=option) if option else openai_embed_fn()
        case "voyage":
            return voyage_embed_fn(model=option) if option else voyage_embed_fn()
        case "sentence":
            return sentence_embed_fn(model=option) if option else sentence_embed_fn()
        case _:
            import warnings
            warnings.warn(
                f"DOCPILOT_EMBED={raw!r} 값을 인식할 수 없습니다. "
                "기본 임베딩 모델을 사용합니다. "
                "유효한 값: bge, openai, voyage, sentence (콜론으로 옵션 구분 가능)",
                stacklevel=2,
            )
            return default_embed_fn()


def _get_pilot():
    global _pilot
    if _pilot is None:
        from docpilot import DocPilot
        # LLM 제공자(DOCPILOT_LLM)·모델(DOCPILOT_MODEL)·DB(DOCPILOT_DATABASE_URL)·제공자별 API 키는
        # DocPilot과 각 매퍼가 환경변수에서 직접 읽는다. 여기서 키를 따로 넘기면 제공자와 무관하게
        # 한 가지 키가 강제되므로(예: openai인데 ANTHROPIC_API_KEY 전달) 넘기지 않는다.
        _pilot = DocPilot(embed_fn=_get_embed_fn())
    return _pilot


mcp = FastMCP(
    "smart-docgen",
    instructions=(
        "smart-docgen는 RAG/인덱싱 없이 문서 포맷 변환(HWP/HWPX/DOCX)과 템플릿 기반 문서 조립을 "
        "제공합니다. 콘텐츠 작성(데이터 읽기·문장 구성)은 이 서버가 아니라 호출하는 에이전트가 "
        "직접 수행하고, 이 서버는 완성된 텍스트를 실제 문서 파일로 조립하는 역할만 합니다.\n"
        "\n"
        "## 문서 생성 워크플로 (describe_template → [retrieve_context] → fill_template)\n"
        "1단계: describe_template(template) 호출 → 정확한 섹션 키, 섹션별 규칙/설명, "
        "채워야 할 예시 dict 형태를 확인합니다.\n"
        "2단계: 데이터를 직접 읽고 각 섹션에 들어갈 내용을 작성합니다. 데이터 폴더가 크거나 "
        "직접 다 읽기 부담스러우면 retrieve_context(data_folder, template) 호출 → 이 서버가 "
        "형태소+벡터 하이브리드 검색으로 관련 청크만 골라 반환합니다 (LLM 호출 없음, API 키 불필요).\n"
        "3단계: fill_template(template, sections, output) 호출 → 작성한 내용을 템플릿에 "
        "기계적으로 채워 실제 문서 파일(.hwpx/.docx/.pdf)을 생성합니다. LLM 호출이 없으므로 "
        "섹션 키가 정확히 일치해야 하며, 누락되거나 템플릿에 없는 키는 오류로 반환됩니다.\n"
        "\n"
        "## 포맷 변환 (convert_document)\n"
        "한컴오피스(한글) COM 자동화로 .hwp/.hwpx → .docx, .hwp → .hwpx 변환을 수행합니다. "
        "Windows + 한컴오피스 설치 환경에서만 동작합니다.\n"
        "\n"
        "## 템플릿 생성 (generate_template)\n"
        "샘플 HWPX 문서 여러 개를 분석해 재사용 가능한 {{placeholder}} 템플릿을 만듭니다.\n"
        "\n"
        "## 내장 템플릿\n"
        "report   — 일반 보고서: 보고서 제목, 작성일: YYYY년 MM월 DD일, 작성자/부서, "
        "섹션1 제목, 섹션1 내용, 섹션2 제목, 섹션2 내용, 표 삽입 위치, 결론, 결론 내용\n"
        "gonmun   — 공문: 기관명, 수신자, 경유, 제목, 본문1, 본문2, 표 또는 상세내용, "
        "직위 성명, 시행번호, 시행일자, 우편번호, 주소, 홈페이지, 전화번호, 팩스번호, 이메일\n"
        "minutes  — 회의록: 회의록 제목, YYYY년 MM월 DD일 HH:MM, 장소, 참석자 목록, 작성자, "
        "안건 내용, 논의 내용, 결정 사항, 향후 조치 사항\n"
        "proposal — 제안서: 사업 개요, 추진 배경, 추진 근거\n"
    ),
)


def _with_update_notice(fn):
    """도구 응답 끝에 새 버전 알림을 (프로세스당 한 번) 붙인다. 캐시만 읽으므로 호출이 느려지지 않는다."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        result = fn(*args, **kwargs)
        if isinstance(result, str):
            from docpilot.update_check import take_notice

            notice = take_notice()
            if notice:
                result = f"{result}\n\n{notice}"
        return result

    return wrapper


_CONVERSIONS = {
    (".hwp", ".docx"): "docx",
    (".hwpx", ".docx"): "docx",
    (".hwp", ".hwpx"): "hwpx",
}
_DEFAULT_OUTPUT_EXT = {".hwp": ".docx", ".hwpx": ".docx", ".docx": ".hwpx"}

# 알려진 이슈: 일부 한컴오피스 설치 환경에서 COM을 통한 DOCX 가져오기(Open) 자체가 실패한다.
# 재현 확인됨(format 힌트·visible 모드·forceopen 옵션 무관하게 항상 실패). 원인 불명이라 보류 중.
_KNOWN_UNSUPPORTED = {(".docx", ".hwpx")}


@mcp.tool()
@_with_update_notice
def convert_document(source: str, output: str | None = None) -> str:
    """한컴오피스(한글) COM 자동화로 문서 포맷을 변환합니다.

    지원 방향: .hwp/.hwpx → .docx, .hwp → .hwpx
    Windows + 한컴오피스(한글)가 설치된 환경에서만 동작합니다.

    [알려진 이슈] .docx → .hwpx는 미지원입니다. 일부 한컴오피스 설치 환경에서
    COM을 통한 DOCX 가져오기(Open) 자체가 실패하는 문제가 재현되어 보류 중입니다.
    한/글에서 파일 > 열기로 수동으로 열어 다른 이름으로 저장(hwpx)하세요.

    Args:
        source: 변환할 .hwp, .hwpx 또는 .docx 파일 경로
        output: 출력 파일 경로 (미지정 시 source와 같은 폴더에 기본 반대 포맷으로 저장 — .hwp/.hwpx는 .docx, .hwp는 .hwpx)
    """
    from docpilot.builder.hwp_convert import convert_to_docx, convert_to_hwpx
    from docpilot.exceptions import DocPilotError

    src = Path(source)
    if not src.exists():
        return f"파일을 찾을 수 없습니다: {source}"

    src_ext = src.suffix.lower()
    if src_ext not in _DEFAULT_OUTPUT_EXT:
        return f"지원하지 않는 입력 형식입니다: {src_ext} (.hwp, .hwpx, .docx만 가능)"

    out = Path(output) if output else src.with_suffix(_DEFAULT_OUTPUT_EXT[src_ext])
    out_ext = out.suffix.lower()

    if (src_ext, out_ext) in _KNOWN_UNSUPPORTED:
        return (
            f"{src_ext} → {out_ext} 변환은 현재 지원하지 않습니다 (알려진 이슈).\n"
            "일부 한컴오피스 설치 환경에서 COM을 통한 DOCX 가져오기(Open) 자체가 실패하는 "
            "문제가 재현되어 보류 중입니다. 한/글에서 파일 > 열기로 수동으로 열어 "
            "다른 이름으로 저장(hwpx)하세요."
        )

    target = _CONVERSIONS.get((src_ext, out_ext))
    if target is None:
        return f"지원하지 않는 변환입니다: {src_ext} → {out_ext}"

    convert_fn, label = (convert_to_docx, "DOCX") if target == "docx" else (convert_to_hwpx, "HWPX")

    try:
        result = convert_fn(src, out)
    except DocPilotError as e:
        return f"변환 실패: {e}"

    return f"{label} 변환 완료: {result}"


def _default_output(template: str, ext: str = ".hwpx") -> str:
    from datetime import datetime
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    tpl_ext = Path(template).suffix.lower()
    if tpl_ext in (".docx", ".pdf"):
        ext = tpl_ext
    from docpilot.paths import documents_dir
    docs = documents_dir()  # 실제 '문서' 폴더 (OneDrive 리디렉션 반영)
    docs.mkdir(parents=True, exist_ok=True)
    return str(docs / f"docpilot_{ts}{ext}")


@mcp.tool()
@_with_update_notice
def describe_template(template: str) -> str:
    """템플릿의 채움 구조를 확인합니다. LLM/RAG 호출이 없어 즉시 반환됩니다.

    fill_template() 호출 전에 반드시 사용하세요 — 정확한 섹션 키, 섹션별 작성 규칙/설명,
    목록(가변) 섹션 여부, 그리고 fill_template에 그대로 넘길 수 있는 예시 dict 형태를 알려줍니다.

    Args:
        template: 템플릿 파일 경로 또는 내장 템플릿 이름 (report/gonmun/minutes/proposal)
    """
    from docpilot import describe_template as _describe_template
    from docpilot.exceptions import DocPilotError

    try:
        info = _describe_template(template)
    except DocPilotError as e:
        return f"템플릿 구조 확인 실패: {e}"

    lines = [f"템플릿: {info['template']}"]
    if info["instructions"]:
        lines.append(f"\n[전역 작성 지침]\n{info['instructions']}")

    lines.append("\n[섹션 목록]")
    for s in info["sections"]:
        tags = []
        if s["is_list"]:
            tags.append(f"목록·최대 {s['group_max']}개" if s["group_max"] else "목록·가변개수")
        if s["optional"]:
            tags.append("선택")
        tag_str = f"  [{', '.join(tags)}]" if tags else ""
        lines.append(f'- "{s["name"]}"{tag_str}')
        if s["rule"]:
            lines.append(f"    규칙: {s['rule']}")
        if s["description"]:
            lines.append(f"    설명: {s['description']}")
        if s["style_hint"]:
            lines.append(f"    스타일 힌트(분량 가늠용): {s['style_hint']}")

    example_json = json.dumps(info["example"], ensure_ascii=False, indent=2)
    lines.append(f"\n[fill_template()의 sections 인자에 그대로 채워 넣을 예시]\n{example_json}")

    return "\n".join(lines)


@mcp.tool()
@_with_update_notice
def retrieve_context(
    data_folder: str,
    template: str,
    reindex: bool = False,
    top_k: int = 10,
    collection: str | None = None,
) -> str:
    """데이터 폴더를 인덱싱하고 템플릿 섹션과 관련된 컨텍스트를 검색해 반환합니다.

    형태소+벡터 하이브리드 검색(및 RRF 병합)만 수행하며 LLM을 호출하지 않습니다 — API 키가
    필요 없습니다. describe_template() 다음, fill_template() 이전에 선택적으로 사용하세요:
    이 도구가 돌려준 컨텍스트를 참고해 각 섹션 내용을 직접 작성한 뒤 fill_template()을
    호출합니다.

    Args:
        data_folder: 인덱싱할 데이터 폴더 경로
        template: 템플릿 파일 경로 또는 내장 템플릿 이름 (report/gonmun/minutes/proposal)
        reindex: 이미 인덱싱된 폴더라도 강제로 다시 인덱싱할지 여부
        top_k: 섹션당 검색해 반환할 청크 수
        collection: 인덱싱 시 태그. 지정하면 파일 경로 대신 이 태그로 검색 범위를 한정합니다.
    """
    from docpilot import retrieve_context as _retrieve_context
    from docpilot.exceptions import DocPilotError

    try:
        result = _retrieve_context(
            data_folder=data_folder,
            template=template,
            reindex=reindex,
            top_k=top_k,
            collection=collection,
            embed_fn=_get_embed_fn(),
        )
    except DocPilotError as e:
        return f"컨텍스트 검색 실패: {e}"

    lines = [f"템플릿: {result.template}"]
    if result.instructions:
        lines.append(f"\n[전역 작성 지침]\n{result.instructions}")

    lines.append("\n[채워야 할 섹션]")
    for s in result.sections:
        tags = []
        if s.is_list:
            tags.append(f"목록·최대 {s.group_max}개" if s.group_max else "목록·가변개수")
        if s.optional:
            tags.append("선택")
        tag_str = f"  [{', '.join(tags)}]" if tags else ""
        lines.append(f'- "{s.name}"{tag_str}')
        if s.rule:
            lines.append(f"    규칙: {s.rule}")
        if s.description:
            lines.append(f"    설명: {s.description}")

    lines.append(f"\n[검색된 컨텍스트]\n{result.context}")
    lines.append(
        "\n위 컨텍스트를 참고해 각 섹션 내용을 직접 작성한 뒤 "
        "fill_template(template, sections, output)을 호출하세요."
    )
    return "\n".join(lines)


@mcp.tool()
@_with_update_notice
def fill_template(
    template: str,
    sections: dict[str, str | list[str]],
    output: str | None = None,
) -> str:
    """작성된 섹션 내용을 템플릿에 채워 문서를 생성합니다. LLM/RAG 호출 없이 순수 기계적으로 조립됩니다.

    콘텐츠는 이 도구를 호출하기 전에 직접 작성하세요 — 데이터를 읽고 각 섹션에 들어갈
    텍스트를 완성한 뒤 sections dict로 전달합니다. 정확한 섹션 키는 describe_template()으로
    먼저 확인하세요. 키가 누락되었거나 템플릿에 없는 키가 있으면 문서를 만들지 않고 오류를 반환합니다.

    Args:
        template: 템플릿 파일 경로 또는 내장 템플릿 이름 (report/gonmun/minutes/proposal)
        sections: {"섹션명": "내용", ...} — 목록 섹션은 list[str] 또는 개행(\\n)으로 구분한 문자열
        output: 출력 파일 경로 — 확장자가 출력 형식을 결정합니다 (.hwpx / .pdf / .docx).
                미지정 시 사용자의 '문서' 폴더(OneDrive 등으로 옮겨져 있으면 그 위치)에
                docpilot_YYYYMMDD_HHMMSS.hwpx 로 저장됩니다 (템플릿이 .docx/.pdf면 그 확장자).
    """
    from docpilot import fill_template as _fill_template
    from docpilot.exceptions import DocPilotError

    if output is None:
        output = _default_output(template)

    try:
        out_path = _fill_template(template, sections, output)
    except DocPilotError as e:
        return f"문서 생성 실패: {e}"

    return f"문서 생성 완료: {out_path}"


@mcp.tool()
@_with_update_notice
def generate_template(
    samples: list[str],
    output: str,
    use_llm: bool | None = None,
) -> str:
    """샘플 HWPX 문서들을 분석하여 재사용 가능한 템플릿을 생성합니다.

    생성된 템플릿은 첫 번째 샘플의 글꼴·문단 서식·쪽 설정을 쓰는 새 문서로, 공통 섹션마다
    제목 문단 + {{섹션}} 문단이 들어 있습니다. 샘플의 원래 내용은 남지 않습니다.

    Args:
        samples: 분석할 샘플 HWPX 파일 경로 목록 (4개 이상 권장)
        output: 생성할 템플릿 파일 경로 (.hwpx)
        use_llm: LLM 보조 사용 여부 (None이면 공통 구조 신뢰도에 따라 자동 결정)
    """
    result_path = _get_pilot().generate_template(
        samples=samples,
        output=output,
        use_llm=use_llm,
    )
    return f"템플릿 생성 완료: {result_path}"


def main() -> None:
    import sys

    from docpilot.update_check import installed_version, refresh_cache, start_background_check, update_message

    if "--version" in sys.argv[1:]:
        # 지금 설치된 버전과, PyPI에 새 버전이 있는지 (네트워크 확인 포함) 출력하고 끝낸다.
        print(f"smart-docgen {installed_version()}")
        refresh_cache(force=True)
        print(update_message() or "최신 버전입니다 (또는 PyPI를 확인하지 못했습니다).")
        return

    start_background_check()
    mcp.run()


if __name__ == "__main__":
    main()
