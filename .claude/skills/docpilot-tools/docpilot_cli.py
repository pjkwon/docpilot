"""docpilot 라이브러리를 감싸는 CLI — 문서 포맷 변환 및 플레이스홀더 템플릿 문서 생성.

사용법:
    python docpilot_cli.py convert <source> [--output PATH]

    # LLM 없이 (호출한 에이전트가 내용을 직접 작성)
    python docpilot_cli.py describe <template>
    python docpilot_cli.py retrieve --data FOLDER --template PATH_OR_NAME [--reindex] [--top-k N]
    python docpilot_cli.py fill --template PATH_OR_NAME --sections FILE.json|- [--output PATH]

    # 패키지가 LLM API를 호출해 내용까지 작성
    python docpilot_cli.py generate --data FOLDER --template PATH_OR_NAME [--output PATH]
                                     [--llm NAME] [--model MODEL]
                                     [--reindex] [--extra-instructions TEXT]
                                     [--instructions-doc PATH] [--top-k N]
                                     [--reference-mode style|layout]

generate의 LLM은 --llm > DOCPILOT_LLM > claude 순으로 정해지고, API 키는 제공자별 환경변수
(ANTHROPIC_API_KEY / OPENAI_API_KEY / GEMINI_API_KEY / XAI_API_KEY, Ollama는 불필요)에서 읽는다.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

_CONVERSIONS = {
    (".hwp", ".docx"): "docx",
    (".hwpx", ".docx"): "docx",
    (".hwp", ".hwpx"): "hwpx",
}
_DEFAULT_OUTPUT_EXT = {".hwp": ".docx", ".hwpx": ".docx", ".docx": ".hwpx"}
# 알려진 이슈: 일부 한컴오피스 설치 환경에서 COM을 통한 DOCX 가져오기(Open)가 실패한다.
# docpilot README의 "알려진 이슈" 참고. 원인 불명이라 보류 중.
_KNOWN_UNSUPPORTED = {(".docx", ".hwpx")}


def _default_generate_output(template: str) -> str:
    """docpilot.mcp_server._default_output()(MCP fill_template의 기본 경로)과 같은 규칙: 미지정 시
    사용자의 '문서' 폴더(OneDrive 등으로 리디렉션돼 있으면 그 위치)에 docpilot_YYYYMMDD_HHMMSS.<ext>로
    저장 (ext는 템플릿이 .docx/.pdf면 그것을 따르고, 그 외(내장 템플릿 이름 포함)엔 .hwpx).
    mcp_server는 mcp 패키지가 있어야 import되므로 가져다 쓰지 않고 여기 따로 둔다."""
    from datetime import datetime

    from docpilot.paths import documents_dir

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    ext = ".hwpx"
    tpl_ext = Path(template).suffix.lower()
    if tpl_ext in (".docx", ".pdf"):
        ext = tpl_ext
    docs = documents_dir()
    docs.mkdir(parents=True, exist_ok=True)
    return str(docs / f"docpilot_{ts}{ext}")


def cmd_convert(args: argparse.Namespace) -> int:
    from docpilot.builder.hwp_convert import convert_to_docx, convert_to_hwpx
    from docpilot.exceptions import DocPilotError

    src = Path(args.source)
    if not src.exists():
        print(f"[오류] 파일을 찾을 수 없습니다: {src}")
        return 1

    src_ext = src.suffix.lower()
    if src_ext not in _DEFAULT_OUTPUT_EXT:
        print(f"[오류] 지원하지 않는 입력 형식입니다: {src_ext} (.hwp, .hwpx, .docx만 가능)")
        return 1

    out = Path(args.output) if args.output else src.with_suffix(_DEFAULT_OUTPUT_EXT[src_ext])
    out_ext = out.suffix.lower()

    if (src_ext, out_ext) in _KNOWN_UNSUPPORTED:
        print(
            f"[미지원] {src_ext} → {out_ext} 변환은 현재 지원하지 않습니다 (알려진 이슈).\n"
            "일부 한컴오피스 설치 환경에서 COM을 통한 DOCX 가져오기(Open) 자체가 실패하는 "
            "문제가 재현되어 보류 중입니다. 한/글에서 파일 > 열기로 수동으로 열어 "
            "다른 이름으로 저장(hwpx)하세요."
        )
        return 1

    target = _CONVERSIONS.get((src_ext, out_ext))
    if target is None:
        print(f"[오류] 지원하지 않는 변환입니다: {src_ext} → {out_ext}")
        return 1

    convert_fn = convert_to_docx if target == "docx" else convert_to_hwpx
    try:
        result = convert_fn(src, out)
    except DocPilotError as e:
        print(f"[실패] {e}")
        return 1

    print(f"변환 완료: {result}")
    return 0


def cmd_generate(args: argparse.Namespace) -> int:
    import docpilot

    # LLM 제공자·모델·API 키는 DocPilot과 각 매퍼가 인자/환경변수(.env 포함)에서 읽는다.
    # 키가 없으면 LLM을 처음 쓰는 시점에 MappingError로 드러나고 아래에서 [실패]로 출력된다.
    try:
        pilot = docpilot.DocPilot(llm=args.llm, model=args.model)
    except Exception as e:
        print(f"[실패] {e}")
        return 1

    output = args.output or _default_generate_output(args.template)
    if not args.output:
        print(f"(output 미지정 — 기본 경로 사용: {output})")

    try:
        result = pilot.generate(
            data_folder=args.data,
            template=args.template,
            output=output,
            reindex=args.reindex,
            extra_instructions=args.extra_instructions,
            instructions_doc=args.instructions_doc,
            top_k=args.top_k,
            reference_mode=args.reference_mode,
        )
    except Exception as e:
        print(f"[실패] {e}")
        return 1

    print(f"문서 생성 완료: {result.path}")
    print(
        f"모델: {result.model} | 입력 {result.input_tokens:,} + 출력 {result.output_tokens:,} 토큰"
        f" | {result.elapsed_seconds:.1f}초"
    )
    return 0


# ── LLM 없이 문서 만들기: describe → (retrieve) → 에이전트가 직접 작성 → fill ──
# MCP 서버의 describe_template / retrieve_context / fill_template와 같은 흐름. API 키가 필요 없다.

def cmd_describe(args: argparse.Namespace) -> int:
    import json

    import docpilot

    try:
        info = docpilot.describe_template(args.template)
    except Exception as e:
        print(f"[실패] {e}")
        return 1
    # sections[*].name이 fill에 넘길 정확한 키, example은 fill --sections에 그대로 채워 넣을 형태
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_retrieve(args: argparse.Namespace) -> int:
    import docpilot

    try:
        result = docpilot.retrieve_context(
            data_folder=args.data,
            template=args.template,
            reindex=args.reindex,
            top_k=args.top_k,
        )
    except Exception as e:
        print(f"[실패] {e}")
        return 1

    lines = [f"템플릿: {result.template}"]
    if result.instructions:
        lines.append(f"\n[전역 작성 지침]\n{result.instructions}")
    lines.append("\n[채워야 할 섹션]")
    for s in result.sections:
        lines.append(f'- "{s.name}"' + (f"  (규칙: {s.rule})" if s.rule else ""))
    lines.append(f"\n[검색된 컨텍스트]\n{result.context}")
    print("\n".join(lines))
    return 0


def cmd_fill(args: argparse.Namespace) -> int:
    import json

    import docpilot

    try:
        if args.sections == "-":
            raw = sys.stdin.buffer.read().decode("utf-8")
        else:
            raw = Path(args.sections).read_text(encoding="utf-8")
        sections = json.loads(raw)
    except Exception as e:
        print(f"[오류] --sections JSON을 읽지 못했습니다: {e}")
        return 1
    if not isinstance(sections, dict):
        print('[오류] --sections는 {"섹션명": "내용", ...} 형태의 JSON 객체여야 합니다.')
        return 1

    output = args.output or _default_generate_output(args.template)
    if not args.output:
        print(f"(output 미지정 — 기본 경로 사용: {output})")

    try:
        out_path = docpilot.fill_template(args.template, sections, output)
    except Exception as e:
        print(f"[실패] {e}")
        return 1
    print(f"문서 생성 완료: {out_path}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description="docpilot CLI — 문서 변환, 템플릿 기반 문서 생성(describe/retrieve/fill: LLM 없음, generate: LLM 사용)"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_convert = sub.add_parser("convert", help="hwp/hwpx/docx 파일 포맷 변환")
    p_convert.add_argument("source", help="변환할 파일 경로")
    p_convert.add_argument("--output", help="출력 파일 경로 (미지정 시 기본 반대 포맷으로 같은 폴더에 저장)")
    p_convert.set_defaults(func=cmd_convert)

    p_generate = sub.add_parser("generate", help="데이터 폴더 + 플레이스홀더 템플릿으로 문서 생성")
    p_generate.add_argument("--data", required=True, help="데이터 폴더 경로")
    p_generate.add_argument("--template", required=True, help="템플릿 파일 경로(.hwpx/.docx/.pdf) 또는 내장 템플릿 이름")
    p_generate.add_argument("--output", help="출력 파일 경로 (미지정 시 '문서' 폴더의 docpilot_YYYYMMDD_HHMMSS.<ext>에 저장)")
    p_generate.add_argument(
        "--llm", default=None, choices=["claude", "openai", "gemini", "grok", "ollama"],
        help="LLM 제공자 (미지정 시 DOCPILOT_LLM 환경변수, 그것도 없으면 claude)",
    )
    p_generate.add_argument("--model", default=None, help="모델 이름 (미지정 시 DOCPILOT_MODEL 또는 제공자 기본 모델)")
    p_generate.add_argument("--reindex", action="store_true", help="데이터 폴더 강제 재인덱싱")
    p_generate.add_argument("--extra-instructions", default=None, help="추가 작성 지침 문자열")
    p_generate.add_argument("--instructions-doc", default=None, help="작성 지침으로 쓸 파일 경로 (RFP 등)")
    p_generate.add_argument("--top-k", type=int, default=10, help="RAG 검색 청크 수 (기본 10)")
    p_generate.add_argument(
        "--reference-mode", default="style", choices=["style", "layout"],
        help=(
            "템플릿에 {{}}가 없을 때(Reference Mode): style=원본 서식으로 새 문서(기본), "
            "layout=원본 제목은 두고 제목 아래 본문만 교체(.hwpx/.docx만)"
        ),
    )
    p_generate.set_defaults(func=cmd_generate)

    p_describe = sub.add_parser("describe", help="템플릿의 섹션 키·규칙·예시를 JSON으로 출력 (LLM 없음)")
    p_describe.add_argument("template", help="템플릿 파일 경로(.hwpx/.docx/.pdf) 또는 내장 템플릿 이름")
    p_describe.set_defaults(func=cmd_describe)

    p_retrieve = sub.add_parser("retrieve", help="데이터 폴더에서 템플릿 섹션과 관련된 청크만 검색해 출력 (LLM 없음)")
    p_retrieve.add_argument("--data", required=True, help="데이터 폴더 경로")
    p_retrieve.add_argument("--template", required=True, help="템플릿 파일 경로 또는 내장 템플릿 이름")
    p_retrieve.add_argument("--reindex", action="store_true", help="데이터 폴더 강제 재인덱싱")
    p_retrieve.add_argument("--top-k", type=int, default=10, help="검색 청크 수 (기본 10)")
    p_retrieve.set_defaults(func=cmd_retrieve)

    p_fill = sub.add_parser("fill", help="작성한 섹션 내용(JSON)을 템플릿에 채워 문서 생성 (LLM 없음)")
    p_fill.add_argument("--template", required=True, help="템플릿 파일 경로 또는 내장 템플릿 이름")
    p_fill.add_argument(
        "--sections", required=True,
        help='{"섹션명": "내용", ...} JSON 파일 경로 (UTF-8). "-"면 표준입력에서 읽음. 목록 섹션은 문자열 배열 가능',
    )
    p_fill.add_argument("--output", help="출력 파일 경로 — 확장자가 형식 결정 (미지정 시 '문서' 폴더의 docpilot_YYYYMMDD_HHMMSS.<ext>)")
    p_fill.set_defaults(func=cmd_fill)

    args = parser.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
