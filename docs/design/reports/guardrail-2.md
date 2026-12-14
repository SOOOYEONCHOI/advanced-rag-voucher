# 가드레일 보완 2단계 보고서 — 판별 기록·통계

- 작성 2026-12-09 · 이전 단계 `guardrail-1.md`
- 범위: 질의 로그에 가드레일 판별 결과 기록(G-8·I-7), 인사가 "차단됨"으로 보이던 문제(B-2, 결정 (가): 결과 코드는 그대로 두고 intent 컬럼으로 구분)

## 1. 변경 파일

| 구분 | 파일 | 내용 |
|---|---|---|
| 신규 | `adrag_backend/migrations/versions/0017_query_log_guardrail.py` | `tb_query_logs`에 `guardrail_intent`, `guardrail_route`(CHECK: rule/llm/llm_failed/default/disabled), `guardrail_reason`, `guardrail_ms numeric(10,2)` 추가. 전부 NULL 허용 |
| 수정 | `adrag_backend/app/graphs/nodes/guardrail.py` | 결과에 `guardrail_route` 추가, LLM 실패 사유 접두어 상수 `_LLM_FAILURE_REASON` |
| 수정 | `adrag_backend/app/graphs/state.py` | `guardrail_route` 필드·초기값 |
| 수정 | `adrag_backend/app/services/query_recorder.py` | 4개 값 기록, `timing["guardrail_s"]` → ms 변환(`_guardrail_ms`) |
| 수정 | `adrag_backend/app/repositories/metadata_repository.py`, `query_log_repository.py` | `log_query`에 인자 4개(기본 None) 추가, INSERT 컬럼 26개 |
| 수정 | `adrag_backend/app/repositories/query_log_admin_repository.py` | 관리자 질의 로그 조회에 `guardrail_intent`·`guardrail_route`·`guardrail_reason` |
| 수정 | `adrag_backend/app/services/query_log_export.py`, `app/routes/admin_query_logs.py` | `outcome_label(code, guardrail_intent)` — `guardrail_blocked` + `greeting`이면 "인사 응답" |
| 수정 | `adrag_backend/tests/test_guardrail_rules.py` | 판별 경로 5종, ms 변환, 처리결과 문구 테스트 4건 |
| 수정 | `adrag_backend/tests/test_query_log_repository.py` | 4개 컬럼 저장·CHECK 제약·관리자 조회 테스트 1건 |

기록은 일반·스트리밍 질의 모두 `QueryRecorder.record` 한 곳을 지나므로 두 경로 모두 적용된다. 프런트 화면은 API의 `outcome_label`을 그대로 표시하므로 수정 없음.

## 2. 판별 경로 값

| 값 | 뜻 |
|---|---|
| `rule` | 규칙(인사·무의미·금지어·업무 키워드)에서 판별 |
| `llm` | LLM 분류로 판별 |
| `llm_failed` | LLM 호출·해석 실패로 rag_query 통과(사유: `LLM 분류 실패…`) |
| `default` | 규칙 미해당 + `GUARDRAIL_LLM_FALLBACK=false` → rag_query |
| `disabled` | `ENABLE_GUARDRAIL=false` |
| NULL | 입력 검증 실패(가드레일 전 종료), 0017 이전 로그 |

## 3. 완료 기준 충족 근거

| 항목 | 결과 |
|---|---|
| 관련 테스트(`test_guardrail_rules`, `test_query_log_repository`, `test_standard_user_messages`, `test_eval_e2e`) | 78 passed, 1 skipped |
| 기록 경로 관련 테스트(`test_answer_images`, `test_error_log`, `test_eval_batch_query`, `test_rag_stream`, `test_refactor_characterization`) | 75 passed / 6 failed — 실패 6건은 기준선과 동일(`test_refactor_characterization` 인증 의존성, 가드레일 무관) |
| 마이그레이션 왕복(테스트 DB) | head(0017, 컬럼 4개) → downgrade 0016(컬럼 0개) → upgrade head(컬럼 4개) 확인 |
| dev DB 반영 | `python init_database.py` → `0016_error_log -> 0017_query_log_guardrail` |
| 전체 회귀 | 4단계 후 한 번에 실행(5장 참고) |

## 4. 마이그레이션

**있음: `0017_query_log_guardrail`.**

- dev: 반영 완료. 주의 — 마이그레이션 파일이 생기는 순간 dev 백엔드(`--reload`)가 "DB 스키마 버전 ≠ 코드" 검사로 기동을 멈췄다(14:56, 약 6분). `init_database.py` 실행 후 `docker restart rag-backend-dev`로 복구, healthy 확인. 그 사이 질의 로그 저장 실패는 0건(서버가 요청을 받지 않았음).
- 운영: 배포 시 기존 절차대로 백엔드 기동 전 `alembic upgrade head`(init_database) 필요. 컬럼 추가만 하므로 기존 행·질의에는 영향 없음.

## 5. 되돌리는 방법

1. `alembic downgrade 0016_error_log`(컬럼 4개 삭제, 기록 소실)
2. 1장 파일을 이전 상태로 되돌리고 `0017_query_log_guardrail.py` 삭제

## 6. 남은 이슈

- 기존 실패 `test_database_migrations.py`의 `HEAD = "0010_drawing_ingest_steps"` 상수가 오래되어 왕복 테스트 3건이 계속 실패한다(기준선부터). 이번 범위 밖이라 두었다 — 고치려면 `0017_query_log_guardrail`로 갱신.
- 통계 화면(성공률·주의 질의)은 결과 코드 기준 그대로다. 인사는 실패로 세지 않으며, 별도 집계가 필요하면 `guardrail_intent`로 추가 가능.

## 7. 요구사항 정의서·기능 목록·테이블 정의서에 반영할 것

- 테이블 정의서 `tb_query_logs`: 컬럼 4개 추가(2장 값 정의 포함).
- 관리자 질의 로그(처리결과): "인사 응답" 문구 추가.
