# SQLite 흔적 정리 (PostgreSQL 전용화) — 2026-12-14

관련 ID: 검토 Q-15.7(미결 이슈 목록), refactor-1 보고서 A7, DB-01(Phase 1.5)

## 1. 요약

Phase 1.5에서 DB를 PostgreSQL로 옮긴 뒤에도 코드에 남아 있던 SQLite 시절 흔적을 모두 걷어냈다.

| 구분 | 전 | 후 |
|---|---|---|
| SQL 자리표시자 | SQL을 `?`로 쓰고 `database.py`의 `to_driver_sql`이 실행 직전 `%s`로 변환 | SQL을 psycopg 문법 `%s`로 직접 씀, 변환 함수 삭제 |
| SQL 리터럴 `%` | 변환 함수가 자동으로 `%%` 이스케이프 | 코드에 `%%`로 직접 씀(파라미터가 없어도 빈 튜플을 넘기므로 규칙 동일) |
| 이관 도구 | `migrate_sqlite_to_postgres.py`, `check_sqlite_quality.py`, 테스트 1개 | 삭제(운영·dev 모두 이관 완료, SVN 이력에 남음) |
| 주석·로그·문서 | "SQLite 레코드", "SQLite 저장 형식" 등 | "DB" 또는 PostgreSQL 기준 표현 |
| 설정 이름 `sqlite_db_path` | (refactor-1에서 이미 config에서 제거) 테스트 가짜 설정·`.db` 경로 변수 잔존 | 테스트의 `.db` 경로 변수 제거, `instance_dir` 이름으로 정리 |

결정(사용자, 2026-12-14): 이관 스크립트 삭제 / `?` 전부 `%s`로 변환 / 과거 설계서·Phase 보고서는 이력으로 유지하고 현행 문서만 수정.

## 2. 변경 파일

- 삭제 3: `adrag_backend/scripts/migrate_sqlite_to_postgres.py`, `adrag_backend/scripts/check_sqlite_quality.py`, `adrag_backend/tests/test_migrate_sqlite_to_postgres.py`
- 앱 43: `app/repositories/database.py`(변환 함수 삭제), SQL 변환 38개(`app/repositories/` 21, `app/routes/` 7, `app/services/` 7, `app/graphs/images.py`, `app/utils/browser_session.py`, `app/utils/security.py`), 주석만 4개(`app/core/storage_paths.py`, `app/parsers/metadata_schema.py`, `app/repositories/vector_repository.py`, `app/services/rag_service.py`)
- 스크립트·마이그레이션 10: SQL 변환 7(`scripts/check_version_restore_availability.py`, `create_admin.py`, `error_log_admin.py`, `eval_excel_retrieval.py`, `eval_image_answer.py`, `rebuild_kiwi_bm25.py`, `verify_chat_mockup_api.py`), 문구 3(`scripts/gen_table_definition.py`, `init_database.py`, `migrations/versions/0001_baseline.py` docstring)
- 테스트 36: SQL 변환 32 + 직접 수정 4(`test_database_migrations.py`, `test_error_log.py`, `test_storage_paths.py`, `test_login_history_repository.py`)
- 설정·배포: `.gitignore`, `adrag_backend/.dockerignore`, `deploy/webwas/chatbot/build_package.sh`(묶음 검사에서 `*.sqlite*` 제외, `*.db` 검사는 유지), 로컬 `.env`·`deploy/webwas/opt/yest/chatbot/.env` 주석(SVN 미반영 파일)
- 문서: `README.md`, `CLAUDE.md`(이관 명령 삭제), `docs/design/운영배포_가이드_서버별_v1.1.md`(경로 표·이관 절차·R-8), `03_테이블_정의서_현행_v1.0.md`, `06_미결_이슈_목록.md`(Q-15.7 해결), `운영_서비스구성도_nginx_v1.0.md`

변환 방법: 토큰 단위 스크립트로 DB 래퍼(`DatabaseManager`)를 쓰는 파일의 SQL 문자열만 골라 `?`→`%s`, `%`→`%%`를 적용(작은따옴표 리터럴·주석 안은 제외)하고, f-string 안의 `'?' * n`/`'?' for _ in` 4곳은 직접 수정했다. psycopg를 직접 쓰는 스크립트(`gen_table_definition`, `precheck_selfcheck`, `verify_selfcheck`, `tests/conftest.py`)는 이미 `%s` 문법이라 제외했다. 테스트 데이터 `ValueError("?")`는 SQL이 아니므로 유지했다.

## 3. 완료 기준 충족 근거

| 검증 | 결과 |
|---|---|
| 전체 테스트(로컬, `-m "not e2e and not voice"`) | 914 passed / 36 failed / 29 skipped / 14 errors, 24분 47초 |
| 기준선(12-10) 대비 | 기준선 918/36/29/14. 통과 −4 = 삭제한 이관 테스트 4개. **실패·오류 목록 50건이 기준선(`_pytest_tmp/baseline_g0_fail.txt`)과 완전히 같음** — 신규 실패 0, 사라진 실패 0 |
| langgraph 테스트(dev 컨테이너: `test_answer_images`·`test_eval_dataset`·`test_eval_e2e`·`test_rag_stream`·`test_unified_auth_routes`) | 56 passed / 2 failed. 실패 2건은 이번 변경과 무관: `test_unified_auth_routes`(기존 `ui_type`), `test_eval_dataset::test_deictic_filter_and_prompt`(작업 전부터 미커밋 상태인 `app/evaluation/dataset/prompts.py` 문구 변경, 테스트 파일·프롬프트 파일 모두 이번에 수정 안 함). 기존 실패였던 `test_rag_stream`(가짜 설정에 `sqlite_db_path` 없음)은 통과 |
| 잔여 검색 `sqlite`(대소문자 무시) | 앱·스크립트·테스트·설정 0건. 남은 곳은 4절 |
| 수정 파일 94개 구문 검사 | 전부 통과 |

## 4. 의도적으로 남긴 곳

- 과거 이력 문서: `reports/phase-1*.md`·`phase-2.md`·`phase-4a.md`·`refactor-1.md` 등 보고서, `05_DB_스키마_보완안_v1.0.md`, `엑셀_적재_검색_사진_흐름_분석_v1.0.md`, 이 보고서
- `deploy/webwas/opt/yest/maip/`: 다른 팀(MAIP) 프로젝트
- `deploy/webwas/mnt/a/chatbot/offline/docker-rpms/` `SHA256SUMS`·`repomd.xml`: RPM 저장소 표준 메타데이터(`*-primary.sqlite.bz2`). 지우면 폐쇄망 설치 불가

> 2026-12-15 문서 정리: PostgreSQL 전환 설계서는 전환·전용화 완료에 따라 삭제했다. 위의 과거 설계서 유지 결정 중 해당 문서만 변경하며, 전환 결과는 `phase-1_5.md`와 이 보고서에 남긴다.

없음(Alembic revision 추가·변경 없음, `0001_baseline` docstring 문구만 수정). 운영 반영은 일반 수정 배포와 같다.

## 6. 되돌리는 방법

`svn revert`(또는 git의 해당 파일 되돌리기)로 2절 파일을 되돌리고 삭제한 3개 파일을 SVN 이력에서 복구한다. 일부만 되돌리면 안 된다: `database.py`의 변환 함수 없이 `?` SQL이 남으면 PostgreSQL 문법 오류가 난다.

## 7. 남은 이슈·주의

- 앞으로 SQL은 `%s`, 리터럴 `%`는 `%%`로 쓴다(README·`database.py` docstring에 기재). 변환 계층이 없어졌으므로 PostgreSQL JSON 연산자 `?`·`?|`·`?&`도 SQL에 그대로 쓸 수 있다.
- 이번 변경 대상 파일 다수에 refactor-1의 미커밋 변경이 함께 있어 diff가 섞여 보인다.

## 8. 요구사항 정의서·기능 목록에 반영할 것

없음.
