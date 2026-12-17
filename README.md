# Advanced RAG Framework

문서를 등록하고 텍스트·음성으로 질문하면 작업 단계·사진·출처를 함께 제공하는 RAG 시스템입니다. Excel 작업표준(SOP), PDF 등 일반 문서를 대상으로 문서 권한·버전 관리와 검색·답변 품질 평가 기능을 제공합니다.

이 README는 **전체 구성과 소스 위치를 파악하고 필요한 기술 문서를 찾아가는 진입점**입니다. 세부 설계와 운영 절차는 아래 연결 문서에서 확인합니다.

## 처음 읽는 순서

1. [시스템 구성](#시스템-구성)과 [프로젝트 구조](#프로젝트-구조)에서 서비스 경계와 소스 위치를 확인합니다.
2. [요구사항 기준](docs/design/00_요구사항_기준_1차_v0.7.md)과 [결정사항·변경로그](docs/design/01_결정사항_변경로그.md)에서 업무 범위와 최신 결정을 확인합니다.
3. 작업 목적에 맞는 [기술 문서](#기술-문서-찾기)를 읽고, 개발 환경은 [개발 시작](#개발-시작)을 따릅니다.

실제 테이블·API·설정 이름은 코드를, 요구사항과 설계 변경은 변경로그를 먼저 확인합니다. 날짜가 있는 분석·보고서는 작성 시점의 기록입니다. 특히 설정과 Excel 처리 경로는 2026-12-16~17 변경 사항을 함께 확인합니다.

## 시스템 구성

```mermaid
flowchart LR
    U[Vue 프런트엔드] --> B[FastAPI 백엔드]
    B --> P[(PostgreSQL)]
    B --> Q[(Qdrant)]
    B --> D[Docling 파서 / OCR]
    B --> X[백엔드 Excel 추출기]
    B --> M[모델 서버: LLM / 임베딩 / Reranker]
    B --> V[음성 서비스: STT / TTS]
```

| 구성 | 역할 | 진입점 |
|---|---|---|
| 프런트엔드 | 채팅, 문서 관리, 권한·통계·평가 화면 | [main.js](adrag_frontend/src/main.js), [router/](adrag_frontend/src/router/) |
| 백엔드 | 인증·권한, 적재 작업, RAG 질의, 버전·평가 관리 | [main.py](adrag_backend/main.py), [app/](adrag_backend/app/) |
| PostgreSQL | 사용자·문서·권한·버전·작업·질의·평가 데이터 | [마이그레이션](adrag_backend/migrations/), [테이블 정의서](docs/design/03_테이블_정의서_현행_v1.0.md) |
| Qdrant | Dense·Kiwi BM25 sparse 벡터와 검색 payload | [vector_repository.py](adrag_backend/app/repositories/vector_repository.py) |
| Docling 파서 | 별도 서버에서 일반 문서 구조 파싱·표·OCR 처리 | [파서 README](docling-parser/README.md) |
| Excel 추출기 | Excel 구조·사진 추출과 검색용 데이터 생성 | [Excel 추출기 README](adrag_backend/excel_ingest/README.md) |
| 모델·음성 서버 | 답변 생성·임베딩·재정렬·음성 인식·합성 | [개발 모델 스크립트](vllm/app/), [GPU 배포 구성](deploy/gpu/) |

주요 처리 흐름은 다음과 같습니다.

- **문서 등록:** 업로드 → 적재 작업 → 파싱·청킹·사진 연결 → 임베딩 → PostgreSQL·Qdrant 저장
- **질의·답변:** 인증·권한 확인 → 질문 전처리 → 하이브리드 검색 → 재정렬 → 컨텍스트 구성 → 답변·출처·사진 → JSON 또는 SSE 응답
- **평가:** QA 생성·가져오기 → 검수·골드셋 확정 → 검색 또는 전체 RAG 평가 → 비교·내보내기

Excel 업로드는 `xlsx·xlsm·xltx·xltm·xls` 모두 백엔드 `excel_ingest`를 사용합니다. Docling 스프레드시트 경로와 `EXCEL_PARSE_MODE` 설정은 제거되었습니다. 도면은 별도 파이프라인으로 처리하며, 지원 범위와 후속 과제는 [도면 문서](docs/design/drawing/README.md)에서 확인합니다.

## 프로젝트 구조

```text
advanced-rag-voucher/
├── adrag_backend/             # FastAPI 백엔드
│   ├── main.py               # 앱 시작·종료 및 라우터 등록
│   ├── app/
│   │   ├── routes/           # 기능별 API
│   │   ├── services/         # 업무 로직·적재 작업·버전 관리
│   │   ├── graphs/           # LangGraph 질의 파이프라인·노드
│   │   ├── parsers/          # 일반 문서 로더·유형 판정·청킹
│   │   ├── ingest/           # Excel·도면 처리 및 저장 데이터 조립
│   │   ├── evaluation/       # 평가셋·지표·실행·일괄 질의
│   │   ├── repositories/     # PostgreSQL·Qdrant 데이터 접근
│   │   ├── clients/          # 모델·음성 서비스 호출
│   │   ├── core/             # 설정·객체 조립·HTTP·저장 경로
│   │   ├── interfaces/       # 주요 구현체의 Protocol 계약
│   │   ├── prompts/          # 답변 프롬프트·템플릿
│   │   ├── models/           # API·업무 데이터 모델
│   │   └── utils/            # 보안·인용·로그 등 공통 처리
│   ├── excel_ingest/         # Excel 전용 추출기·IR·CLI
│   ├── offline_evaluation/   # CLI 검색 평가·비교
│   ├── migrations/           # Alembic 스키마 변경 이력
│   ├── scripts/              # 초기화·이관·정합성 점검 도구
│   └── tests/                # 백엔드 테스트
├── adrag_frontend/
│   ├── src/
│   │   ├── views/            # 기능별 화면
│   │   ├── composables/      # 화면 상태·사용자 동작 처리
│   │   ├── components/       # 출처·사진·시트·도면 등 UI
│   │   ├── api/              # HTTP·SSE API 호출
│   │   ├── router/           # URL·로그인·역할별 진입 제어
│   │   └── stores/           # 인증 상태
│   └── tests/                # 프런트엔드 테스트
├── docling-parser/           # 독립 FastAPI 문서 파서
├── vllm/app/                 # 개발 모델 실행 스크립트
├── deploy/                   # 서버별 배포 구성(webwas·gpu·vector-db)
├── docs/
│   ├── requirements/         # 요구사항·기능 목록 원본
│   └── design/               # 설계·API 명세·운영 가이드
│       ├── drawing/          # 도면 설계·지원 범위
│       ├── mockups/          # 화면 목업
│       └── reports/          # 구현·변경·검증·배포 기록
├── docker-compose.dev.yml    # 개발 백엔드·PostgreSQL·Qdrant
├── docker-compose.yml        # 운영용 루트 Compose
└── .env.example              # 환경 설정 견본
```

### 코드를 읽는 출발점

| 확인할 내용 | 시작 위치 |
|---|---|
| 질의 실행·그래프 분기 | [rag_service.py](adrag_backend/app/services/rag_service.py) → [rag_graph.py](adrag_backend/app/graphs/rag_graph.py) → [nodes/](adrag_backend/app/graphs/nodes/) |
| 적재 작업·단계별 처리 | [ingest_jobs.py](adrag_backend/app/services/ingest_jobs.py), [ingest_pipeline.py](adrag_backend/app/services/ingest_pipeline.py) |
| Excel 처리 조립 | [file_router.py](adrag_backend/app/ingest/file_router.py) → [excel_pipeline.py](adrag_backend/app/ingest/excel_pipeline.py) → [excel_ingest/](adrag_backend/excel_ingest/) |
| 환경 설정·관리자 실행 설정 | [config.py](adrag_backend/app/core/config.py), [runtime_settings.py](adrag_backend/app/core/runtime_settings.py) |
| 구현체 조립·호출 계약 | [container.py](adrag_backend/app/core/container.py), [interfaces/](adrag_backend/app/interfaces/) |
| 화면과 API 연결 | [views/](adrag_frontend/src/views/) → [composables/](adrag_frontend/src/composables/) → [api/](adrag_frontend/src/api/) |

## 기술 문서 찾기

### 요구사항·화면·API·데이터

| 목적 | 문서 |
|---|---|
| 1차 범위·업무 시나리오·완료 기준 | [요구사항 기준](docs/design/00_요구사항_기준_1차_v0.7.md), [요구사항 원본](docs/requirements/) |
| 최신 결정·범위 변경·미결 사항 | [결정사항·변경로그](docs/design/01_결정사항_변경로그.md), [미결 이슈](docs/design/06_미결_이슈_목록.md) |
| 화면·API 식별자와 챗봇 연동 | [화면·API ID 목록](docs/design/02_화면_API_ID_목록.md), [프런트 연동 명세](docs/design/07_프런트_연동_명세_챗봇.md) |
| 테이블·컬럼·관계와 스키마 변경 | [현행 테이블 정의서](docs/design/03_테이블_정의서_현행_v1.0.md), [Alembic 이력](adrag_backend/migrations/) |
| 실제 실행 중인 API 계약 | [로컬 Swagger UI](http://localhost:8081/docs) — 개발 백엔드 실행 필요 |

### 아키텍처·검색·설정

| 목적 | 문서 |
|---|---|
| 모듈 경계·의존성·구현체 교체·HTTP 연결 | [모듈화·컨테이너·인터페이스 분석](docs/design/RAG_모듈화_컨테이너_인터페이스_구조분석_20261109.md) |
| 질문 전처리·하이브리드 검색·재정렬 | [검색 로직 설명](docs/design/RAG_검색로직_설명자료_20261111.md), [검색 파이프라인 도식](docs/design/RAG_검색파이프라인_정리.html) |
| 환경별 설정·내부 기본값·관리자 설정 구분 | [설정 정비 결과](docs/design/reports/config-refactoring.md), [.env.example](.env.example), [운영 설정 목록](deploy/운영설정_목록.md) |
| 평가 해석·GPU 구성·pgvector 비교 근거 | [구현 현황·평가·GPU·pgvector 분석](docs/design/RAG_구현현황_평가_GPU_pgvector_비교분석_20261109.md) |

검색 후보 수·임계값 등은 코드 기본값과 관리자 런타임 설정을 함께 확인합니다. 과거 문서의 설정 키나 모델·포트·성능 수치를 사용하기 전에 최신 변경로그와 실행 구성을 대조합니다.

### 문서 적재·사진·버전·도면

| 목적 | 문서 |
|---|---|
| 일반 문서 파싱·OCR 서버 실행 | [Docling 파서 README](docling-parser/README.md) |
| Excel 추출·적재·검색·사진 연결 | [Excel 추출기 README](adrag_backend/excel_ingest/README.md), [전체 흐름 분석](docs/design/엑셀_적재_검색_사진_흐름_분석_v1.0.md) |
| Excel 전용 경로 통합·제거된 API와 설정 | [Excel 처리 경로 정리](docs/design/reports/excel-ingest-cleanup.md) |
| 일반 Excel 자동 분기·PDF 헤더 보존 | [일반 Excel 분기](docs/design/reports/excel-general.md), [PDF 후처리 변경](docs/design/reports/pdf-postprocess-heading.md) |
| 흐름도 보강·검색·답변 연결 | [흐름도 처리 흐름](docs/design/reports/flowchart-vlm-process-flow-20261201.md) |
| 답변 사진과 출처의 연결 기준 | [출처 기준 사진 전환](docs/design/reports/answer-images-citation-source.md), [사진 ID·청크 연결 분석](docs/design/사진ID_청크연결_분석_v1.0.md) |
| 이전 버전 복원·화면 API | [백엔드 설계](docs/design/문서_이전버전_복원_백엔드_최종설계_v1.1.md), [화면별 API 명세](docs/design/문서_이전버전_복원_화면영역별_API_명세_v1.1.md) |
| DWG/DXF 처리·저장·지원 범위 | [도면 문서 진입점](docs/design/drawing/README.md) |
| 업로드 원본·추출물 저장 위치 | [저장 위치 정리](docs/design/reports/업로드파일_저장위치_정리_20261210.md) |

### 평가·음성·운영

| 목적 | 문서 |
|---|---|
| 평가 데이터 저장 위치·조회·작업 절차 | [품질평가 조회 가이드](docs/design/reports/데이터%20품질평가_저장위치_조회가이드_작업표준절차_20261210.md) |
| CLI 검색 비교·골든셋·결과 분석 | [오프라인 평가 README](adrag_backend/offline_evaluation/README.md) |
| 평가 지표와 구현 코드 대응 | [AI+ 평가지표·소스코드 매핑](docs/design/AI+인증_평가지표_소스코드_매핑.md) |
| 일괄 질의 평가 | [일괄 질의 설계](docs/design/reports/eval-batch-query-design-v1.0.md) |
| 음성 질문·전사 처리 | [STT 처리 흐름](docs/design/reports/stt-process-flow.md) |
| 서버별 구성·배포·수정 반영 | [서비스 구성도](docs/design/운영_서비스구성도_nginx_v1.0.md), [서버별 배포](docs/design/운영배포_가이드_서버별_v1.1.md), [수정 배포 절차](docs/design/운영배포_수정배포_가이드_v1.1.md) |
| 운영 정합성 점검 | [Qdrant 미등록 데이터 정리](docs/design/운영_Qdrant_미등록데이터_정리_절차_v1.0.md), [운영 자체 검증](deploy/webwas/chatbot/selfcheck/운영_자체검증_실행_절차.md) |
| 변경별 구현·검증·배포 기록 | [작업 보고서 목록](docs/design/reports/) |

## 개발 시작

Docker·Docker Compose와 프런트엔드 실행용 Node.js·npm이 필요합니다. 개발 Compose는 **백엔드·PostgreSQL·Qdrant**를 실행합니다. 모델·Docling·음성 서비스와 프런트엔드는 별도로 준비합니다.

아래 명령은 저장소의 WSL 개발 환경에 맞춘 `docker-compose` 표기입니다. Compose 플러그인을 사용하는 환경에서는 `docker compose`로 실행합니다.

### 1. 환경 설정

저장소 루트에서 환경 파일을 준비합니다. 기존 `.env`가 있으면 현재 설정을 유지하고 견본과 비교합니다.

```bash
cp .env.example .env
```

[.env.example](.env.example)의 필수값을 채우고 DB·Qdrant·모델·파서 연결 설정을 확인합니다. 환경변수로 지원하는 키는 견본을 기준으로 합니다. 내부 기본값은 `.env`로 변경할 수 없으며, 검색 튜닝값은 허용된 관리자 런타임 설정으로 조정합니다. 자세한 구분은 [설정 정비 결과](docs/design/reports/config-refactoring.md)를 확인합니다.

개발 관리자 자동 생성을 사용하려면 `DEV_BOOTSTRAP_ADMIN`, `DEV_BOOTSTRAP_ADMIN_ID`, `ADMIN_PASSWORD`를 설정합니다. 비밀번호는 10자 이상이어야 하며 활성 관리자가 없을 때 생성됩니다. `.env`와 인증 정보는 저장소에 포함하지 않습니다.

### 2. 백엔드·DB 실행

```bash
docker-compose -f docker-compose.dev.yml up -d --build
docker-compose -f docker-compose.dev.yml logs -f backend
```

백엔드는 시작할 때 `init_database.py`로 Alembic 마이그레이션을 적용합니다. [상태 확인](http://localhost:8081/health)과 [API 문서](http://localhost:8081/docs)에서 기동을 확인합니다.

### 3. 프런트엔드 실행

[Vite 설정](adrag_frontend/vite.config.js)의 `API_PROXY_TARGET`에 사용할 백엔드 주소를 프런트엔드 환경 설정으로 지정한 뒤 별도 터미널에서 실행합니다.

```bash
cd adrag_frontend
npm install
npm run dev
```

개발 서버의 기본 포트는 **3001**입니다. 실제 접속 URL은 시작 로그에서 확인합니다.

### 4. 개발 검증

백엔드 테스트에는 별도 PostgreSQL 테스트 DB가 필요합니다. `TEST_DATABASE_URL` 또는 테스트 DB 설정을 준비하고 동일한 테스트 DB에는 pytest를 하나씩 실행합니다.

```bash
cd adrag_backend
pytest -q -m "not e2e and not voice"
```

프런트엔드 빌드 확인:

```bash
cd adrag_frontend
npm run build
```

E2E·음성 테스트는 실행 중인 관련 서비스와 별도 설정이 필요합니다. 운영 배포는 [서버별 배포 가이드](docs/design/운영배포_가이드_서버별_v1.1.md)와 [수정 배포 절차](docs/design/운영배포_수정배포_가이드_v1.1.md)를 따릅니다.

## 라이선스

MIT
