# 서비스 설정값 정비 — 2026-12-16

관련: 요구사항 `docs/design/configuration_refactoring_requirements.md`(AC-01~AC-10, 7절 보완), 변경로그 D-31

## 1. 요약

설정 필드 214개가 모두 `.env`·환경 변수로 바뀔 수 있던 구조를 세 종류로 나눴다.

| 분류 | 개수 | 관리 위치 | `.env`로 변경 |
|---|---|---|---|
| ① 환경별 설정 | 47 (`Settings` 37 + `DatabaseSettings` 10), 그중 필수 22 | `.env` | 가능(필수는 없으면 기동 실패) |
| ② 운영 조정값 | 9 (서버 처리 용량·청킹·진단 로그) | `.env` 선택, 기본값 = 운영 값 | 가능 |
| ③ 내부 기본값 | 150 (검색 튜닝값 14개 포함, 이 14개는 관리자 런타임 설정으로만 조정) | `app/core/config.py`의 `internal(...)` | 불가(남아 있으면 이름만 경고) |
| 삭제 | 13키(필드 9 + 코드에 없던 이전 키 4) | `REMOVED_ENV_KEYS` | 불가(남아 있으면 이름만 경고) |

- 운영 `.env`가 코드 기본값과 다르게 덮던 기능 키는 **운영 값을 코드 기본값으로 올렸다**.
- **12-17 보완(사용자 결정)**: dev에서 시험하던 결정 대기 값 14개와 `HYBRID_RRF_K`는 **dev 검증값을 기본값으로 고정**했다. 가드레일 보완 7개(켬·`normalized`), `KIWI_BM25_ENCODER_VERSION=kiwi-bm25-v3`(운영 v1 → v3), `HYBRID_RRF_K=20`, `DENSE_ORIGINAL_QUERY_SHARE=0.5`, `EXCEL_GENERAL_MODE=auto`가 대상이고, 나머지 4개(`QUERY_TYPE_PROFILE` 등)는 dev·운영 값이 같다. 이 10개 값은 운영 동작을 바꾼다(3.1, 4절).
- **12-17 보완 2**: 검색 튜닝값 14개(`CANDIDATE/RERANKER/CONTEXT_TOP_K`, `RELEVANCE_THRESHOLD`, `FALLBACK_RELEVANCE_THRESHOLD`, `HYBRID_RRF_K`, `BM25_K1/B`, `SOFT_BOOST_*` 4개, 힌트 낱말 2개)도 내부 기본값으로 옮겼다. 기본값은 바뀌지 않았고(dev·운영 실효 설정 차이 0), 운영 중 조정은 관리자 런타임 설정 API(`/api/admin/settings`, 허용 키 그대로)로만 한다.
- 우선순위: **관리자 런타임 설정(`tb_app_settings`, 검색 튜닝값만) > 환경 변수 > `.env`(`../.env` → `.env`) > 필드 기본값**. 내부 기본값은 환경 변수·`.env` 단계에서 걸러진다(`_ExternalOnlySource`). 생성자 인자(테스트·평가 코드)는 그대로 허용한다.
- 조기 검증: 필수 누락·잘못된 선택지·범위 밖 수치는 `ConfigurationError`("필수 설정 누락: …" / "잘못된 설정값: KEY: 사유")로 기동을 멈춘다. 입력값이 들어 있는 pydantic 원본 오류는 감춘다.
- 모듈의 환경 변수 직접 읽기를 없앴다: `docling_loader`(파서 주소·키·회신 주소·전달 방식), `parser_resource_puller`(파서 주소·키), 로거 보관 일수. 남은 직접 읽기는 Settings 이전에 필요한 `LOG_LEVEL`·`LOG_PATH`(로거)와 dev 부트스트랩(`DEV_*`·`ADMIN_PASSWORD`, `init_database.py`)뿐이다.

## 2. 변경 파일

| 파일 | 내용 |
|---|---|
| `adrag_backend/app/core/config.py` | 세 구역 재구성, `internal()`·`_ExternalOnlySource`·`REMOVED_ENV_KEYS`·`find_ignored_env_keys`·`load_settings`·`ConfigurationError`, 문자열 선택지 `Literal`·수치 범위 검증, 기본값 11개를 운영 값으로 변경, 로그 보관 일수 상수 |
| `adrag_backend/app/utils/log/log.py` | `LOG_RETENTION_DAYS`·`LOG_ERROR_RETENTION_DAYS` 환경 변수 대신 상수 |
| `adrag_backend/app/parsers/loaders/docling_loader.py` | 모듈 수준 환경 변수 읽기 4개 삭제 → 설정 객체(`backend_callback_url`·`resource_delivery` 포함) |
| `adrag_backend/app/services/parser_resource_puller.py` | 파서 주소·키를 설정 객체에서 읽음 |
| `adrag_backend/app/repositories/app_settings_repository.py` | 런타임 허용 키에서 provider 3종 삭제, 허용 키가 아닌 저장 행은 무시 |
| `adrag_backend/app/core/storage_paths.py` | `CHUNK_OUTPUT_DIR`·`INGEST_QUEUE_DIR` 삭제 반영(설명) |
| `adrag_backend/main.py` | 기동 시 무시 키 경고(`event=config_ignored_keys`, 이름만) |
| `adrag_backend/scripts/eval_excel_retrieval.py` | 내부 기본값이 된 `EXCEL_PARSE_MODE` 환경 변수 설정 삭제 |
| `adrag_backend/tests/test_config_settings.py` (새 파일) | 설정 테스트 14개(AC-10) |
| `docker-compose.dev.yml`, `docker-compose.yml` | `environment:`의 `.env` 재나열 삭제(서비스 이름 주소·포트·TZ만) |
| `.env.example`, `deploy/webwas/opt/yest/chatbot/.env.example` | 새 분류로 다시 작성 |
| 루트 `.env`(dev, 저장소 제외) | `.env.example` 구조로 재정렬, 무시 키 삭제(4절) |
| `docs/design/운영배포_가이드_서버별_v1.1.md` | `.env` 확인 표 갱신 |
| `docs/design/configuration_refactoring_requirements.md` | 7절 보완(현황·기준·우선순위·검증·산출물·범위 밖·결정) |
| `docs/design/01_결정사항_변경로그.md` | D-31 |

## 3. 완료 기준 충족 근거

### 3.1 실효 설정 동일성 (AC-06·AC-08)

변경 전후로 같은 `.env`를 읽어 필드별 값 해시(sha256 앞 16자리, 값 원문은 저장하지 않음)를 비교했다. 셸 환경 변수는 지우고 비교했다.

| `.env` | 사라진 필드 | 새 필드 | 값이 바뀐 필드 |
|---|---|---|---|
| 운영(`deploy/webwas/opt/yest/chatbot/.env`) | 9(삭제 키) | `BACKEND_CALLBACK_URL` | 10(12-17 보완, 의도한 변경): 가드레일 6개(`GUARDRAIL_CORPUS_VOCAB_TTL_SEC`는 값이 같아 제외), `KIWI_BM25_ENCODER_VERSION` v1→v3, `HYBRID_RRF_K` 60→20, `DENSE_ORIGINAL_QUERY_SHARE` 균등→0.5, `EXCEL_GENERAL_MODE` off→auto. 12-16 1차 정비만으로는 0 |
| dev(루트 `.env`) | 9(삭제 키) | `BACKEND_CALLBACK_URL` | 2: `FLOW_CHUNK_FILTER_ENABLED` false→true, `DRAWING_MAX_UPLOAD_MB` 100→60 (dev `.env`에 없던 키가 운영 값으로 맞춰짐, 의도한 변경) |

1차 정비(12-16)만으로는 운영 실효 설정이 같았다. 12-17 보완의 10개 값은 dev에서 이미 쓰고 있는 값이므로 dev 실효 설정은 1차 정비 때와 같다. 운영에서는 이 값들로 검색·가드레일·일반 엑셀 적재가 바뀐다. 따라서 운영 반영 뒤 Gold Set으로 확인하는 것을 권장한다(dev에서는 같은 값으로 이미 사용 중).

### 3.2 회귀 테스트 (AC-06)

`python -m pytest tests -m "not e2e and not voice" --continue-on-collection-errors`(dev `.env` 정리 후), 36분.

| 실행 | 통과 | 실패 | 건너뜀 | 오류 |
|---|---|---|---|---|
| 기준선(12-15, 작업 전) | 978 | 35 | 24 | 14 |
| 이번 작업 후 | **987** | **35** | 38 | **14** |

- 실패·오류 49건은 모두 기준선 목록(`baseline_g0_fail.txt`)에 있는 기존 문제다. **새 실패 0건.** 통과 +9는 새 설정 테스트 14개 등.
- 첫 번째 전체 실행에서는 오류 104건이 났지만, 대부분 conftest의 "테스트 DB에 업무 테이블이 없습니다" 연쇄 오류였다. 해당 파일을 따로 돌리면 통과했고, 두 번째 전체 실행에서는 재현되지 않았다(실행 순서·DB 상태 문제). 그 실행에서 이번 변경 때문에 난 실패는 `test_storage_paths::test_settings_defaults`(삭제한 필드 검사) 1건이었고, 테스트를 새 구조에 맞게 고쳤다.
- `test_document_version_restore`의 실패는 11-20 부서 기준 권한 변경 때문에 생긴 403 응답이다. 설정 변경과는 관계없다.

### 3.3 설정 테스트 (AC-10) — `tests/test_config_settings.py` 14 passed

| 테스트 | 확인 내용 |
|---|---|
| `test_required_values_load_with_defaults` | 필수값만으로 기동, 운영 값으로 올린 기본값 |
| `test_missing_required_lists_key_names_only` | 누락 키 이름 목록, 비밀값이 메시지에 없음 |
| `test_invalid_value_fails_fast_without_value_in_message` (5개) | 잘못된 BM25 버전·가드레일 모드·RRF 표·차원 0·비중 1.5 |
| `test_internal_values_ignore_env_and_dotenv` | 내부 기본값은 환경 변수·`.env`로 안 바뀜 |
| `test_internal_values_accept_constructor_arguments` | 생성자 인자로는 바뀜(테스트·평가 경로 유지) |
| `test_restore_requires_retention_even_with_constructor_arguments` | 복원·보존 정합성 검사 유지 |
| `test_priority_env_over_dotenv_over_default` | 환경 변수 > `.env` > 기본값 |
| `test_runtime_settings_override_env` | 런타임 설정 > `.env` |
| `test_find_ignored_env_keys_reports_names_only` | 무시 키 이름만, 정상 키·`LOG_LEVEL` 제외 |
| `test_internal_and_external_fields_do_not_overlap_runtime_keys` | 런타임 허용 키는 모두 외부 필드 |

### 3.4 완료 조건별

| ID | 근거 |
|---|---|
| AC-01 | 미사용 9필드·이전 키 4개 삭제(5절), 중복 정의 정리(`docling_loader` 모듈 상수, 로거 보관 일수, compose 재나열) |
| AC-02 | `.env`로 바꿀 수 있는 키 214 → 56(① 47 + ② 9) |
| AC-03 | 내부 기본값 150개는 `config.py` 한 곳에만 정의, 운영 값 기준 |
| AC-04 | 설정으로 고르던 분기 중 운영에서 바꾸지 않는 것은 내부 상수로 고정(코드 경로 삭제는 다음 단계, 6절) |
| AC-05 | 모든 모듈이 `get_settings()`·`get_runtime_settings()`·`get_database_settings()`만 참조(예외 2건은 1절) |
| AC-06 | 3.1·3.2 |
| AC-07 | `.env.example` 2종·운영 가이드·이 보고서 |
| AC-08 | compose `environment:` 재나열 삭제, 모듈 환경 변수 직접 읽기 삭제, 운영 값과 코드 기본값 일치 |
| AC-09 | `config.py` 머리말과 `.env.example` 머리말에 역할·우선순위 명시 |
| AC-10 | 3.3 |

## 4. 운영 반영 절차 (사용자 실행)

1. 백엔드 소스를 평소 절차대로 배포한다. 운영 `.env`는 고치지 않아도 기동된다.
2. **배포 직후 BM25를 v3로 다시 계산한다**(운영은 v1로 계산되어 있고 코드는 이제 v3로 질의한다. 재계산 전까지 Kiwi BM25 검색 품질이 떨어진다).
   백엔드 컨테이너 안에서 `python scripts/rebuild_kiwi_bm25.py`(읽기 전용 점검) → `python scripts/rebuild_kiwi_bm25.py --apply`. `--apply`는 버전 프로필도 갱신하므로 이전 버전 복원 판정이 유지된다.
3. 기동 로그 `event=config_ignored_keys`를 확인한다. 운영 `.env` 기준 예상 키는 34개다:
   `ANSWER_CJK_GUARD_ENABLED, ANSWER_IMAGE_SOURCE, DOCUMENT_VERSION_FILTER_MODE, DOCUMENT_VERSION_RESTORE_ENABLED, DOCUMENT_VERSION_VECTOR_RETENTION_ENABLED, DRAWING_MAX_UPLOAD_MB, DRAWING_PARSE_MODE, ENABLE_METADATA_FILTERING, ENABLE_QUERY_PREPROCESSING, ERROR_LOG_ENABLED, EVAL_BATCH_QUERY_ENABLED, EXCEL_IMAGE_LINK_ALL, EXCEL_PARSE_MODE, EXCEL_VLM_ENABLED, EXCEL_VLM_MAX_TOKENS, EXCEL_VLM_TIMEOUT, FLOWCHART_APPEND_STAGE_FLOW, FLOWCHART_GEOM_ENABLED, FLOWCHART_IMAGE_DPI, FLOWCHART_IMAGE_ENABLED, FLOW_CHUNK_FILTER_ENABLED, FLOW_CHUNK_FILTER_MODE, HF_CACHE_DIR, JWT_ALGORITHM, KIWI_BM25_ENCODER_VERSION, LOG_ERROR_RETENTION_DAYS, LOG_RETENTION_DAYS, RAG_MAX_IMAGES, RESOURCE_DELIVERY, RESOURCE_MAX_UPLOAD_BYTES, RESOURCE_STAGING_TTL_HOURS, SPARSE_ENCODER_TYPE, TOP_K_RESULTS, VLLM_TP_SIZE`
   이 키들은 운영 `.env`에서 지워도 된다. 특히 `KIWI_BM25_ENCODER_VERSION=kiwi-bm25-v1`은 더 이상 적용되지 않는다.
4. `EXCEL_GENERAL_MODE=auto`는 새로 등록하는 엑셀부터 적용된다. 이미 적재한 일반 엑셀은 다시 등록해야 바뀐다.
5. 운영 Gold Set으로 검색·답변 지표를 확인한다(RRF 20·원문 비중 0.5·KIWI v3·가드레일 보완이 함께 바뀜).

dev 루트 `.env`는 `.env.example` 구조로 정리했다(12-16 무시 키 39개, 12-17 내부화 키 15줄 삭제, 원본은 `.env.bak-20261216`).

## 5. 삭제한 키

| 키 | 사유 |
|---|---|
| `VLLM_TP_SIZE` | 읽는 곳 없음(vLLM 서버 기동 값) |
| `TOP_K_RESULTS` | 읽는 곳 없음(단계별 `CANDIDATE/RERANKER/CONTEXT_TOP_K`로 대체) |
| `HF_CACHE_DIR`, `HF_TOKEN` | 읽는 곳 없음(루트 compose 볼륨 변수로만 사용) |
| `LOG_LEVEL`(Settings 필드만) | 로거가 환경 변수로 직접 읽음. 키 자체는 계속 사용 |
| `LOG_RETENTION_DAYS`, `LOG_ERROR_RETENTION_DAYS` | 내부 상수(30·90일) |
| `CHUNK_OUTPUT_DIR`, `INGEST_QUEUE_DIR` | 원본 보관 폴더 기준 계산으로 고정 |
| `MAX_PROMPT_TOKENS`, `OLLAMA_API_URL`, `OLLAMA_MODEL_NAME`, `VLLM_GPU_MEMORY_UTILIZATION` | 코드에 없는 이전 키(dev `.env`에만 있었음) |

## 6. 남은 이슈

- 내부 상수로 고정한 실행 경로(legacy 검색 엔진, BM42/SPLADE 인코더, `RETRIEVAL_PROFILE`, provider 선택)의 코드 삭제는 다음 단계다(평가 어댑터·컨테이너·테스트 수정 범위가 큼).
- `DatabaseSettings`의 풀 크기·애플리케이션 이름은 이번에 분류만 하고 그대로 두었다(접속 계층 별도 모듈).
- `guardrail_config.yaml`·`excel_ingest` 내부 상수는 범위 밖이다(요구사항 7.7).

## 7. 되돌리는 방법

- 코드: 이 작업의 변경 파일(2절)을 되돌린다. 마이그레이션 없음, 재적재·재색인 불필요.
- dev `.env`: `.env.bak-20261216`을 `.env`로 되돌린다.
- 운영 `.env`를 정리한 뒤 코드를 되돌리면, 지운 키가 예전 코드 기본값으로 돌아가 동작이 바뀐다. 이때는 4절 목록의 키를 운영 `.env`에 다시 넣는다(백업본 사용).

## 8. 설정 전수표

분류: 환경별 = `.env` 주입, 운영 조정 = `.env` 선택, 내부 기본값 = `.env`로 바꿀 수 없음(·런타임 = 관리자 런타임 설정으로만 조정).

| 키 | 분류 | 구역 | 필수 | 기본값 변경 |
|---|---|---|---|---|
| `VLLM_API_URL` | 환경별 | vLLM LLM 서빙 | 필수 |  |
| `VLLM_MODEL_NAME` | 환경별 | vLLM LLM 서빙 | 필수 |  |
| `VLLM_API_KEY` | 환경별 | vLLM LLM 서빙 | 필수 |  |
| `VLLM_MAX_TOKENS` | 환경별 | vLLM LLM 서빙 | 필수 |  |
| `VLLM_TEMPERATURE` | 환경별 | vLLM LLM 서빙 | 필수 |  |
| `VLLM_MAX_MODEL_LEN` | 환경별 | vLLM LLM 서빙 | 필수 |  |
| `VOICE_ASR_API_URL` | 환경별 | vLLM LLM 서빙 |  |  |
| `VOICE_ASR_API_KEY` | 환경별 | vLLM LLM 서빙 |  |  |
| `VOICE_ASR_MODEL_NAME` | 환경별 | vLLM LLM 서빙 |  |  |
| `EMBEDDING_API_URL` | 환경별 | vLLM Embedding 서빙 | 필수 |  |
| `EMBEDDING_API_KEY` | 환경별 | vLLM Embedding 서빙 |  |  |
| `EMBEDDING_MODEL_NAME` | 환경별 | vLLM Embedding 서빙 | 필수 |  |
| `EMBEDDING_DIM` | 환경별 | vLLM Embedding 서빙 | 필수 |  |
| `EMBEDDING_MAX_MODEL_LEN` | 환경별 | vLLM Embedding 서빙 | 필수 |  |
| `ENABLE_RERANKING` | 환경별 | Reranker (vLLM score API) | 필수 |  |
| `RERANKER_API_URL` | 환경별 | Reranker (vLLM score API) | 필수 |  |
| `RERANKER_API_KEY` | 환경별 | Reranker (vLLM score API) | 필수 |  |
| `RERANKER_MODEL_NAME` | 환경별 | Reranker (vLLM score API) | 필수 |  |
| `RERANKER_PROMPT_FORMAT` | 환경별 | Reranker (vLLM score API) |  | plain→qwen3 |
| `DOCLING_PARSER_HOST` | 환경별 | Docling 파싱 서버 | 필수 |  |
| `DOCLING_API_KEY` | 환경별 | Docling 파싱 서버 |  |  |
| `BACKEND_CALLBACK_URL` | 환경별 | Docling 파싱 서버 |  |  |
| `QDRANT_HOST` | 환경별 | Qdrant | 필수 |  |
| `QDRANT_PORT` | 환경별 | Qdrant | 필수 |  |
| `JWT_SECRET_KEY` | 환경별 | 보안 | 필수 |  |
| `CORS_ORIGINS` | 환경별 | 보안 | 필수 |  |
| `UPLOADED_FILES_BASE_DIR` | 환경별 | 파일 저장 경로 |  |  |
| `MD_SAVE_DIR` | 환경별 | 파일 저장 경로 |  |  |
| `SHEET_PREVIEW_WORK_ROOT` | 환경별 | 파일 저장 경로 |  |  |
| `RESOURCE_STORAGE_ROOT` | 환경별 | 파일 저장 경로 |  |  |
| `RESOURCE_INTERNAL_API_KEY` | 환경별 | 파일 저장 경로 |  |  |
| `VLM_API_URL` | 환경별 | 흐름도 VLM 서버 (D-24) |  |  |
| `VLM_API_KEY` | 환경별 | 흐름도 VLM 서버 (D-24) |  |  |
| `VLM_MODEL_NAME` | 환경별 | 흐름도 VLM 서버 (D-24) |  |  |
| `EVAL_GEN_VLLM_MODELS` | 환경별 | 평가 |  |  |
| `OPENAI_API_KEY` | 환경별 | 평가 |  |  |
| `ANSWER_CJK_TOKENIZER_PATH` | 환경별 | 평가 |  |  |
| `EMBEDDING_BATCH_SIZE` | 운영 조정 | 서버 처리 용량 (서버 성능에 따라 조정) |  |  |
| `EMBEDDING_TIMEOUT` | 운영 조정 | 서버 처리 용량 (서버 성능에 따라 조정) |  |  |
| `VOICE_ASR_TIMEOUT` | 운영 조정 | 서버 처리 용량 (서버 성능에 따라 조정) |  |  |
| `VOICE_MAX_UPLOAD_BYTES` | 운영 조정 | 서버 처리 용량 (서버 성능에 따라 조정) |  |  |
| `JWT_EXPIRATION_MINUTES` | 운영 조정 | 서버 처리 용량 (서버 성능에 따라 조정) |  |  |
| `MAX_CHUNK_SIZE` | 운영 조정 | 청킹 (바꾸면 문서 재적재 필요) | 필수 |  |
| `CHUNK_OVERLAP` | 운영 조정 | 청킹 (바꾸면 문서 재적재 필요) | 필수 |  |
| `ENABLE_SEMANTIC_ENRICHMENT` | 운영 조정 | 시맨틱 보강 (LLM enrichment) | 필수 |  |
| `RAG_DIAGNOSTIC_LOG` | 운영 조정 | 시맨틱 보강 (LLM enrichment) |  |  |
| `APP_NAME` | 내부 기본값 | 애플리케이션 |  |  |
| `DEBUG` | 내부 기본값 | 애플리케이션 |  |  |
| `VLLM_TIMEOUT` | 내부 기본값 | 외부 서버 호출 |  |  |
| `EMBEDDING_INSTRUCT_TEMPLATE` | 내부 기본값 | 외부 서버 호출 |  |  |
| `EMBEDDING_TRUNCATE_PROMPT_TOKENS` | 내부 기본값 | 외부 서버 호출 |  |  |
| `RERANKER_TIMEOUT` | 내부 기본값 | 외부 서버 호출 |  |  |
| `RERANKER_TRUNCATE_PROMPT_TOKENS` | 내부 기본값 | 외부 서버 호출 |  |  |
| `RERANKER_DEGRADED_TOP_K` | 내부 기본값 | 외부 서버 호출 |  |  |
| `RERANKER_INSTRUCTION` | 내부 기본값 | 외부 서버 호출 |  |  |
| `RETRIEVE_TIMEOUT` | 내부 기본값 | 외부 서버 호출 |  |  |
| `DOCLING_CONNECT_TIMEOUT` | 내부 기본값 | 외부 서버 호출 |  |  |
| `DOCLING_READ_TIMEOUT` | 내부 기본값 | 외부 서버 호출 |  |  |
| `DOCLING_MAX_WAIT_SECONDS` | 내부 기본값 | 외부 서버 호출 |  |  |
| `SPARSE_ENCODER_TYPE` | 내부 기본값 | 구성 요소 선택 (구현이 하나뿐이거나 운영에서 쓰지 않는 선택지) |  |  |
| `BM42_MODEL_NAME` | 내부 기본값 | 구성 요소 선택 (구현이 하나뿐이거나 운영에서 쓰지 않는 선택지) |  |  |
| `SPLADE_API_URL` | 내부 기본값 | 구성 요소 선택 (구현이 하나뿐이거나 운영에서 쓰지 않는 선택지) |  |  |
| `SPLADE_MODEL_NAME` | 내부 기본값 | 구성 요소 선택 (구현이 하나뿐이거나 운영에서 쓰지 않는 선택지) |  |  |
| `RETRIEVAL_PROFILE` | 내부 기본값 | 구성 요소 선택 (구현이 하나뿐이거나 운영에서 쓰지 않는 선택지) |  |  |
| `RETRIEVAL_ENGINE` | 내부 기본값 | 구성 요소 선택 (구현이 하나뿐이거나 운영에서 쓰지 않는 선택지) |  |  |
| `EMBEDDING_PROVIDER` | 내부 기본값 | 구성 요소 선택 (구현이 하나뿐이거나 운영에서 쓰지 않는 선택지) |  |  |
| `VECTOR_STORE_PROVIDER` | 내부 기본값 | 구성 요소 선택 (구현이 하나뿐이거나 운영에서 쓰지 않는 선택지) |  |  |
| `RERANKER_PROVIDER` | 내부 기본값 | 구성 요소 선택 (구현이 하나뿐이거나 운영에서 쓰지 않는 선택지) |  |  |
| `QDRANT_REJECT_LEFTOVER_COLLECTION` | 내부 기본값 | Qdrant 정합성 |  |  |
| `QDRANT_STARTUP_CONSISTENCY_CHECK` | 내부 기본값 | Qdrant 정합성 |  |  |
| `MAX_QUERY_TOP_K` | 내부 기본값 | 검색·컨텍스트 한도 |  |  |
| `CONTEXT_MAX_CHUNKS_PER_DOCUMENT` | 내부 기본값 | 검색·컨텍스트 한도 |  |  |
| `MAX_CITATION_RESULTS` | 내부 기본값 | 검색·컨텍스트 한도 |  |  |
| `MAX_COLLECTIONS` | 내부 기본값 | 검색·컨텍스트 한도 |  |  |
| `MAX_CONTEXT_CHARS` | 내부 기본값 | 검색·컨텍스트 한도 |  |  |
| `QUERY_MIN_LENGTH` | 내부 기본값 | 검색·컨텍스트 한도 |  |  |
| `QUERY_MAX_LENGTH` | 내부 기본값 | 검색·컨텍스트 한도 |  |  |
| `BM25_AVG_LEN` | 내부 기본값 | 검색·컨텍스트 한도 |  |  |
| `KIWI_BM25_VECTOR_NAME` | 내부 기본값 | 검색·컨텍스트 한도 |  |  |
| `DENSE_PREFETCH_K` | 내부 기본값 | 검색·컨텍스트 한도 |  |  |
| `SPARSE_PREFETCH_K` | 내부 기본값 | 검색·컨텍스트 한도 |  |  |
| `FALLBACK_MAX_RETRIES` | 내부 기본값 | 검색·컨텍스트 한도 |  |  |
| `ANONYMOUS_DEFAULT_COLLECTIONS` | 내부 기본값 | 검색·컨텍스트 한도 |  |  |
| `CANDIDATE_TOP_K` | 내부 기본값·런타임 | 검색 튜닝값 (관리자 런타임 설정으로만 조정: app_settings_repository.SETTING_TYPES) |  |  |
| `RERANKER_TOP_K` | 내부 기본값·런타임 | 검색 튜닝값 (관리자 런타임 설정으로만 조정: app_settings_repository.SETTING_TYPES) |  |  |
| `CONTEXT_TOP_K` | 내부 기본값·런타임 | 검색 튜닝값 (관리자 런타임 설정으로만 조정: app_settings_repository.SETTING_TYPES) |  |  |
| `RELEVANCE_THRESHOLD` | 내부 기본값·런타임 | 검색 튜닝값 (관리자 런타임 설정으로만 조정: app_settings_repository.SETTING_TYPES) |  |  |
| `FALLBACK_RELEVANCE_THRESHOLD` | 내부 기본값·런타임 | 검색 튜닝값 (관리자 런타임 설정으로만 조정: app_settings_repository.SETTING_TYPES) |  |  |
| `HYBRID_RRF_K` | 내부 기본값·런타임 | 검색 튜닝값 (관리자 런타임 설정으로만 조정: app_settings_repository.SETTING_TYPES) |  |  |
| `BM25_K1` | 내부 기본값·런타임 | 검색 튜닝값 (관리자 런타임 설정으로만 조정: app_settings_repository.SETTING_TYPES) |  |  |
| `BM25_B` | 내부 기본값·런타임 | 검색 튜닝값 (관리자 런타임 설정으로만 조정: app_settings_repository.SETTING_TYPES) |  |  |
| `SOFT_BOOST_KEYWORD` | 내부 기본값·런타임 | 검색 튜닝값 (관리자 런타임 설정으로만 조정: app_settings_repository.SETTING_TYPES) |  |  |
| `SOFT_BOOST_TAG` | 내부 기본값·런타임 | 검색 튜닝값 (관리자 런타임 설정으로만 조정: app_settings_repository.SETTING_TYPES) |  |  |
| `SOFT_BOOST_DOCUMENT_TYPE` | 내부 기본값·런타임 | 검색 튜닝값 (관리자 런타임 설정으로만 조정: app_settings_repository.SETTING_TYPES) |  |  |
| `SOFT_BOOST_INTENT` | 내부 기본값·런타임 | 검색 튜닝값 (관리자 런타임 설정으로만 조정: app_settings_repository.SETTING_TYPES) |  |  |
| `MENU_HINT_TERMS` | 내부 기본값·런타임 | 검색 튜닝값 (관리자 런타임 설정으로만 조정: app_settings_repository.SETTING_TYPES) |  |  |
| `NARRATIVE_HINT_TERMS` | 내부 기본값·런타임 | 검색 튜닝값 (관리자 런타임 설정으로만 조정: app_settings_repository.SETTING_TYPES) |  |  |
| `KIWI_BM25_ENCODER_VERSION` | 내부 기본값 | 검색 정책 (2026.12.17(sooyeon.choi) 수정 - dev 검증값을 운영에도 적용, D-31 보완) |  |  |
| `QUERY_TYPE_PROFILE` | 내부 기본값 | 검색 정책 (2026.12.17(sooyeon.choi) 수정 - dev 검증값을 운영에도 적용, D-31 보완) |  |  |
| `DENSE_ORIGINAL_QUERY_SHARE` | 내부 기본값 | 검색 정책 (2026.12.17(sooyeon.choi) 수정 - dev 검증값을 운영에도 적용, D-31 보완) |  |  |
| `QUERY_KEYWORD_STRIP_PARTICLES` | 내부 기본값 | 검색 정책 (2026.12.17(sooyeon.choi) 수정 - dev 검증값을 운영에도 적용, D-31 보완) |  |  |
| `SOFT_BOOST_STEP_NO` | 내부 기본값 | 검색 정책 (2026.12.17(sooyeon.choi) 수정 - dev 검증값을 운영에도 적용, D-31 보완) |  |  |
| `EXCEL_GENERAL_MODE` | 내부 기본값 | 검색 정책 (2026.12.17(sooyeon.choi) 수정 - dev 검증값을 운영에도 적용, D-31 보완) |  |  |
| `EXCEL_VLM_ENABLED` | 내부 기본값 | 검색 정책 (2026.12.17(sooyeon.choi) 수정 - dev 검증값을 운영에도 적용, D-31 보완) |  |  |
| `JWT_ALGORITHM` | 내부 기본값 | 질의 처리·가드레일 |  |  |
| `ENABLE_METADATA_FILTERING` | 내부 기본값 | 질의 처리·가드레일 |  |  |
| `ENABLE_QUERY_PREPROCESSING` | 내부 기본값 | 질의 처리·가드레일 |  |  |
| `QUERY_LAW_NOTATION_NORMALIZE` | 내부 기본값 | 질의 처리·가드레일 |  |  |
| `ENABLE_GUARDRAIL` | 내부 기본값 | 질의 처리·가드레일 |  |  |
| `GUARDRAIL_LLM_FALLBACK` | 내부 기본값 | 질의 처리·가드레일 |  |  |
| `GUARDRAIL_UNSAFE_MATCH_MODE` | 내부 기본값 | 질의 처리·가드레일 |  |  |
| `GUARDRAIL_UNSAFE_DEFER_WITH_BUSINESS` | 내부 기본값 | 질의 처리·가드레일 |  |  |
| `GUARDRAIL_INJECTION_CHECK_ENABLED` | 내부 기본값 | 질의 처리·가드레일 |  |  |
| `GUARDRAIL_GREETING_NORMALIZE` | 내부 기본값 | 질의 처리·가드레일 |  |  |
| `GUARDRAIL_CORPUS_VOCAB_ENABLED` | 내부 기본값 | 질의 처리·가드레일 |  |  |
| `GUARDRAIL_CORPUS_VOCAB_TTL_SEC` | 내부 기본값 | 질의 처리·가드레일 |  |  |
| `GUARDRAIL_WEAK_KEYWORDS_STRICT` | 내부 기본값 | 질의 처리·가드레일 |  |  |
| `ANSWER_CJK_GUARD_ENABLED` | 내부 기본값 | 질의 처리·가드레일 |  |  |
| `CITATION_STYLE` | 내부 기본값 | 질의 처리·가드레일 |  |  |
| `CITATION_COMPACT_ENABLED` | 내부 기본값 | 질의 처리·가드레일 |  |  |
| `ANSWER_IMAGES_ENABLED` | 내부 기본값 | 답변 사진 (D-23) |  |  |
| `RAG_MAX_IMAGES` | 내부 기본값 | 답변 사진 (D-23) |  |  |
| `RAG_IMAGE_CANDIDATES` | 내부 기본값 | 답변 사진 (D-23) |  |  |
| `ANSWER_IMAGE_AUTO_ATTACH` | 내부 기본값 | 답변 사진 (D-23) |  |  |
| `ANSWER_IMAGE_SOURCE` | 내부 기본값 | 답변 사진 (D-23) |  | llm→citation |
| `DOCUMENT_VERSION_REPLACE_ENABLED` | 내부 기본값 | 문서 버전 (D-22) |  |  |
| `DOCUMENT_VERSION_VECTOR_RETENTION_ENABLED` | 내부 기본값 | 문서 버전 (D-22) |  | false→true |
| `DOCUMENT_VERSION_RESTORE_ENABLED` | 내부 기본값 | 문서 버전 (D-22) |  | false→true |
| `DOCUMENT_VERSION_FILTER_MODE` | 내부 기본값 | 문서 버전 (D-22) |  |  |
| `EXCEL_PARSE_MODE` | 내부 기본값 | 엑셀 처리 |  |  |
| `EXCEL_MD_KEEP_LAST` | 내부 기본값 | 엑셀 처리 |  |  |
| `EXCEL_XLS_CONVERT_TIMEOUT` | 내부 기본값 | 엑셀 처리 |  |  |
| `EXCEL_IMAGE_LINK_ALL` | 내부 기본값 | 엑셀 처리 |  |  |
| `EXCEL_GENERAL_CHUNK_CHARS` | 내부 기본값 | 엑셀 처리 |  |  |
| `EXCEL_VLM_TIMEOUT` | 내부 기본값 | 엑셀 처리 |  |  |
| `EXCEL_VLM_MAX_TOKENS` | 내부 기본값 | 엑셀 처리 |  |  |
| `SHEET_PREVIEW_PYTHON` | 내부 기본값 | 엑셀 처리 |  |  |
| `SHEET_PREVIEW_SOFFICE` | 내부 기본값 | 엑셀 처리 |  |  |
| `SHEET_PREVIEW_TIMEOUT_SECONDS` | 내부 기본값 | 엑셀 처리 |  |  |
| `SHEET_PREVIEW_MAX_CONCURRENCY` | 내부 기본값 | 엑셀 처리 |  |  |
| `SHEET_PREVIEW_CACHE_ENABLED` | 내부 기본값 | 엑셀 처리 |  |  |
| `SHEET_PREVIEW_CACHE_TTL_HOURS` | 내부 기본값 | 엑셀 처리 |  |  |
| `SHEET_PREVIEW_CACHE_MAX_BYTES` | 내부 기본값 | 엑셀 처리 |  |  |
| `FLOWCHART_GEOM_ENABLED` | 내부 기본값 | 흐름도 (D-24) |  | false→true |
| `FLOWCHART_APPEND_STAGE_FLOW` | 내부 기본값 | 흐름도 (D-24) |  |  |
| `FLOWCHART_IMAGE_ENABLED` | 내부 기본값 | 흐름도 (D-24) |  | false→true |
| `FLOWCHART_IMAGE_DPI` | 내부 기본값 | 흐름도 (D-24) |  |  |
| `FLOW_CHUNK_FILTER_ENABLED` | 내부 기본값 | 흐름도 (D-24) |  | false→true |
| `FLOW_CHUNK_FILTER_MODE` | 내부 기본값 | 흐름도 (D-24) |  |  |
| `FLOW_CHUNK_FILTER_TYPES` | 내부 기본값 | 흐름도 (D-24) |  |  |
| `FLOW_CHUNK_FILTER_KEYWORDS` | 내부 기본값 | 흐름도 (D-24) |  |  |
| `DRAWING_PARSE_MODE` | 내부 기본값 | 도면 (Phase 6) |  | off→backend |
| `LIBREDWG_BIN` | 내부 기본값 | 도면 (Phase 6) |  |  |
| `DWG_CONVERT_TIMEOUT_SEC` | 내부 기본값 | 도면 (Phase 6) |  |  |
| `DWG_CONVERT_MAX_MEM_MB` | 내부 기본값 | 도면 (Phase 6) |  |  |
| `DRAWING_MAX_UPLOAD_MB` | 내부 기본값 | 도면 (Phase 6) |  | 100→60 |
| `DRAWING_TEMPLATE_DIR` | 내부 기본값 | 도면 (Phase 6) |  |  |
| `DRAWING_RENDER_MAX_PX` | 내부 기본값 | 도면 (Phase 6) |  |  |
| `DRAWING_RENDER_TIMEOUT_SEC` | 내부 기본값 | 도면 (Phase 6) |  |  |
| `DRAWING_MD_KEEP_LAST` | 내부 기본값 | 도면 (Phase 6) |  |  |
| `RESOURCE_MAX_UPLOAD_BYTES` | 내부 기본값 | 파서 resource 전달 |  |  |
| `RESOURCE_STAGING_TTL_HOURS` | 내부 기본값 | 파서 resource 전달 |  |  |
| `RESOURCE_CLEANUP_INTERVAL_SECONDS` | 내부 기본값 | 파서 resource 전달 |  |  |
| `RESOURCE_DELIVERY` | 내부 기본값 | 파서 resource 전달 |  |  |
| `ANSWER_CORRECTNESS_V2_DEDUPE_THRESHOLD` | 내부 기본값 | 평가 |  |  |
| `ANSWER_CORRECTNESS_V2_PRECISION_CANDIDATE_RATIO` | 내부 기본값 | 평가 |  |  |
| `ANSWER_CORRECTNESS_V2_MIN_SENTENCE_CHARS` | 내부 기본값 | 평가 |  |  |
| `ANSWER_CORRECTNESS_V2_MAX_SENTENCES_PER_ANSWER` | 내부 기본값 | 평가 |  |  |
| `EVAL_CITATION_REPAIR_ENABLED` | 내부 기본값 | 평가 |  |  |
| `EVAL_BATCH_QUERY_ENABLED` | 내부 기본값 | 평가 |  | false→true |
| `EVAL_BATCH_MAX_ROWS` | 내부 기본값 | 평가 |  |  |
| `EVAL_BATCH_WARMUP_COUNT` | 내부 기본값 | 평가 |  |  |
| `EVAL_BATCH_RETRY_COUNT` | 내부 기본값 | 평가 |  |  |
| `EVAL_BATCH_QUERY_TIMEOUT_S` | 내부 기본값 | 평가 |  |  |
| `EVAL_BATCH_TOP_N_RECORD` | 내부 기본값 | 평가 |  |  |
| `EVAL_BATCH_GOLD_MATCH_THRESHOLD` | 내부 기본값 | 평가 |  |  |
| `EVAL_BATCH_UPLOAD_MAX_MB` | 내부 기본값 | 평가 |  |  |
| `EVAL_BATCH_QUERY_MAX_CHARS` | 내부 기본값 | 평가 |  |  |
| `EVAL_DATASET_IMPORT_ENABLED` | 내부 기본값 | 평가 |  |  |
| `EVAL_IMPORT_MAX_ROWS` | 내부 기본값 | 평가 |  |  |
| `EVAL_IMPORT_QUERY_MAX_CHARS` | 내부 기본값 | 평가 |  |  |
| `EVAL_IMPORT_UPLOAD_MAX_MB` | 내부 기본값 | 평가 |  |  |
| `EVAL_IMPORT_MATCH_THRESHOLD` | 내부 기본값 | 평가 |  |  |
| `EVAL_IMPORT_MATCH_THRESHOLD_FALLBACK` | 내부 기본값 | 평가 |  |  |
| `EVAL_IMPORT_SYNC_MAX_PAIRS` | 내부 기본값 | 평가 |  |  |
| `EVAL_IMPORT_AUTO_FILL_ENABLED` | 내부 기본값 | 평가 |  |  |
| `EVAL_IMPORT_AUTO_FILL_TOP_K` | 내부 기본값 | 평가 |  |  |
| `EVAL_IMPORT_AUTO_FILL_GOLD_COUNT` | 내부 기본값 | 평가 |  |  |
| `EVAL_IMPORT_AUTO_FILL_ANSWER` | 내부 기본값 | 평가 |  |  |
| `EVAL_IMPORT_AUTO_FILL_CONCURRENCY` | 내부 기본값 | 평가 |  |  |
| `EVAL_DATASET_MERGE_ENABLED` | 내부 기본값 | 평가 |  |  |
| `MODEL_PRICING_USD` | 내부 기본값 | 통계·오류 관리 |  |  |
| `STATS_DEAD_DAYS` | 내부 기본값 | 통계·오류 관리 |  |  |
| `ERROR_LOG_ENABLED` | 내부 기본값 | 통계·오류 관리 |  | false→true |
| `ERROR_LOG_RETENTION_DAYS` | 내부 기본값 | 통계·오류 관리 |  |  |
| `ERROR_LOG_DETAIL_RETENTION_DAYS` | 내부 기본값 | 통계·오류 관리 |  |  |
| `POSTGRES_HOST` | 환경별(DB, db_config.py) | PostgreSQL |  |  |
| `POSTGRES_PORT` | 환경별(DB, db_config.py) | PostgreSQL |  |  |
| `POSTGRES_DB` | 환경별(DB, db_config.py) | PostgreSQL |  |  |
| `POSTGRES_USER` | 환경별(DB, db_config.py) | PostgreSQL |  |  |
| `POSTGRES_PASSWORD` | 환경별(DB, db_config.py) | PostgreSQL |  |  |
| `DATABASE_URL` | 환경별(DB, db_config.py) | PostgreSQL |  |  |
| `DB_POOL_SIZE` | 환경별(DB, db_config.py) | PostgreSQL |  |  |
| `DB_MAX_OVERFLOW` | 환경별(DB, db_config.py) | PostgreSQL |  |  |
| `DB_STATEMENT_TIMEOUT_MS` | 환경별(DB, db_config.py) | PostgreSQL |  |  |
| `DB_APPLICATION_NAME` | 환경별(DB, db_config.py) | PostgreSQL |  |  |

## 9. 요구사항 정의서·기능 목록에 반영할 것

- 비기능 요구(운영·유지보수): "운영 설정은 `.env.example`에 있는 키만 사용하고, 그 밖의 값은 코드 기본값(운영 검증값)을 쓴다. 필수 설정이 없거나 값이 잘못되면 기동하지 않는다."
