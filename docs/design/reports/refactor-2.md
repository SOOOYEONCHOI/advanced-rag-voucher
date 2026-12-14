# 백엔드 리팩토링 2차: 미사용 코드 정리 및 리팩토링 필요 부분 (2026-12-01, 브랜치 refactor-1)

> 범위: `adrag_backend/app`. 프런트엔드, `excel_ingest`(규칙 5), `scripts/`·`offline_evaluation/` 도구는 손대지 않았다.
> 원칙: 동작이 바뀌지 않는 삭제만 했다. 판단이 필요한 항목은 3·4절에 남겼다. 1차 보고서는 `refactor-1.md`(11-09)다.

## 1. 분석 방법

| 항목 | 방법 | 결과 |
|---|---|---|
| 모듈 | `main.py`·`init_database.py`·`scripts/`·`migrations/`에서 import(동적 `import_module` 포함)를 따라 도달 가능한 `app` 모듈 계산 | 도달하지 못하는 모듈 2개: `graphs/scripts/visualize_graph.py`(직접 실행 도구), `services/maintenance.py`(테스트만 사용, 1차 A2) |
| 최상위 함수·메서드 | 운영 코드(app·scripts·main·migrations·json·compose) 전체 이름 검색. 데코레이터로 등록되는 라우트·로그 핸들러 제외 | 아래 2절 7건 + 테스트에서만 쓰는 6건(3절) |
| 미사용 import | AST로 모듈 최상위 import 사용 여부 확인(문자열·`__all__` 포함) | 5건 → 0건 |
| 설정값 | `Settings` 필드 중 config.py 밖에서 읽지 않는 것 | `dwg_converter`, `stats_stale_days`(3절) |

## 2. 삭제한 것 (11개 파일, 51줄)

| 파일 | 삭제 | 근거 |
|---|---|---|
| `app/ingest/drawing/common.py` | `count_levels()` | 호출처 없음 |
| `app/ingest/drawing/detect.py` | `is_drawing_extension()`, 그것만 쓰던 `DRAWING_EXTENSIONS` | 호출처 없음(확장자 판정은 `detect_drawing`이 직접 함) |
| `app/services/drawing_pipeline.py` | `is_drawing_request()` | 호출처 없음 |
| `app/repositories/eval_batch_repository.py` | `EvalBatchRepository.update_summary()` | 호출처 없음(요약은 `finish_job`이 저장) |
| `app/repositories/permissions_repository.py` | `get_user_collection_permissions()`, 그것만 쓰던 `UserCollectionPermission`·`List` import | 호출처 없음(1차에서 유지했던 항목) |
| `app/parsers/models.py` | `LCDocument.to_dict()` | 호출처 없음(1차에서 유지했던 항목) |
| `app/graphs/nodes/retrieve.py` | import `RRF_WEIGHTS` | 모듈 안에서 쓰지 않고 테스트도 이 경로로 참조하지 않음 |
| `app/ingest/excel_vlm/render.py` | import `Sequence` | 미사용 |
| `app/routes/admin_departments.py`, `user_permissions.py`, `user_settings.py` | import `get_settings` | 미사용, 테스트에서 이 이름을 바꿔치기하지 않음 |

검증
- `py_compile` 통과. 미사용 import 재분석 0건.
- dev 컨테이너에서 `import main`과 바뀐 모듈 import 정상.
- 관련 테스트(`test_drawing_ingest`, `test_drawing_parse`, `test_eval_batch_query`, `test_department_repository`, `test_parser_resource_pull`, `tests/parsers`): 70 passed / 5 failed / 3 skipped.
  - 실패 5건은 이번 삭제와 무관하다. 지운 이름을 참조하는 테스트는 없다.
  - 도면 4건: 부서 기준 권한 변경(11-20·11-23) 이후 테스트 사용자가 403을 받는다. `qdrant-sync-20261201.md`의 테스트 정리 이슈와 같은 원인이다.
  - `test_parse_regression` 1건: 기준선 픽스처 23건이 없다(1차 보고서 기존 실패).

## 3. 남긴 것 (결정 필요)

| # | 대상 | 이유 | 제안 |
|---|---|---|---|
| K1 | `services/maintenance.py`(GC_FILES·PURGE_POINTS) | 호출처가 없어 만료 staging·참조 없는 사진 정리가 돌지 않는다. 지우면 Phase 3 계획 코드가 사라진다 | 작업 큐(`IngestJobManager`)에 연결할지 결정. 연결하지 않는다면 삭제 |
| K2 | `graphs/scripts/visualize_graph.py`, `graphs/workflow-graphs/*.png`(5월) | 사람이 직접 돌리는 그래프 그림 도구다. PNG 저장은 외부 Mermaid 서비스를 호출한다(그래프 구조만 전송, 규칙 7 경계) | `scripts/`로 옮기고 PNG 저장을 빼거나 삭제 |
| K3 | 테스트에서만 쓰는 공개 함수 6개: `DocumentRepository.update_review_due_at`, `IngestRecordRepository.count_by_document`, `SpreadsheetResourceService.read_analysis_result`, `version_visibility.documents_with_hidden_versions`·`inactive_version_keys`, `kiwi_tokenizer.is_domain_weak_term` | 테스트 보조 역할이다. 지우면 테스트도 고쳐야 한다 | 유지(효과 작음) |
| K4 | 설정 `dwg_converter`(값이 `libredwg` 하나뿐), `stats_stale_days`(통계 "갱신 필요" 판정용인데 읽는 곳 없음) | 환경변수 호환. `extra="ignore"`라 지워도 기동은 된다 | `stats_stale_days`는 문서 상태 통계에 연결할지 결정, `dwg_converter`는 삭제 가능 |

### 3-1. 결정 반영 (사용자 결정 2026-12-01)

| 항목 | 조치 |
|---|---|
| K1 | `app/services/maintenance.py` 삭제. 이를 쓰던 수집 제외 테스트 `test_ingest_queue_versions.py`에서 import와 `test_maintenance_jobs_are_scheduled_once_and_rescheduled_after_run`(앱에 없는 `ensure_maintenance_scheduled`를 시험하던 것) 삭제 |
| K2 | `app/graphs/scripts/visualize_graph.py` → `scripts/visualize_graph.py`. 루트 경로를 새 위치 기준으로, PNG 출력은 그대로 `app/graphs/workflow-graphs/`. dev 컨테이너에서 Mermaid 출력 확인(외부 PNG 호출은 막고 확인) |
| K4 | `config.py`에서 `dwg_converter`·`stats_stale_days` 삭제, 통계 테스트 3개의 가짜 설정에서 `stats_stale_days` 삭제. `import main` 정상. 통계 테스트의 수집 오류(`LOG_PATH`를 가짜 설정 모듈에서 못 찾음)는 기존과 같다 |
| 흐름도 그림 | `scripts/sheet_preview_worker.py`를 커밋 `6031997` 버전으로 되돌림(`--no-highlight` 옵션·강조 끄기 분기). 컨테이너에서 NEOCON 제조공정도 두 구간 렌더링 성공(약 6초씩). 이미 등록된 문서는 재적재해야 그림이 생긴다 |

SVN: `maintenance.py`·`app/graphs/scripts/` 삭제와 `scripts/visualize_graph.py` 추가는 SVN에 `svn delete`/`svn add`로 반영해야 한다(사용자 실행).

## 4. 리팩토링 필요 부분

우선순위는 위험(권한·데이터 정합성) → 유지보수 비용 순이다.

### 높음

| # | 내용 | 근거 | 제안 |
|---|---|---|---|
| R1 | **검색 권한 규칙이 화면 API와 다르다**(1차 A1, 미해결) | `build_metadata_filter.py:49`: `accessible_collections`가 비면 대화 주제 필터를 걸지 않는다(전체 허용). 문서 목록·원본·사진 API(`security.document_scope`)는 빈 목록이면 열람 불가다 | 규칙 8(권한 판단 한 곳). 의도를 확인한 뒤 `security.py` 한 함수로 통일 |
| R2 | **권한 조회 창구가 둘이다** | `MetadataRepository`(facade)의 `get_user_permissions`·`store_user_permission`이 `auth.py`·`ingest.py`·`build_metadata_filter.py`에서 아직 쓰인다. 같은 일을 `PermissionsRepository`가 한다고 주석에 적혀 있다 | 호출처 4곳을 `PermissionsRepository`로 옮기고 facade의 권한 메서드 삭제 |
| R3 | **오류를 삼키는 `except Exception` 148곳** | `vector_repository.py` 16, `routes/ingest.py` 8, `ingest_service.py` 8, `drawing/reader.py` 8, `collections.py` 7 | 이번 Qdrant 불일치처럼 "조용히 빈 결과"가 원인을 숨긴다. `vector_repository`부터 검색 실패와 결과 없음을 구분하는 테스트를 만든 뒤 좁힌다 |
| R4 | **테스트 기준선 붕괴** | 권한 변경 이후 403 실패(이번 4건 + `test_deletion_consistency` 7건 + `test_collection_service` 1건). `test_collection_service.py`는 설정 모듈을 전역으로 바꿔치기해 다른 파일과 같이 돌리면 충돌한다 | 공용 fixture(부서·관리자 principal)를 만들어 일괄 수정. 리팩토링 전에 먼저 해야 안전하다 |

### 중간 (파일·함수 크기)

| # | 대상 | 규모 | 제안 |
|---|---|---|---|
| R5 | `routes/ingest.py` | 1,161줄, 라우트 약 20개 | 버전(교체·복원·이력), 원본 열기·미리보기, 업로드·작업으로 라우터 분리. 권한·조회 로직은 서비스로 |
| R6 | `rag_service.query()`(236줄)와 `_query_stream_from_graph()`(138줄) | 일반·스트리밍 두 경로 | 1차에서 이력 저장만 합쳤다. 상태 준비·로그 기록·출처 조립을 공통 함수로. 저장 조건 차이(1차 3절)는 테스트로 고정한 뒤 |
| R7 | `ingest_service.delete_document()`(145줄)·`ingest_pipeline.run()`(139줄) | 삭제·보상 순서가 한 함수에 섞여 있다 | Qdrant 삭제 → 확인 → DB 표시 단계를 함수로 나눠 단계별로 테스트 |
| R8 | 검색 노드 `retrieve`(177)·`rerank`(138)·`assemble_context`(144)·`format_citations`(144) | 그래프 노드 안에 필터·점수·문맥 규칙이 모여 있다 | 노드는 상태 입출력만 하고 규칙은 `retrieval_engine` 쪽 순수 함수로. 흐름도 청크 문맥 점유 완화안(A/B/C)을 넣을 자리도 여기다 |
| R9 | 평가 모듈 `generator._run_generation`(221)·`eval_runner._aggregate_and_save_metrics`(171), `routes/evaluation.py`(813)·`evaluation_repository.py`(803) | 개발 서버 전용 기능인데 운영 코드와 같은 크기 | 운영 배포에서 끌 수 있는지 확인하고 분리. 우선순위는 낮게 |

### 낮음 (설정·정리)

| # | 내용 | 제안 |
|---|---|---|
| R10 | `Settings` 필드 176개, `getattr(settings, "…", 기본값)`로 읽는 파일 19개 | 기본값이 두 곳(config·호출처)에 생겨 서로 달라질 수 있다. 필드를 직접 읽게 통일하고 기능별 하위 설정(흐름도·도면·평가·음성)으로 묶는다 |
| R11 | 동기 DB 호출이 `async` 라우트 안에 있다(1차 A3) | 동시 질의 지연을 측정한 뒤 `asyncio.to_thread` 적용 |
| R12 | 작업 폴더 줄바꿈(CRLF) 차이가 많은 파일에 섞여 있다 | 실제 변경 검토가 어렵다. `.gitattributes`로 기준을 정하고 줄바꿈만 바꾸는 커밋을 따로 |

## 5. 마이그레이션·되돌리기

- 마이그레이션: 없음.
- 되돌리기: 2절 파일 11개의 삭제 부분을 되살린다(커밋 안 함). 지운 함수를 부르는 곳이 없어 순서는 상관없다.

## 6. 요구사항 정의서·기능 목록에 반영할 것

- 없음(기능 변경 없음). R1 결정 결과는 권한 요구사항에 명시 필요.
