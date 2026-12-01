---
name: docpilot-tools
description: docpilot 라이브러리를 이용한 문서 포맷 변환(hwp/hwpx/docx) 및 플레이스홀더 템플릿 기반 문서 생성. "hwp를 docx로 바꿔줘", "hwpx로 변환해줘", "이 데이터로 이 템플릿 채워서 문서 만들어줘" 같은 요청에 사용.
---

이 스킬은 `docpilot` 파이썬 라이브러리를 감싼 CLI(`docpilot_cli.py`, 이 스킬과 같은 폴더에 있음)를 실행해서
문서 포맷 변환과 템플릿 기반 문서 생성을 한다. 직접 `import docpilot`을 시도하지 말고, 반드시 아래 CLI를 Bash로 실행할 것.

| 서브커맨드 | 하는 일 | LLM API 키 |
|---|---|---|
| `convert` | hwp/hwpx/docx 포맷 변환 | 불필요 |
| `describe` | 템플릿의 정확한 섹션 키·규칙·예시를 JSON으로 출력 | 불필요 |
| `retrieve` | 데이터 폴더에서 템플릿 섹션과 관련된 청크만 검색해 출력 | 불필요 |
| `fill` | 내가 작성한 섹션 내용(JSON)을 템플릿에 채워 문서 파일 생성 | 불필요 |
| `generate` | 패키지가 LLM API를 직접 호출해 내용 작성부터 문서 생성까지 | **필요 (과금)** |

## 실행 환경 — 어떤 python을 쓸지 먼저 판단할 것

`docpilot`이 import 가능한 인터프리터를 찾아야 한다. 이 스킬 폴더 자체는 어느 프로젝트에 복사돼도 동작해야
하므로 경로를 하드코딩하지 말고 아래 순서로 판단한다:

1. **이 스킬이 docpilot 레포 자체 안에 있는 경우** (`docpilot/` 소스와 `.venv/`가 현재 프로젝트 루트에 있음):
   프로젝트 루트의 `.venv/Scripts/python.exe`를 쓴다 (smart-docgen은 Windows 전용).
2. **그 외의 경우** (다른 프로젝트에 `pip install git+https://github.com/pjkwon/docpilot.git`로
   설치해서 이 스킬 폴더만 복사해온 경우): 그 프로젝트에서 활성화된/기본 `python`을 쓴다.
3. 실행 전에 `<python> -c "import docpilot"`으로 import 가능 여부를 먼저 확인한다. 실패하면
   `pip install git+https://github.com/pjkwon/docpilot.git`로 설치가 필요하다고 사용자에게 안내하고 멈출 것 — 임의로 설치를 진행하지 말 것.

찾은 인터프리터로 이렇게 실행한다 (`<python>`, `<skill_dir>`은 위에서 판단한 값):

```
<python> <skill_dir>/docpilot_cli.py <command> ...
```

## 1. 문서 포맷 변환 — `convert`

한컴오피스 COM 자동화로 파일 포맷을 바꾼다. LLM 호출 없음, Windows + 한컴오피스 설치 환경 전용.

```bash
<python> <skill_dir>/docpilot_cli.py convert <source> [--output PATH]
```

지원 방향:
- `.hwp` / `.hwpx` → `.docx`
- `.hwp` → `.hwpx`

**미지원**: `.docx` → `.hwpx`. 일부 한컴오피스 설치 환경에서 COM `Open()`이 DOCX를 가져오지 못하는 문제가 재현되어 보류 중이다 (원인 불명, 레포 README의 "알려진 이슈" 참고). 이 조합을 요청받으면 스크립트가 시도 없이 바로 실패 메시지를 낸다 — 사용자에게 한글 GUI에서 파일 > 열기로 직접 열어 다른 이름으로 저장하라고 안내할 것.

`--output` 생략 시 같은 폴더에 같은 이름으로, 기본 반대 포맷(`.hwp`/`.hwpx`→`.docx`, `.hwp`→`.hwpx`)으로 저장된다.

## 2. 템플릿 기반 문서 생성 — 기본: describe → (retrieve) → 직접 작성 → fill

**문서 생성 요청은 기본적으로 이 흐름을 쓴다.** 내용은 내가(에이전트) 데이터를 읽고 직접 쓰고, CLI는 템플릿
구조 확인·검색·파일 조립만 한다. API 키가 필요 없고 과금도 없다.

`--template`은 `.hwpx`/`.docx`/`.pdf` 파일 경로 또는 내장 템플릿 이름(`report`/`gonmun`/`minutes`/`proposal`, 전부 HWPX).

**1단계 — 템플릿 구조 확인**

```bash
<python> <skill_dir>/docpilot_cli.py describe <템플릿>
```

JSON이 출력된다. `sections[].name`이 fill에 넘길 **정확한 키**다 (예: `"작성일: YYYY년 MM월 DD일"`처럼 키 자체에
형식 설명이 붙어 있을 수 있으니 그대로 복사할 것). `rule`·`description`은 섹션별 작성 규칙, `style_hint`는 분량
가늠용 서식, `instructions`는 문서 전체 작성 지침이다. `is_list`가 true면 목록 섹션(`group_max`는 템플릿 슬롯 수,
더 많거나 적어도 자동으로 행이 조정됨), `optional`이 true면 내용이 없을 때 `""`로 둬도 된다. `example`은 fill에
넘길 JSON 모양이다.

템플릿에 `{{플레이스홀더}}`가 하나도 없으면 describe가 실패한다 — 이 경우는 구조 추론에 LLM이 필요하므로
사용자에게 알리고 `generate`(3번)를 쓸지 물어볼 것.

**2단계 — 데이터 읽기**

데이터 폴더가 작으면 파일을 직접 읽는다. 크거나 HWP/PDF 등 직접 읽기 어려운 형식이 섞여 있으면:

```bash
<python> <skill_dir>/docpilot_cli.py retrieve --data <데이터폴더> --template <템플릿> [--top-k 10] [--reindex]
```

폴더를 인덱싱하고 템플릿 섹션과 관련된 청크만 형태소+벡터 하이브리드 검색으로 골라 출력한다. 처음 실행하면
임베딩 모델(약 560MB)을 내려받고, 폴더가 크면 인덱싱에 시간이 걸린다. `--top-k`는 짧은 문서(공문·회의록)는
5 안팎, 긴 문서(보고서·제안서)는 15~20.

**3단계 — 섹션 내용 작성 후 JSON 파일로 저장**

describe의 규칙·지침을 지켜 각 섹션 내용을 쓰고, `{"섹션명": "내용", ...}` 형태로 UTF-8 JSON 파일에 저장한다
(파일 쓰기 도구로 만들 것 — 셸 echo는 따옴표·인코딩 문제가 생기기 쉽다). 목록 섹션은 문자열 배열 또는 줄바꿈으로
구분한 문자열. 데이터에 없는 사실을 지어내지 말 것.

**4단계 — 문서 파일 생성**

```bash
<python> <skill_dir>/docpilot_cli.py fill --template <템플릿> --sections <섹션.json> [--output <출력경로>]
```

- `--output`의 확장자가 출력 형식을 결정 (`.hwpx`/`.docx`/`.pdf`). **생략 시** 사용자의 '문서' 폴더(OneDrive 등으로 옮겨져 있으면 그 위치)의 `docpilot_YYYYMMDD_HHMMSS.<ext>` (ext는 템플릿이 `.docx`/`.pdf`면 그것, 그 외(내장 템플릿 포함)는 `.hwpx`).
- 키가 빠졌거나 템플릿에 없는 키가 있으면 문서를 만들지 않고 "누락된 필수 섹션 / 템플릿에 없는 키"를 알려준다 — JSON을 고쳐 다시 실행할 것.
- `--sections -`로 주면 표준입력에서 JSON을 읽는다.

## 3. 패키지가 LLM으로 직접 생성 — `generate`

사용자가 **특정 LLM(제공자·모델)으로 생성하길 원하거나, 패키지의 RAG 생성 결과를 원한다고 명시했을 때만** 쓴다.
실제 LLM API를 호출한다(과금됨, Ollama 제외).

```bash
<python> <skill_dir>/docpilot_cli.py generate --data <데이터폴더> --template <템플릿> [--output <출력경로>] \
    [--llm claude|openai|gemini|grok|ollama] [--model <모델명>] \
    [--reindex] [--extra-instructions "지침"] [--instructions-doc <경로>] [--top-k 10] \
    [--reference-mode style|layout]
```

- `--llm` / `--model`: 사용자가 특정 제공자·모델을 요청했을 때만 지정한다. 생략하면 `DOCPILOT_LLM`/`DOCPILOT_MODEL` 또는 기본값(claude, 제공자 기본 모델)을 쓴다.
- 제공자별로 키가 필요하다: `claude`→`ANTHROPIC_API_KEY`, `openai`→`OPENAI_API_KEY`, `gemini`→`GEMINI_API_KEY`, `grok`→`XAI_API_KEY`, `ollama`→키 불필요(로컬 서버). 값을 찾는 곳은 ① 셸에 설정된 OS 환경변수(우선), ② CLI 실행 시점의 현재 작업 디렉터리와 그 상위 폴더에서 처음 찾은 `.env`.
- 키가 둘 다 없으면 **직접 `.env`를 만들거나 키를 추측하지 말고** 사용자에게 어떻게 설정할지 물어볼 것. 확인은 존재 여부만 하고 키 값 자체를 출력하지 말 것.
- 템플릿에 `{{플레이스홀더}}`가 하나도 없으면 Reference Mode로 동작 — 그 문서로 임시 템플릿을 만든 뒤 생성한다. `--reference-mode`로 방식을 고른다:
  - `style`(기본): 원본의 글꼴·문단 서식·쪽 설정으로 **새 문서**를 만든다. LLM이 원본 내용에서 섹션 이름을 추론(호출 1회 추가)하고 섹션마다 제목 + 내용을 넣는다. 원본 내용은 남지 않는다. .pdf/.txt 원본은 내장 `report` 양식 서식으로 .hwpx를 만든다.
  - `layout`: **원본 배치 유지** — 원본의 문서 제목·작성일·섹션 제목은 그대로 두고 각 섹션 제목 아래 본문(표 포함)만 새 내용으로 바꾼다. 추론 호출 없음. .hwpx/.docx 원본만 가능하고, 원본에서 제목(14pt 이상 굵은 글씨 또는 "제목"·"개요" 스타일)을 못 찾으면 실패한다.
  - 사용자가 "이 문서 형식대로", "이 양식 그대로 내용만 바꿔서"처럼 원본 배치를 원하면 `layout`, 그 외엔 기본값을 쓴다. 머리 부분(제목·작성일)은 `layout`에서 원본 글자 그대로 남는다는 점을 알려줄 것.
- 템플릿이 `.docx`이고 `--output`이 `.hwpx`면 내부적으로 자동 변환 후 진행한다 (Windows + 한컴오피스 필요, 위 "미지원" 이슈가 있으면 여기서도 실패할 수 있음).
- 데이터 폴더는 매 호출 시 자동 인덱싱된다 (변경분만, `--reindex`로 강제 가능).

## 주의사항

- **DB는 프로젝트끼리 공유된다.** `retrieve`·`generate`는 기본적으로 `~/docpilot.db` 하나를 모든 프로젝트가 같이 쓴다. 검색 범위는 이번 `--data` 폴더의 문서로 제한되므로 다른 프로젝트 문서가 결과에 섞이지는 않지만, 인덱싱된 내용은 이 파일 하나에 계속 쌓인다. 프로젝트별로 분리하려면 `DOCPILOT_DATABASE_URL` 환경변수를 프로젝트마다 다르게 지정할 것.
- `generate`만 API 비용이 발생한다. 사용자가 비용에 민감해 보이면 먼저 언급할 것.
- 모든 서브커맨드는 실패 시 exit code 1과 `[오류]`/`[실패]`/`[미지원]` 접두사가 붙은 메시지를 stdout에 출력한다. 그대로 사용자에게 전달하면 된다.
- 이 스킬은 `docpilot` 패키지에 종속적이다 — 실행할 환경에 `docpilot`이 import 가능해야 한다(이 레포 자체의 `.venv`이거나, `pip install git+https://github.com/pjkwon/docpilot.git`로 설치한 다른 환경).
