# 백엔드 로그 정리 — 2026-12-17

관련: 설계 `docs/design/로그_정리_설계_v0.3.md`(Q-1~Q-8 모두 제안안으로 결정), 브랜치 `log-cleanup`(커밋 전)

## 1. 요약

- 모든 로그를 `event=<영역>.<사건> status=<상태> key=value …` 형식 하나로 통일했다. `event=` 형식이 아닌 로그 호출과 f-string 로그는 0건이다.
- 운영 확인 로그 3종을 INFO 필수 항목으로 넣었다.
  - **모델·외부 서버 상태**: 기동할 때 서버 8종(PostgreSQL, Qdrant, 임베딩, LLM, 리랭커, VLM, ASR, docling)을 동시에 점검하고 대상별 1줄(`event=dependency.check`)을 남긴다. 운영 중에는 호출 결과로 상태가 바뀔 때만 `event=dependency.state status=down/up`을 남긴다. `/api/health`가 실제 점검 결과를 돌려주고, 필수 대상(PostgreSQL·Qdrant·임베딩·LLM) 중 하나라도 장애면 503을 돌려준다.
  - **RAG 파이프라인**: 노드별 시작·완료 INFO(질의 1건에 약 30줄)를 질의 완료 1줄(`event=rag.query`)로 바꿨다. 이 줄에 실제로 거친 노드 순서(`path=`)와 노드별 소요 시간(`node_ms=`)이 들어간다. 실패하면 실패한 노드(`failed_node=`)와 스택을 ERROR 1줄로 남긴다.
  - **문서 등록**: 접수(`event=ingest.upload status=accepted`), 단계별 완료(`event=ingest.step`), 작업 완료(`event=ingest.job status=completed`, 새로 추가) 줄을 남긴다. 실패는 실패 단계와 함께 ERROR 1줄로 남긴다.
- 로그 줄마다 `[request_id]`를 붙였다. HTTP 요청은 미들웨어가 12자리 ID를 만들고 응답 헤더 `X-Request-ID`로도 돌려준다. 적재 작업은 `job-<작업 ID>`를 쓴다.
- 질문 원문·재작성 질의·BM25 토큰은 DEBUG로만 남긴다. 청크 본문 미리보기와 `final_context` 전문 로그는 삭제했다. 오류 문구에서 내부 주소를 뺐다.
- 외부 라이브러리 로그(httpx 등 19종)는 WARNING 이상만 남긴다.
- `RAG_DIAGNOSTIC_LOG` 설정 키를 삭제했다. 진단 로그는 `LOG_LEVEL=DEBUG`로 본다. 기존 `.env`에 키가 남아 있으면 기동 시 무시 키 경고가 한 번 나온다(`REMOVED_ENV_KEYS`에 추가).

### 1.1 수치

| 항목 | 정리 전 | 정리 후 |
|---|---|---|
| 로그 호출(debug / info / warning / error / exception) | 16 / 164 / 85 / 79 / 17 | 124 / 90 / 106 / 11 / 59 |
| `event=` 형식이 아닌 로그 | 약 330 | 0 (요약 함수가 메시지를 변수로 넘기는 4곳 제외) |
| f-string 로그 | 102 | 0 |
| 로거 획득 방식 | `LoggingLogger()` 51개 파일 + `logging.getLogger` 36개 파일 | `logging.getLogger(__name__)` 한 가지 |
| 질의 1건당 INFO(dev 실측) | 약 30줄 + httpx 호출 줄 | **1줄**(`event=rag.query`) + 접근 로그 1줄 |

ERROR 계열(error+exception)이 96건에서 70건으로 줄었다. 예외를 다시 올리는 중간 계층의 ERROR를 지우고, 예외를 삼키는 경계에서는 `logger.exception`으로 스택을 남기게 바꿨다.

## 2. 변경 파일

| 구분 | 파일 |
|---|---|
| 로그 설정 | `app/utils/log/log.py`(`configure_logging()`, `RequestIdFilter`, `AccessLogPathFilter`, `request_id_var`), `app/utils/log/logger.json`(포맷에 `request_id`, 외부 라이브러리 로거 레벨), `app/utils/log/__init__.py`, **새 파일** `app/utils/log/middleware.py`(`RequestIdMiddleware`) |
| 서버 상태 | **새 파일** `app/services/dependency_health.py`, `main.py`(기동 점검, `/api/health`, 미들웨어 등록, 기동·종료 로그), 클라이언트 호출 기록: `app/clients/embedding_client.py`, `llm_client.py`, `reranker_client.py`, `voice_asr_client.py`, `app/ingest/excel_vlm/client.py`, `app/parsers/loaders/docling_loader.py` |
| RAG 경로 | `app/graphs/utils.py`(`timed_node`가 `node_path` 기록, `rag_diag` 삭제, `chunk_log_payload` 본문 제거), `app/graphs/state.py`(`node_path` 필드), `app/graphs/edges.py`, `app/graphs/nodes/*.py` 11개, `app/services/rag_service.py`(`_log_query_summary`), `app/routes/query.py` |
| 문서 등록 | `app/routes/ingest.py`, `app/services/ingest_jobs.py`(작업 ID를 `request_id`로, 완료·재개 줄), `ingest_pipeline.py`, `ingest_service.py`, `drawing_pipeline.py`, `document_version_restore.py`, `app/parsers/processor.py`, `app/parsers/loaders/pdf_loader.py`, `app/ingest/excel_*.py` |
| 나머지 형식 통일 | `app/repositories/*.py` 10개, `app/routes/*.py` 13개, `app/services/*.py`, `app/evaluation/**` 9개, `app/core/container.py`, `registry.py`, `app/utils/audit.py`(감사 로그 `event=auth.<사건>`), `kiwi_tokenizer.py`, `cjk_guard.py`, `init_database.py` |
| 기동 시간 | `app/repositories/spreadsheet_resource_repository.py`(`usage_summary()`), `app/services/spreadsheet_resource_service.py`(`usage()`를 DB 집계로), `tests/test_spreadsheet_resource_service.py`, `app/repositories/database.py`(`startup.migrate` 중복 줄을 DEBUG로) |
| 설정 | `app/core/config.py`(`rag_diagnostic_log` 삭제, `REMOVED_ENV_KEYS` 추가), `.env.example`, `scripts/make_flow_answer_compare_form.py`(안내 문구) |
| 테스트 | **새 파일** `tests/test_logging_cleanup.py`(16개), `tests/test_auth_audit.py`(감사 로그 형식), `tests/test_citation_mapping.py`·`tests/test_flow_chunk_filter.py`(삭제한 설정 패치 제거), `tests/test_collection_service.py`·`test_llm_stream_usage.py`·`test_query_log_repository.py`(로그 모듈 가짜 등록 제거) |
| 문서 | `docs/design/로그_정리_설계_v0.3.md` |

## 3. 완료 기준 충족 근거

### 3.1 테스트

- `tests/test_logging_cleanup.py` 16개: 로컬 14 passed / 2 skipped(LangGraph 필요), dev 컨테이너에서 16개 모두 통과
- dev 컨테이너(`rag-backend-dev`): `test_logging_cleanup`, `test_citation_mapping`, `test_flow_chunk_filter`, `test_answer_cjk_guard`, `test_auth_audit` 85 passed
- 전체 실행: 933 passed / 35 failed / 35 skipped / 14 errors. 기준선 대비 새 실패 없음(6절)

### 3.2 dev 실측

- **기동**: `event=dependency.check` 8줄, `event=startup status=completed dependencies_ok=8 dependencies_failed=0 …` 1줄. 처음 기동했을 때 ASR 점검이 401로 실패해서 확인해 보니, ASR 클라이언트가 키가 없으면 LLM 키를 쓰는데 점검 함수는 그렇게 하지 않았다. 점검 함수를 클라이언트와 같게 고친 뒤 8종 모두 `ok`
- **`/api/health`**: 200, 대상 8종의 `status`·`model`·`checked_at` 반환. `/health` 응답에 `x-request-id` 헤더 확인
- **질의 1건**(`AIE_산업안전보건법`, `input_mode=batch_eval`, log_id=573): INFO는 아래 1줄뿐이다(LOG_LEVEL=INFO)

```
[…][INFO][manualtest01][app.services.rag_service][rag_service.py:92] event=rag.query status=completed mode=query log_id=573
  user_id=admin collection=AIE_산업안전보건법 input_mode=batch_eval outcome=success intent=rag_query retrieved=40 reranked=10
  context=5 citations=2 images=0 retry=0 failed_node=None
  path=validate_input>guardrail>analyze_and_rewrite>build_metadata_filter>retrieve>rerank>assemble_context>collect_answer_images>generate_answer>format_citations>build_response
  node_ms=validate_input:0,guardrail:51,analyze_and_rewrite:4565,…,generate_answer:10551,… elapsed_ms=15807 error=None
```

(실제로는 한 줄이다.) 질문·답변 원문은 들어가지 않는다.

- **문서 등록**: dev 데이터에 문서를 새로 넣지 않으려고 실제 등록은 하지 않았다. 등록 경로의 로그는 단위 테스트(전체 실행)로만 확인했다. 7절 남은 이슈 참고

## 4. 마이그레이션

없음. DB 스키마 변경이 없다.

운영 반영 시 확인할 것:

- 운영 `.env`에 `RAG_DIAGNOSTIC_LOG`가 있으면 지운다(남아 있어도 경고만 나온다).
- 운영 `LOG_LEVEL`은 INFO로 둔다. DEBUG에는 질문 원문과 검색 토큰이 남는다.
- 로그를 grep하는 운영 절차가 있다면 머리표 대신 `event=` 이름으로 바꾼다. 예: `[RAG][pipeline]` → `event=rag.query`, `event=ingest_step` → `event=ingest.step`, `[AUTH][login] result=` → `event=auth.login status=`
- `/api/health`가 장애 시 503을 돌려준다. 컨테이너 헬스 체크는 `/health`(변경 없음)를 쓰므로 재시작에는 영향이 없다. `deploy/webwas/chatbot/check_rocky.sh`는 응답을 출력만 한다.

## 5. 되돌리는 방법

로컬 브랜치 `log-cleanup`의 변경을 버리면 된다(`git checkout refactor-1`, 커밋 전이면 `git stash` 또는 `git checkout -- adrag_backend .env.example` 후 새 파일 3개 삭제). `RAG_DIAGNOSTIC_LOG`를 다시 쓰려면 `config.py`의 필드와 `REMOVED_ENV_KEYS` 항목만 되돌린다.

## 6. 전체 테스트 결과

**933 passed / 35 failed / 35 skipped / 14 errors**(33분). 기준선은 12-16 엑셀 경로 정리 후 918 / 35 / 33 / 14다.

- 새로 생긴 실패·오류: 없음(`baseline_g0_fail.txt`와 비교)
- passed +15: 새 테스트 16개 중 14개가 통과했다. 2개는 로컬에 LangGraph가 없어 건너뛰었고, dev 컨테이너에서는 통과했다. 나머지 +1은 `test_parse_regression::test_no_fixture_disappeared_silently`가 통과로 바뀐 것인데, 12-15에도 같은 테스트가 통과로 바뀐 적이 있어서 이번 변경과는 무관한 것으로 본다
- 첫 실행에서는 `test_logging_cleanup.py`가 수집 오류였다. 기존 테스트 3개(`test_collection_service`, `test_llm_stream_usage`, `test_query_log_repository`)가 `app.utils.log.log` 모듈을 `LoggingLogger`만 있는 가짜 모듈로 바꿔치기했기 때문이다. 이제 `LoggingLogger`를 쓰는 곳이 없으므로 그 가짜 모듈 등록을 지웠다. 같은 테스트들이 `app.core.config`도 가짜 모듈로 바꾸기 때문에, `log.py`가 설정 상수를 import 시점이 아니라 `configure_logging()` 안에서 읽도록 바꿨다

## 7. 남은 이슈

1. **문서 등록 실측**: dev에서 엑셀·PDF·도면을 1건씩 등록해 `ingest.upload` → `ingest.step` → `ingest.job status=completed` 흐름을 확인해야 한다. 어느 대화 주제에 넣을지 정해 주면 진행한다.
2. **`ingest.job` 완료 줄의 사진 수**: 작업 결과에 사진 수가 없어 넣지 못했다. 필요하면 엑셀 적재 결과에 사진 수를 추가해야 한다.
3. **기동 시 resource 정리 시간(B안 적용 완료)**: 원인은 사용량 집계 `usage()`였다. 이 함수가 저장소 파일 1,032개를 전부 훑었는데, dev에서는 저장소가 WSL을 거쳐 연결한 Windows 폴더(`9p`)라서 42~105초가 걸렸다. 이 값은 로그 1줄에만 쓰인다. 사용자 결정(B안)에 따라 DB(`tb_spreadsheet_resources`, `status != 'deleted'`)의 건수·`file_size` 합계로 집계하도록 바꿨다(`SpreadsheetResourceRepository.usage_summary()`). 집계 값은 바꾸기 전과 같다(1,032건, 274,611,711바이트). dev 실측: 정리 42,697ms → 226ms, 기동 46,528ms → 6,846ms. 테스트 `test_usage_counts_committed_resources_from_db`를 추가했다. 정리를 기동 뒤로 미루는 A안은 적용하지 않았다.
4. **이전 설계 문서의 로그 예시**: `엑셀_일반엑셀_분기_설계_v1.0.md`, `흐름도_VLM_보강_설계_v0.2.md`, 이전 보고서들은 옛 머리표(`[EXCEL][step=…]` 등)를 예시로 쓴다. 이력 문서라 고치지 않았다. 인수인계 문서에 로그 확인 방법이 있다면 새 형식으로 고쳐야 한다.
5. **PostgreSQL·Qdrant 런타임 감시**: 기동 점검과 `/api/health` 재점검만 한다. 운영 중 장애는 질의·등록 ERROR 줄로 드러난다.

## 8. 요구사항 정의서·기능 목록에 반영할 것

- 운영 요구(로그·모니터링) 항목이 있다면: "로그는 `event=` 형식, 질의 1건당 요약 1줄, 외부 서버 상태 점검 결과를 `/api/health`로 제공(필수 대상 장애 시 503)"
