# Changelog

이 프로젝트의 주요 변경사항을 기록합니다. 형식은 [Keep a Changelog](https://keepachangelog.com/ko/1.1.0/)를,
버전 번호는 [Semantic Versioning](https://semver.org/lang/ko/)을 따릅니다.

## [Unreleased]

### Deprecated
- 프로젝트 개발 중단(2026-12-04). 0.3.0이 마지막 PyPI 배포 버전이며, 아래 변경은 배포하지 않고 저장소에만 남김

### Added
- MCP 서버 새 버전 알림 — PyPI를 하루 한 번 확인(패키지 이름만 보냄, `~/.cache/smart-docgen/latest_version.json`에 캐시)해 새 버전이 있으면 도구 응답 끝에 프로세스당 한 번 알림. `smart-docgen-mcp --version`으로 현재 버전과 새 버전 여부 확인. `DOCPILOT_NO_UPDATE_CHECK=1`이면 끔

### Fixed
- **한글 변환·HWP 읽기가 사용자가 열어 둔 한글을 가로채던 문제** — `convert_to_docx()`/`convert_to_hwpx()`(MCP `convert_document`, 스킬 CLI `convert`, `generate()`의 DOCX→HWPX 변환)와 `.hwp` 인덱싱이 pyhwpx 기본값으로 이미 실행 중인 한글에 붙어, 그 창을 숨기고 열려 있던 문서를 변환 대상으로 바꿔치기하고 끝에 한글을 종료했음(저장 안 한 작업 손실 위험). 이제 항상 별도 한글 인스턴스를 씀. 직전 변환의 종료 중인 한글에 붙어 연속 변환이 멈추거나 "개체가 서버에 연결되지 않았습니다"로 실패하던 문제도 같은 원인
- HWPX 표 셀 안의 자리를 채우면 표 전체 글자가 첫 칸으로 합쳐지고 일부 자리가 남던 버그 — 내장 `minutes`의 머리 표(일시·장소·참석자·작성자)가 이 때문에 깨졌음
- HWPX 한 문단에 자리가 여러 개면 첫 번째만 채우던 버그 — 내장 `gonmun` 하단의 시행일자·주소·홈페이지·팩스번호·이메일이 `{{…}}`로 남았음
- HWPX에서 HTML `<ul>`/`<ol>` 목록에 글머리표가 붙지 않던 버그 — 글머리표 정의가 없는 템플릿(내장 4종 모두)에서 새 글머리표 id가 0이 되고, 본문 문단 서식을 글머리표 서식으로 잘못 재사용했음
- 채울 값에 역슬래시가 있으면(예: `C:\Users\…`) 정규식 치환 문자로 해석돼 오류가 나거나 값이 바뀌던 문제 (HWPX)
- 출력 경로를 생략했을 때의 기본 저장 위치(MCP `fill_template`, 스킬 CLI `fill`·`generate`)가 `~/Documents`로 고정돼, 문서 폴더가 OneDrive 등으로 리디렉션된 PC에서 탐색기의 '문서'에 파일이 보이지 않던 문제 — Windows의 실제 문서 폴더를 씀

## [0.3.0] - 2026-12-01

### Added
- `generate()`·`retrieve_context()`에 `bm25_weight`/`vec_weight` 파라미터 — RAG 검색의 RRF 가중치 (기본 각 1.0, 기존 동작과 같음)
- Claude Code 스킬 CLI에 LLM 없이 문서를 만드는 `describe`/`retrieve`/`fill` 서브커맨드 — MCP 서버의 `describe_template`/`retrieve_context`/`fill_template`와 같은 흐름으로, 호출한 에이전트가 내용을 직접 쓰고 CLI는 조립만 함(API 키 불필요). SKILL.md는 이 흐름을 기본으로 안내하고 `generate`는 사용자가 원할 때만 쓰도록 변경
- Reference Mode(플레이스홀더 없는 문서를 `template`으로 쓰기)에 `reference_mode` 옵션 — `generate()`·`generate_from_content()`·`estimate_cost()`·`estimate_cost_from_content()`·`benchmark()`·`benchmark_from_content()`, 스킬 CLI `generate --reference-mode`. `"style"`(기본)은 같은 스타일의 새 문서, `"layout"`은 원본 배치를 유지하고 섹션 제목 아래 본문(표·그림 포함)만 교체(.hwpx·.docx만). `layout`은 섹션 이름을 원본의 제목 글자에서 바로 얻어 구조 추론용 LLM 호출이 없음. 섹션 제목을 못 찾으면 오류

### Changed
- **Reference Mode 결과 문서 변경** — 예전엔 원본 복사본 끝에 섹션 자리를 덧붙여, 결과 문서 앞부분에 원본 내용이 그대로 남았음. 이제 기본(`reference_mode="style"`)은 원본의 글꼴·문단 서식·쪽 설정만 쓰고 본문을 새로 만듦: 섹션마다 제목 문단(원본의 섹션 제목 서식, 글자 = 섹션 이름) + 내용 자리(원본의 본문 서식). 첫 섹션 이름이 "제목"류면 문서 제목 서식으로 넣음. 여러 구역 .hwpx는 첫 구역의 쪽 설정만 씀
- 템플릿 자동 생성(`generate_template()`, MCP 도구 포함)도 같은 방식으로 변경 — 첫 샘플의 원래 내용이 템플릿에 남지 않고, 공통 섹션마다 제목 + `{{섹션}}` 문단이 들어감. DOCX 템플릿 생성도 같음
- RAG 검색(`generate()`·`retrieve_context()`)이 `search(mode="hybrid")`와 같은 `hybrid()`를 쓰도록 통일 — 예전엔 `mapping/rag.py`에 별도 RRF 구현(가중치 고정, 후보 수 top_k)이 있어 검색으로 맞춘 가중치가 생성에 반영되지 않았음. 후보를 레인별 top_k×3개까지 가져와 병합하므로 `generate()`의 검색 결과가 이전과 조금 다를 수 있음. 형태소 AND가 비고 벡터도 비면 형태소 OR로 넓히는 폴백은 유지
- `hybrid()`가 형태소가 하나도 안 나오는 질의에 오류를 내던 것을, `embed_fn`이 있으면 벡터 결과만 반환하도록 변경 (kiwipiepy 미설치는 기존처럼 오류)
- 로컬 임베딩 모델(`default_embed_fn`/`sentence_embed_fn`/`bge_embed_fn`)을 (모델, 장치, 옵션)별로 프로세스당 한 번만 메모리에 올려 공유 — 예전엔 `DocPilot()`을 만들 때마다 같은 모델을 다시 로드했음(docpilot-ui는 요청마다)
- `DocPilot` 인스턴스마다 자기 DB 연결을 갖도록 변경 — 예전엔 DB 연결이 모듈 전역 하나라서, 다른 `database_url`로 `DocPilot()`을 새로 만들면 기존 인스턴스의 인덱싱·검색·템플릿 작업이 오류 없이 새 DB로 향했음. 이제 차원이 다른 임베딩 모델을 DB를 나눠 한 프로세스에서 비교하는 식의 사용이 가능. `docpilot.db.indexer`·`docpilot.search.*`를 직접 부르면 예전처럼 마지막으로 초기화한 DB를 쓰고, `DocPilot.list_templates()`처럼 클래스로 부르는 정적 메서드도 그대로 동작(인스턴스로 부르면 그 인스턴스의 DB). `retrieve_context()`는 템플릿 조회까지 지정한 DB에서 실행
- `.env` 로딩 시점·위치 변경 — `import docpilot`이 패키지 설치 위치에서 위로 올라가며 `.env`를 찾던 것을, 설정값(API 키·`DOCPILOT_*`)을 처음 읽을 때 현재 작업 폴더 기준으로 한 번 읽도록 변경. 예전엔 editable 설치에서 다른 프로젝트가 docpilot 레포의 `.env`를 받아 쓰고, 전역 설치에서는 사용자 프로젝트의 `.env`를 찾지 못했음
- Claude Code 스킬 CLI(`docpilot_cli.py generate`)가 Claude·`ANTHROPIC_API_KEY`로 고정돼 있던 것을 `--llm`/`--model` 옵션과 `DOCPILOT_LLM`/`DOCPILOT_MODEL`로 제공자·모델을 고르도록 변경
- 비용 추정(`estimate_cost()`/`estimate_cost_from_content()`) 단가표를 Anthropic 가격표 2026-11-03 기준으로 갱신 — Claude 5 계열(Fable 5/5.1/5.2, Mythos 5.1/5.2, Opus 5/5.5, Sonnet 5/5.5, Haiku 5.5) 추가, Haiku 5.5는 요청당 입력 100K 토큰 초과 시 높은 단가 적용
- 단가표에 없는 모델(OpenAI·Gemini·Grok 포함)을 Sonnet 4.6 단가($3/$15)로 가정해 금액을 표시하던 것을, 금액을 계산하지 않고 "단가표에 없는 모델"로 표시하도록 변경. `llm="ollama"`는 $0으로 표시. 매퍼에서 모델명을 읽지 못하면 `claude-sonnet-4-6`으로 가정하던 것도 제거
- 지원 환경을 Windows 전용으로 명시 — 필수 의존성 `pyhwpx`가 `pywin32`(Windows 전용)를 요구해 Linux·macOS에서는 설치되지 않음. README 설치 절에 안내 추가, macOS 전용 안내(Claude Desktop 설정 경로·파일 접근 권한)와 macOS/Linux 경로 예시 제거, `pyproject.toml`에 `Operating System :: Microsoft :: Windows` 분류자 추가

### Fixed
- 템플릿 자동 생성(`generate_template()`, MCP `generate_template` 도구 포함)이 한글에서 저장한 실제 HWPX에서 "content.hml not found"로 실패하던 버그 — 예전 단일 파일 형식(`Contents/content.hml`, hwpml/2012 네임스페이스)만 읽었음. 이제 `Contents/section*.xml`과 문서가 쓰는 네임스페이스(한글은 2011)를 읽고, 제목 후보는 `header.xml`의 글자 서식(크기·굵기)과 스타일 이름("제목", "개요" 등)으로 판단. 표 안 문단의 글자가 바깥 문단 글자에 섞이던 것도 분리. 예전 형식도 계속 지원
- 실제 한글 .hwpx를 양식으로 쓰는 Reference Mode(`generate()`·`generate_from_content()`)에서 섹션 자리가 채워지지 않던 버그 — 자리 문단을 문서와 다른 네임스페이스·`run` 없는 구조(`p > t`)로 만들어 채우기 단계가 자리를 찾지 못했음(경고만 남음). 새 방식(위 Changed)은 원본 문단을 복제해 글자만 바꾸므로 문서의 네임스페이스·`p > run > t` 구조·서식 ID를 그대로 씀
- `.pdf`·`.txt`·`.md` 등을 양식으로 쓰는 Reference Mode에서 결과 문서에 내장 `report` 양식의 자리 10개(`{{보고서 제목}}` 등)가 채워지지 않은 채 남던 버그 — report를 베이스로 끝에 섹션을 덧붙였음. 이제 report의 서식만 쓰고 본문은 새로 만듦
- 쪽 설정(secPr)이 든 문서 첫 문단의 자리를 여러 줄 값으로 채우면 줄마다 쪽 설정이 복제돼 구역 정의가 중복되던 문제 — 둘째 줄 문단부터는 쪽 설정·단·머리말 같은 쪽 단위 컨트롤을 뺌
- README의 Reference Mode·템플릿 자동 생성 설명이 실제 동작과 다르던 문제 — "원본 구조·스타일 유지"라고 했지만 실제로는 원본(첫 샘플) 내용을 그대로 두고 끝에 섹션 자리를 덧붙였음 (이번 변경으로 설명과 동작을 함께 정리). 내장 템플릿 표의 `proposal`(실제 키는 사업 개요·추진 배경·추진 근거)·`minutes`·`report` 키 이름과 `list_templates()` 출력 예시도 실제 값으로 정정
- 내장 `report` 템플릿 설명(sidecar)이 실제 섹션과 다르던 문제("배경 및 목적·주요내용" → 본문 섹션 2개·표), MCP 서버 안내문의 `report`·`minutes` 날짜 키 이름이 실제 키와 다르던 문제
- README 비용 추정 출력 예시의 합계 오류 ($0.0498 → 실제 출력값 $0.0748)
- README MCP 도구 표에 `retrieve_context`가 빠져 있던 문제, MCP 설정 안내가 없는 `generate` 도구를 언급하던 문제
- 스킬 문서(SKILL.md)가 "RAG 검색이 `--data` 폴더로 제한되지 않는다"고 안내하던 문제 — v0.2.1부터 `--data` 폴더로 제한됨

## [0.2.6] - 2026-11-13

### Fixed
- PostgreSQL: `save_template()`이 항상 `UndefinedColumn`으로 실패하던 버그 — `template_records.embedding` 컬럼을 만들지 않았음. 기존 DB에는 다음 `DocPilot()` 생성 시 컬럼이 자동 추가됨
- PostgreSQL: 저장한 템플릿을 이름으로 찾지 못하던 문제 — 템플릿 검색이 미구현(항상 빈 결과)이었음. pgvector 유사도 + 이름·설명 부분 일치를 RRF로 병합하도록 구현
- PostgreSQL: 청크 벡터 검색(`mode="vector"`, 기본 `"hybrid"`, `generate()`의 RAG 검색)이 SQL 구문 오류로 실패하던 버그 — `:vec::vector` 캐스트가 바인딩 파라미터로 인식되지 않았음

## [0.2.5] - 2026-11-13

### Added
- `extract_placeholders(template)` 공개 함수 — 파일 경로 또는 내장/저장 템플릿 이름을 받아 `{{placeholder}}` 키 목록을 LLM 호출 없이 반환
- `client.create_tables(embedding_dim=...)`, `docpilot.search.embedding.embedding_dim(embed_fn)` — 벡터 테이블을 임베딩 함수의 실제 차원으로 생성

### Changed
- Gemini 기본 모델 `gemini-2.0-flash` → `gemini-3.6-flash` — 구 모델은 신규 발급 API 키/프로젝트에서 404(신규 사용자 미제공)로 막힘을 확인
- `DocPilot()`이 LLM 매퍼를 처음 필요할 때 생성 — API 키 없이도 `index()`/`search()`/`generate_template(use_llm=False)` 등 LLM을 쓰지 않는 작업이 동작. API 키 누락 오류는 생성 시점이 아니라 LLM을 처음 쓰는 시점에 `MappingError`로 발생 (지원하지 않는 `llm` 이름은 기존처럼 생성 시점에 거부)
- `DocPilot()`이 `embed_fn`의 실제 차원으로 벡터 테이블을 만들고, 기존 DB와 차원이 다르면 `SearchError`("임베딩 차원 불일치")를 발생. `dim` 속성이 없는 `embed_fn`(BGE·OpenAI·Voyage·사용자 정의)은 생성 시 한 번 호출해 차원을 측정
- 패키지 내부 구조 분리: `__init__.py`의 구현을 `pilot`/`assembly`/`template_resolver`/`placeholders`/`extras` 모듈로 이동. 공개 API와 기존 최상위 내부 이름(`_resolve_template_path`, `_extract_placeholders` 등)은 그대로 import 가능

### Fixed
- MCP 서버가 `DOCPILOT_LLM`과 무관하게 `ANTHROPIC_API_KEY`를 매퍼에 넘기던 버그 — openai/grok 등에서 잘못된 키가 사용됨
- 기본(768) 외 차원의 임베딩(bge-m3·OpenAI·Voyage·MiniLM 등)으로 인덱싱하면 차원 불일치로 실패하던 버그
- MCP `retrieve_context`가 `DOCPILOT_EMBED` 설정을 무시하고 항상 기본 임베딩을 쓰던 버그, 호출마다 임베딩 모델을 새로 로드하던 문제
- 인자 없이 `pytest` 실행 시 `scripts/test_real.py`까지 수집돼 세션 전체가 중단되던 문제 (`testpaths` 지정), 선택 extras 미설치 환경에서 매퍼·PDF 테스트가 실패하던 문제
- 템플릿 자동 생성 시 번호 매김 접두어(`1.`, `가.`, `제1장` 등)만 다른 제목이 서로 다른 섹션으로 인식되던 문제
- `pip install "smart-docgen[all]"`에 MCP 서버 의존성(`mcp[cli]`)이 빠져 있던 문제
- `DocPilot()` 직접 호출 시 `DOCPILOT_MODEL` 환경변수가 무시되던 버그 — MCP 서버(`mcp_server.py`) 경로에서만 읽히고 있었음. 이제 `model=` 인자를 생략하면 `DocPilot()`도 `DOCPILOT_MODEL`을 읽음
- DOCX 템플릿에서 Word가 서식 차이로 `{{key}}`를 여러 run으로 쪼개 저장한 경우, 플레이스홀더 추출 결과에 XML 태그가 섞여 섹션명이 깨지던 버그 — raw XML을 우선 검색하던 로직을 제거하고 항상 태그를 제거한 텍스트에서 추출하도록 변경

## [0.2.4] - 2026-07-27

### Added
- `DocPilot(temperature=...)` — 5개 LLM 제공자(Claude/OpenAI/Gemini/Grok/Ollama) 공통으로 샘플링 temperature 지정 가능. 미지정 시 제공자/모델 기본값 유지

## [0.2.3] - 2026-07-27

### Added
- `DocPilot(llm="ollama", num_ctx=...)` — Ollama 요청에 `num_ctx`를 실어 보내고, RAG/content로 조립된 프롬프트가 예상 토큰 기준으로 `num_ctx`를 초과하면 API 호출 전에 `ContextExceededError`로 즉시 차단 (기존엔 조용히 잘리거나 응답이 중간에 끊길 수 있었음)
- `RagMapper.map()`: `ContextExceededError` 발생 시 `top_k`를 절반씩 줄여 최대 2회 자동 재시도 (Ollama 사전 차단 + Claude/OpenAI/Gemini/Grok의 실제 API 거부 에러 양쪽 모두에 적용)
- Ollama 매퍼 기본 요청 타임아웃 180초 (`OllamaMapper(timeout=...)`로 조정 가능) — VRAM 부족 시 에러 없이 CPU로 전환되며 20~50배 느려지는 상황에 대한 안전장치

## [0.2.2] - 2026-07-24

### Added
- 로마자-한글 별칭 검색 — 인덱싱 시 문서 내 "에코플라스틱(Ecoplastic)" 같은 병기를 kiwipiepy 품사 태그 규칙으로 자동 추출해 전역 `term_aliases` 테이블에 저장(LLM 미사용). `search(mode="bm25"|"exact")`가 로마자 쿼리(`"eco"`)로도 한글 전용 청크를 검색하도록 쿼리를 확장. 구현: `docpilot.search.alias`
- `tests/test_embed_quality_bench.py`: 로컬 임베딩 모델 4종(MiniLM/e5-base/e5-large/bge-m3) 검색 품질 비교 벤치마크 — 15개 주제 클러스터 합성 코퍼스 기준 Recall@6/MRR/nDCG@6 측정, README에 결과 반영

### Fixed
- `morpheme.search()`가 순수 로마자 단독 쿼리(예: `"eco"`)에 대해 형태소가 0개 추출됐다는 이유로 무조건 `SearchError`를 던지던 버그 수정 — 별칭 확장 결과를 먼저 합친 뒤 빈 집합 여부를 판단하도록 순서 변경

## [0.2.1] - 2026-07-23

### Added
- MCP 서버에 RAG 검색 전용 도구(`retrieve_context`) 추가

### Fixed
- LLM 응답 truncation 원인 구분 (max_tokens 잘림 vs 그 외 JSON 파싱 실패)
- RAG 검색 `source_pattern` 경로 불일치로 검색 0건 반환되던 버그 수정
- HWPX 다중 섹션 빌드 미지원 버그 수정 (section0.xml 외 나머지 섹션도 채움)
- HWPX 불릿 `paraPr` 헤더 중복 생성 버그 수정
- DOCX 헤더/푸터(기본·첫 페이지·짝수 페이지) 플레이스홀더 미채움 버그 수정

## [0.2.0] - 2026-07-22

### Added
- 인덱싱/검색에 `collection` 태그 도입 — `index()`/`search()`/`generate()`에 `collection` 파라미터 추가, `SearchFilter.collection`으로 검색 범위를 특정 폴더(태그)로 제한 가능. 태그 미지정 시 기존과 동일하게 DB 전체를 대상으로 검색

### Fixed
- `suggest_extras()`가 제안하는 설치 명령이 옛 패키지명(`pip install "docpilot[...]"`)을 반환하던 버그 수정 → `smart-docgen[...]`
- `__version__`이 항상 `"0.0.0+unknown"`으로 표시되던 버그 수정 — `importlib.metadata.version("docpilot")`이 실제 배포명(`smart-docgen`)과 달라 조회에 항상 실패하고 있었음
- `exact.search()` 및 PostgreSQL Jaccard 폴백 검색이 실제 DB에서 `DetachedInstanceError`로 실패하던 버그 수정 — DB 세션의 `expire_on_commit` 기본값(`True`) 때문에 커밋 후 세션이 닫힌 뒤 ORM 객체 속성에 접근하면서 발생

### Changed
- **[Breaking]** MCP 콘솔 스크립트(실행 파일)명을 `docpilot-mcp` → `smart-docgen-mcp`로 변경. 기존에 `claude_desktop_config.json`의 `"command"`에 `docpilot-mcp`를 지정해둔 경우 `smart-docgen-mcp`로 직접 갱신해야 함 (자동 마이그레이션 없음)
- README의 MCP 서버 연결 예시(`claude_desktop_config.json`)의 `mcpServers` 키를 `docpilot` → `smart-docgen`으로 변경, 이에 맞춰 예시 프롬프트("smart-docgen 도구 목록 보여줘" 등)도 함께 수정
- MCP 서버의 등록 이름(FastMCP name)과 클라이언트에 노출되는 설명(instructions) 첫 문장을 `docpilot` → `smart-docgen`으로 변경
- `.env.example`, `pyproject.toml` 주석의 잘못된 pip 설치 예시(`docpilot[postgres]`, `pip install docpilot`)를 `smart-docgen`으로 수정

## [0.1.1] - 2026-07-21

### Changed
- README에서 라이브러리(제품)를 가리키는 서술을 `docpilot` → `smart-docgen`으로 통일. import 경로·`DocPilot` 클래스명·MCP 서버/명령어명 등 코드 식별자는 변경 없음

### Added
- CHANGELOG.md 추가

## [0.1.0] - 2026-07-21

### Added
- 최초 공개 릴리스 (PyPI: `smart-docgen`)
- 다양한 입력 소스 지원: TXT, MD, RST, CSV, HWPX, HWP, DOCX, PDF(OCR 폴백 포함)
- 다양한 출력 포맷 지원: HWPX, DOCX, PDF
- LLM 교체 가능한 통합 인터페이스: Claude, OpenAI, Gemini, Grok, Ollama
- 하이브리드 검색(RRF): 형태소(FTS5·BM25) + 벡터(sqlite-vec/pgvector) 검색 결합
- 임베딩 제공자 선택 지원: 기본(multilingual-e5-base 로컬), OpenAI, Voyage AI, BGE-M3, sentence-transformers
- 스타일 인식 생성(HWPX·DOCX): 플레이스홀더 위치의 서식을 분석해 LLM 프롬프트에 반영
- 템플릿 자동 생성(HWPX·DOCX): 샘플 문서에서 공통 섹션 구조 추출
- RAG 없이 생성하는 `generate_from_content` 지원
- MCP 서버(`docpilot-mcp`) 제공 — Claude Desktop 등에서 문서 변환·템플릿 조립 도구로 사용 가능

[Unreleased]: https://github.com/pjkwon/docpilot/compare/v0.2.6...HEAD
[0.2.6]: https://github.com/pjkwon/docpilot/compare/v0.2.5...v0.2.6
[0.2.5]: https://github.com/pjkwon/docpilot/compare/v0.2.4...v0.2.5
[0.2.4]: https://github.com/pjkwon/docpilot/compare/v0.2.3...v0.2.4
[0.2.3]: https://github.com/pjkwon/docpilot/compare/v0.2.2...v0.2.3
[0.2.2]: https://github.com/pjkwon/docpilot/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/pjkwon/docpilot/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/pjkwon/docpilot/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/pjkwon/docpilot/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/pjkwon/docpilot/releases/tag/v0.1.0
