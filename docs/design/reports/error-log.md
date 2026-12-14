# 오류 관리(오류 정제 로그) 개발 결과 보고서

> 작성 2026-12-03 · 설계 `docs/design/오류관리_정제로그_설계_초안_v0.1.md` · 브랜치 `refactor-1`(커밋 안 함)
> 범위: 오류 코드 7종(E01~E06, E99) 테이블 + 자동 기록 + 관리자 스크립트 + 보관 기간 정리. 화면·화면용 API 없음(PM 결정)

## 1. 변경 파일

| 구분 | 파일 | 내용 |
|---|---|---|
| 마이그레이션 | `adrag_backend/migrations/versions/0016_error_log.py` | `tb_error_code`(복합 PK code+sub_code, 초기 21행), `tb_error_log`(부분 유니크 인덱스 + 인덱스 4개) |
| 신규 | `adrag_backend/app/core/error_codes.py` | 코드 정의, 원본 신호 대응표, 적재 실패 분류 순서 |
| 신규 | `adrag_backend/app/repositories/error_log_repository.py` | upsert(같은 오류는 횟수만 증가, 하루 1행 집계), 조회·집계, 상태 변경, 보관 기간 정리 |
| 신규 | `adrag_backend/app/services/error_log_service.py` | 기록(설정 확인·정제·예외 무시), 관리자 처리(권한·검수 필수·재분류), 정리 |
| 신규 | `adrag_backend/scripts/error_log_admin.py` | 관리자 스크립트(list·summary·top-questions·set-status·reclassify·approve·export) |
| 신규 | `adrag_backend/tests/test_error_log.py` | 36개 테스트 |
| 수정 | `adrag_backend/app/core/config.py` | `error_log_enabled`(기본 false), `error_log_retention_days`(365), `error_log_detail_retention_days`(90) |
| 수정 | `adrag_backend/app/services/ingest_jobs.py` | 적재 실패 시 `record_ingest_failure` |
| 수정 | `adrag_backend/app/routes/ingest.py` | 업로드 거부·같은 파일 재등록·도면/비도면 불일치 시 `_upload_rejected`(E01) |
| 수정 | `adrag_backend/app/services/drawing_pipeline.py` | 도면 저장 완료 후 경고 2종 기록(E05 03) |
| 수정 | `adrag_backend/app/services/query_recorder.py` | 질의 로그 저장 후 E03 01~03·E04 01 기록 |
| 수정 | `adrag_backend/app/routes/voice.py` | 음성 인식 서버 502·503 기록(E06 01) |
| 수정 | `adrag_backend/main.py` | 보관 기간 정리 작업(기동 직후 1회 + 24시간마다, 켜져 있을 때만) |
| 수정 | `adrag_backend/tests/conftest.py` | 테스트마다 TRUNCATE 후 `tb_error_code` 초기 데이터 재삽입 |
| 수정 | `.env.example` | 설정 이름 3개 |
| 수정 | `docs/design/오류관리_정제로그_설계_초안_v0.1.md` | 구현하며 확정한 내용 반영 |

모든 코드 변경에 `2026.12.03(sooyeon.choi) 추가/수정 - 오류 관리` 주석을 달았다.

## 2. 요약

- **코드 7종**: E01 등록·입력 / E02 파싱·청킹 / E03 외부 연동·인프라 / E04 검색 / E05 도면 / E06 음성 인식 서버 / E99 미분류. `code`는 대분류만, 세부 번호는 `sub_code`.
- **자동 기록 지점 6곳**: 적재 실패, 업로드 거부, 새 버전 등록 거부, 도면 저장 완료, 질의 로그 저장, 음성 API 오류. 모든 지점이 `ErrorLogService` 하나를 거친다.
- **행 수 관리**: 처리 중인 행끼리만 `dedup_key`가 유니크. 같은 오류는 `occurrence_count`만 올리고, 종결·반려된 뒤 다시 나면 새 행(재발).
  - 질의 장애(E03 01~03)·음성 서버 오류(E06): 코드별 하루 1행, 대표 log_id 최대 20개
  - 검색 오류(E04): 질문마다 1행
- **정제**: URL·내부 IP·비밀값(password·token·api_key·Bearer)을 가리고 500자로 자른다. 질문·문서 원문은 저장하지 않는다(E04 반복 질문은 스크립트가 질의 로그에서 읽어 화면에만 출력).
- **승인**: 상태 변경·종결·반려는 관리자만. E02·E05는 `review`를 거쳐야 종결. E99는 종결 대신 재분류·반려.
- **기록하지 않는 것**: 시험용 일괄 질의(`batch_eval`), `validation_error`·`guardrail_blocked`·`cancelled`, 음성 형식·빈 파일·크기 초과, 도면 안내성 경고.
- **안전장치**: `ERROR_LOG_ENABLED=false`(기본)면 기록·정리 모두 하지 않는다. 기록이 실패해도 예외를 밖으로 내보내지 않는다.

## 3. 완료 기준 충족 근거

| 항목 | 결과 |
|---|---|
| 신규 테스트 `tests/test_error_log.py` | **36 passed** |
| 전체 회귀 테스트 | (아래 4절) |
| 마이그레이션 upgrade·downgrade | 테스트 세션 시작마다 `downgrade base → upgrade head` 실행 — 0016 포함 통과 |
| 초기 데이터와 코드 상수 일치 | `test_migration_seed_matches_code_constants` 통과(21행) |

신규 테스트가 확인하는 것: 적재 실패 분류 순서 11가지, 설정을 끈 상태의 무동작, 재시도 시 같은 행 증가, 질의 하루 1행 집계와 E04 건별 기록, 비오류 결과·일괄 질의 제외, 종결 후 재발 새 행, 도면 경고 2종만 기록, 업로드 거부 건별 기록, 기록 실패 시 예외 없음, 정제(IP·URL·비밀값·500자), 관리자 권한, 검수 필수 코드, 바로 종결·반려, 종결 상태 변경 금지, E99 재분류, 보관 기간 정리, 질의 기록·음성 라우트 연결.

## 4. 전체 회귀 테스트

`pytest -q -m "not e2e and not voice" --continue-on-collection-errors`: **719 passed, 37 failed, 29 skipped, 14 errors**(18분). 제 변경으로 생긴 실패는 1건(`test_error_log.py`의 음성 라우트 테스트, 다른 테스트가 남긴 가짜 설정 모듈 때문)이었고 고친 뒤 전체 수집 순서에서도 통과했다. 나머지는 **이번 변경과 무관한 기존 실패**로 판단했다.

| 구분 | 내용 | 근거 |
|---|---|---|
| 수집 오류 10건 | `aiplus_common` 모듈 없음, 앞선 테스트가 `app.core.config`를 가짜 모듈로 바꿔 `app/routes/ingest.py:118`에서 실패 | 새 import 줄을 모두 뺀 상태로도 같은 10건이 나옴(직접 비교) |
| 403 Forbidden 계열(문서 버전·복원·도면 업로드·다중 업로드·모델명·삭제 정합성) | 업로드·버전 API가 권한 검사에서 403 | 파일별 단독 실행에서도 같은 실패. 오류 관리 코드가 호출되기 전 단계 |
| `test_database_migrations.py` 3건 | head 기대값이 `0010_drawing_ingest_steps`, 테이블 수 기대값 32로 고정 | 0011 이후로 이미 맞지 않는 기대값(0015 기준에서도 실패). 이번에 테이블 2개가 늘어 38 |
| 그 밖(평가·인증 의존성·파서 회귀 등) | 단독 실행 시 통과하거나, 오류 관리와 관계없는 모듈의 실패 | 실패 메시지에 오류 관리 모듈이 나오지 않음 |

> 기존 실패는 이번 범위가 아니라서 고치지 않았다. 특히 `test_database_migrations.py`의 고정 기대값과 403 계열은 별도로 정리가 필요하다(7절).

## 5. 마이그레이션

- **있음**: `0016_error_log`(신규 테이블 2개). 기존 테이블 변경 없음.
- dev 컨테이너는 기동 시 `init_database.py`(`alembic upgrade head`)로 자동 적용된다. 이미 떠 있는 컨테이너는 코드만 다시 읽으므로(`--reload`) 재시작해야 적용된다.
- 운영은 `deploy/webwas/chatbot/deploy.sh` 5단계가 `init_database.py`를 실행하므로 자동 적용된다. 단, `SKIP_MIGRATE=1`이나 `--frontend-only`로 실행하면 적용되지 않는다.
- 운영에서 켜려면 `.env`에 `ERROR_LOG_ENABLED=true`.

## 6. 되돌리는 방법

1. 즉시 중단: `ERROR_LOG_ENABLED=false`(기본값) 후 재기동 — 기록·정리 모두 멈춘다.
2. 완전 제거: `alembic downgrade 0015_web_sessions` — 두 테이블 삭제(오류 기록도 사라짐). 그 뒤 코드 되돌리기.

## 7. 남은 이슈

| 번호 | 내용 |
|---|---|
| 1 | 운영에서 켜려면 운영 `.env`에 `ERROR_LOG_ENABLED=true` 추가 필요(마이그레이션은 `deploy.sh`가 자동 적용) |
| 2 | TTS 오류 미포함 — 백엔드 코드에서 TTS 처리 지점을 찾지 못함(설계 Q-3) |
| 3 | 적재 중 연결·시간 초과 분류(E03 04)는 실제 장애 데이터로 검증하지 못함(dev 적재 실패 0건). 분류가 안 되면 E99로 남고 관리자가 재분류 |
| 4 | dev 컨테이너에서 실제 오류를 일으켜 보는 확인은 하지 않음(WSL docker 미사용). 기동 후 잘못된 확장자 업로드 등으로 확인 권장 |
| 5 | 기존 테스트 정리 필요(이번 범위 밖): 수집 오류 10건, 업로드·버전 API 403 계열, `test_database_migrations.py` 고정 기대값(head·테이블 수). 403 때문에 업로드 거부 기록 경로는 라우트 단위 테스트로 확인하지 못했고, 서비스 단위 테스트로만 확인함 |

## 8. 요구사항 정의서·기능 목록에 반영할 것

- 요구사항 정의서: 오류 관리 요구사항 신규 ID 채번 — 오류 코드 7종, 처리 기준, 관리자 검수 승인(E02·E05), 보관 기간(종결 후 1년, 상세 90일)
- 프로그램·기능 목록: 오류 기록 서비스, 관리자 스크립트, 보관 기간 정리 작업
- 테이블 정의서: `tb_error_code`, `tb_error_log`
