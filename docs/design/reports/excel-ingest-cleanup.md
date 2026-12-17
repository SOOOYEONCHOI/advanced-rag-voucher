# 엑셀 업로드 처리 경로 정리 — 2026-12-16

관련: 변경로그 D-32, F-2-01·F-3-01~04, R1-1·R2-1~3·R3-1·R3-2, UI-12(업로드), API `/api/ingest/upload`·`/api/ingest/options`·`/api/parse/preview`

## 1. 요약

엑셀 업로드 처리 경로가 두 갈래로 남아 있어서 코드가 복잡했다.

| 경로 | 정리 전 처리 대상 | 정리 후 |
|---|---|---|
| excel_ingest 경로(`app/ingest/excel_*`) | xlsx·xlsm·xls | **xlsx·xlsm·xltx·xltm·xls 전부** |
| docling 스프레드시트 경로(파서 IR → `SpreadsheetChunker`) | 서식 파일 xltx·xltm만(`EXCEL_PARSE_MODE`가 D-31에서 `backend`로 고정) | **삭제** |

사용자 결정(2026-12-16, 질문 3개 모두 제안안):
1. 서식 파일(xltx·xltm)은 excel_ingest로 보낸다 → docling 스프레드시트 경로 전체 삭제.
2. 호출하는 곳이 없는 사진 분석 등록 API는 **코드만 삭제**하고 테이블(`tb_spreadsheet_resource_analyses`)은 남긴다(마이그레이션 없음).
3. 범위: 사용하지 않는 로직 삭제 + 리팩터링 1~5(6번 `sheet_preview_service._render_sheet_preview` 공개 함수화는 제외).

조사 중 확인한 사실: docling-parser에서 resource(사진 원본)를 만드는 곳은 스프레드시트 파서(`app/spreadsheets/parser.py`)뿐이다. 그래서 백엔드의 **파서 resource staging·회수(pull)·push 수신 API·만료 정리**도 docling 스프레드시트 경로 전용이었고, 결정 1에 따라 함께 삭제했다. docling-parser 서버 코드는 수정하지 않았다(절대 규칙 5).

## 2. 삭제한 것

| 구분 | 내용 |
|---|---|
| 모듈(4) | `app/parsers/chunkers/spreadsheet.py`(553줄), `app/parsers/utils/spreadsheet_converter.py`, `app/parsers/spreadsheet_contract.py`, `app/services/parser_resource_puller.py` |
| docling 로더 | 스프레드시트 IR 매퍼(`_map_spreadsheet_result`), 결과에 `parse_job_id` 붙이기, `document_id`·`callback_url` 전송. `resource_delivery`는 `pull` 고정값으로 계속 보낸다(파서는 값이 없으면 push로 보고 콜백 주소를 검사하므로) |
| 청킹 프로세서 | 스프레드시트 분기·`document_id` 인자, `spreadsheet` 청커 등록, 파서 설정 `spreadsheet_*` 9개 |
| 파이프라인 | `EXCEL_PARSE_MODE` 분기, 파서 resource 회수·staging 표시·commit·rollback, `EXCEL_IMAGE_LINK_ALL`이 꺼졌을 때의 Step `image_ids` 기준 사진 연결(`resource_lookup`·`resource_ids_for`·`by_sheet_image`) |
| resource 서비스·저장소 | `stage_upload`·`commit_parse_job`·`rollback_parse_job`·`cleanup_expired_staging`·실행 중 job 표시, 분석 등록·조회, `max_upload_bytes` 인자, staging·분석 테이블 SQL |
| API | `POST /internal/ingest-jobs/{parse_job_id}/resources`, `POST /internal/spreadsheet-resources/{id}/analyses`, `GET /api/spreadsheet-resources/{id}/analyses` |
| 업로드 검증 | `.xls` 거부 분기(`LEGACY_XLS_UPLOAD_MESSAGE`), `/ingest/options`의 `excel_parse_mode` 응답 키 |
| 설정 키(7) | `EXCEL_PARSE_MODE`, `EXCEL_IMAGE_LINK_ALL`, `BACKEND_CALLBACK_URL`, `RESOURCE_INTERNAL_API_KEY`, `RESOURCE_MAX_UPLOAD_BYTES`, `RESOURCE_STAGING_TTL_HOURS`, `RESOURCE_DELIVERY` → `REMOVED_ENV_KEYS`에 추가(남아 있으면 기동 로그에 이름만 경고) |
| 프런트 | `useDocumentUpload.js`의 `.xls` 거부·엑셀 문서 유형 검사 분기(서버가 이미 무시하던 조건) |
| 테스트(7) | `test_spreadsheet_chunker`·`_quality`·`_contract`·`_pipeline_integration`·`_resource_analysis`, `test_excel_docling_mapping`, `test_parser_resource_pull` |

## 3. 리팩터링

| 번호 | 내용 | 파일 |
|---|---|---|
| 1 | `ChunkStep._run_excel_ingest`(약 70줄)의 조립 로직을 `build_excel_parse_result`로 옮겼다. 처리 순서와 결과(`parse_result`·사진 계획·흐름도 그래프·요약)는 같다 | 새 파일 `app/ingest/excel_pipeline.py`, `app/services/ingest_pipeline.py` |
| 2 | `run_excel_ingest`의 키워드 인자 9개를 `ExcelIngestOptions` 하나로 묶었다. 적재 경로는 `ExcelIngestOptions.from_settings(settings)`, 직접 호출(테스트·평가 스크립트)은 기본값(흐름도 보강·일반 엑셀 판정 꺼짐)을 쓴다. `getattr(settings, "flowchart_geom_enabled", False)`처럼 실제 기본값(True)과 반대로 적힌 기본값이 사라졌다 | `app/ingest/excel_runner.py` |
| 3 | `parse_job_id=f"excel-{…}"` 세 번 계산 → 한 번 | `app/ingest/excel_pipeline.py` |
| 4 | 엑셀 확장자 정의 4곳(`OOXML_SPREADSHEET_EXTENSIONS`·`EXCEL_INGEST_EXTENSIONS`·`LEGACY_XLS_EXTENSION`·`routes/ingest.py`의 직접 쓴 집합) → `file_router.EXCEL_EXTENSIONS` 한 곳. 프런트는 `/ingest/options`의 `excel_ingest_extensions`만 쓴다 | `app/ingest/file_router.py`, `app/parsers/document_types.py`, `app/routes/ingest.py`·`parse.py`, `useDocumentUpload.js` |
| 5 | `_validate_upload_options`가 엑셀 여부 플래그를 돌려주지 않고, `_store_upload_tmp`가 확장자로 직접 판단한다. `resolve_parse_route`의 `mode` 인자 삭제 | `app/routes/ingest.py`, `app/ingest/file_router.py` |

## 4. 동작 변화

- **서식 파일(xltx·xltm)**: docling 파서 대신 excel_ingest로 처리한다(청크 형식·사진 연결·흐름도·확인용 md가 xlsx와 같아짐). 이미 docling 경로로 적재된 서식 파일 문서는 재등록해야 바뀐다. dev DB에는 해당 문서가 0건이었고, 운영 DB는 접속하지 않아 확인하지 못했다.
- **파싱 미리보기 API(`/api/parse/preview`)**: 엑셀을 400으로 거부한다(엑셀 전용 처리기는 업로드 API에서만 동작). 프런트는 이 API를 호출하지 않는다.
- **적재 실패 보상**: 파서 staging이 없어져 상태가 `rolled_back`(사진 저장을 시작한 경우 문서 resource 삭제) / `not_required` 두 가지가 됐다(`preserved_for_retry` 없음). 엑셀은 원래 staging을 쓰지 않아 동작이 같다.
- **기동 시 resource 정리**: 삭제 실패 재시도·고아 폴더 정리·사용량 기록만 한다(로그 키 `removed_staging` 삭제).
- **사진 분석 테이블**: `tb_spreadsheet_resource_analyses`·`tb_spreadsheet_staging_resources`는 그대로 남지만 코드에서 읽거나 쓰지 않는다. 문서 삭제 시 분석 행을 지우던 호출도 없앴다(행이 생기지 않으므로 영향 없음).
- 프런트: 업로드 옵션 조회가 실패하면 엑셀 파일을 "지원하지 않는 형식"으로 표시한다(이전에는 xlsx 계열만 docling 기준으로 받았다). 서버는 그대로 받는다.

## 5. 완료 기준 충족 근거

- 엑셀 관련 집중 테스트(수정 전후 같은 파일 묶음, `--continue-on-collection-errors`): 결과는 6절.
- `ChunkStep`이 xltx를 docling 없이 excel_ingest로 처리하는 테스트(`test_xltx_template_goes_to_excel_ingest`), 업로드 API가 xls·xlsx·xltx를 받는 테스트(`test_upload_accepts_xls_xlsx_and_template`)를 추가했다.
- resource 서비스 테스트 3건(다운로드 권한·목록 권한·삭제 실패 재시도)은 staging 대신 확정 행을 직접 만들어 다시 썼다. 삭제 재시도 테스트는 옛 설계 때문에 건너뛰던 것을 현재 삭제 방식(`status='deleted'`)으로 고쳐 다시 켰다.

## 6. 테스트 결과

`python -m pytest tests -m "not e2e and not voice" --continue-on-collection-errors` (로컬, 테스트 DB `rag_chatbot_test`)

| 실행 | 통과 | 실패 | 건너뜀 | 오류 |
|---|---|---|---|---|
| 12-16 기준선(D-31 후, 메모리 기록) | 987 | 35 | 38 | 14 |
| 이번 변경 후 전체 실행 | 916 | 37 | 33 | 14 |
| 새 실패 2건 수정 후(해당 테스트 재실행 5 passed 반영) | 918 | 35 | 33 | 14 |

- 실패 35건·오류 14건은 모두 기준선 실패 목록(`baseline_g0_fail.txt`)에 있던 것이다. 기준선에 있던 `test_parse_regression::test_no_fixture_disappeared_silently`는 12-15부터 통과하던 항목이다.
- 새로 났던 실패 2건은 옛 인자를 쓰던 테스트였다(`test_answer_images`: `SpreadsheetResourceService`의 `max_upload_bytes`, `test_document_type_selection`: `_resolve_document_type`의 `is_spreadsheet`). 테스트를 고쳐 통과했다.
- 통과 수 감소(987 → 918)는 docling 스프레드시트 경로 테스트 7개 파일 삭제와 resource 서비스 테스트 재작성(staging 테스트 삭제) 때문이다.
- 엑셀 관련 집중 실행(같은 파일 묶음): 수정 전 24 실패·2 오류 → 수정 후 기존 실패 3건(`test_excel_ingest_pipeline_sample` 2, `test_excel_ingest_routing::test_backend_mode_xlsx_skips_docling_and_indexes`)이 통과로 바뀌었다. `test_document_version_restore` 5건 실패는 기준선에서 수집 오류였던 파일이 수집된 뒤 기존과 같은 원인(업로드 응답 403 → `KeyError: 'job_id'`)으로 실패한 것이다.
- 로컬 Python에 langgraph가 없어 `main.py` import는 확인하지 못했다(문법 검사만 통과). 그래프 테스트는 기존처럼 건너뛴다.

## 7. 마이그레이션 여부

없음. 테이블은 그대로 두었다.

## 8. 되돌리는 방법

이 변경은 로컬 커밋 `2ea1466`(브랜치 `refactor-1`)에 D-30·D-31 변경과 함께 들어 있다(이 세션이 만든 커밋 아님). 이후 다른 세션이 백엔드 주석·docstring만 정리했다(미커밋, AST 동일). D-32만 되돌리려면 2절·3절 파일을 `2ea1466^` 기준으로 비교해 해당 부분만 되돌리고, 삭제한 모듈 4개·테스트 7개는 `git checkout 2ea1466^ -- <경로>`로 복구한다. 같은 파일(`config.py`·`docling_loader.py`·`parser_resource_puller.py`)에 D-31 변경이 섞여 있으므로 파일 단위로 통째로 되돌리면 D-31도 함께 사라진다.

## 9. 남은 이슈

- 운영 `.env`(`deploy/webwas/opt/yest/chatbot/.env`)에 삭제 키 4개(`RESOURCE_INTERNAL_API_KEY`, `RESOURCE_DELIVERY`, `EXCEL_PARSE_MODE`, `EXCEL_IMAGE_LINK_ALL`)가 남아 있다. 동작에는 영향이 없고 기동 시 `event=config_ignored_keys`로 이름만 경고한다. 운영 `.env` 정리는 D-31과 같이 사용자 판단.
- docling-parser 서버의 스프레드시트 파서·resource 보관(`app/spreadsheets`, `app/resources`)과 `RESOURCE_DELIVERY` 설정은 이제 백엔드가 쓰지 않는다. 서버 코드 수정은 절대 규칙 5에 따라 하지 않았다.
- 사용하지 않는 테이블 2개(`tb_spreadsheet_staging_resources`, `tb_spreadsheet_resource_analyses`) 삭제는 Alembic revision이 필요해 이번에 하지 않았다.
- `/api/parse/preview`는 프런트에서 호출하지 않는다. 남길지 별도 결정이 필요하다.
- 리팩터링 6번(`excel_vlm/render.py`가 `sheet_preview_service._render_sheet_preview` 비공개 함수를 가져다 씀)은 이번 범위에서 제외했다.
- `scripts/gen_table_definition.py`의 테이블 설명에 staging·분석 테이블 사용처가 옛 내용으로 남아 있다(산출물 재생성 시 갱신).

## 10. 요구사항 정의서·기능 목록에 반영할 것

- F-2-01·R1-1: "엑셀(xlsx·xlsm·xltx·xltm·xls)은 모두 엑셀 전용 처리기로 처리, 문서 유형·파서 선택 무시".
- 화면·API 목록: `/internal/ingest-jobs/{id}/resources`, `/internal/spreadsheet-resources/{id}/analyses`, `/api/spreadsheet-resources/{id}/analyses` 삭제. `/api/ingest/options` 응답에서 `excel_parse_mode` 삭제.
