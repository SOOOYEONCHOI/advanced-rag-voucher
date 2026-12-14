# Qdrant·DB 불일치 정리 및 재발 방지 보고서 (2026-12-01)

## 1. 요약

- **증상**: 흐름도 보강을 켜고 재등록한 뒤 기존에 잘 나오던 답변과 사진이 나오지 않았다. 문서·대화 주제를 화면에서 지워도 Qdrant에 남는 것으로 보였다.
- **원인**: 11-30에 dev DB를 새로 만들었지만 Qdrant 볼륨은 남았다. 같은 이름으로 대화 주제를 다시 만들 때 `create_collection()`이 기존 컬렉션(409)을 그대로 이어 써서, DB에 없는 예전 문서가 검색 상위에 섞였다.
  - 버전 필터(`version_visibility`)는 DB에 있는 문서만 알기 때문에 이런 문서를 걸러내지 못한다.
  - 사진은 DB에서 찾으므로 0장이 나왔다.
  - 흐름도 처리와 화면 삭제는 원인이 아니었다.
- **화면 삭제 확인**: 문서 삭제(`ingest_service.delete_document`)와 대화 주제 삭제(`collection_service.delete_collection`) 모두 Qdrant를 먼저 지우고 남은 수까지 확인한다. dev에서 실제로 확인했다(4절).
- **조치**: dev 미등록 데이터 정리, 정리 도구(dev 자동·수동, 운영 수동), 재발 방지 4건, 운영 절차서.

## 2. 변경 파일

| 구분 | 파일 | 내용 |
|---|---|---|
| 신규 | `adrag_backend/app/services/qdrant_unregistered_cleanup.py` | 정리 규칙 본체. DB에 없는 컬렉션과, 행이 없거나 삭제 표시된 문서의 포인트를 지운다. dev 또는 `allowed_database` 일치일 때만, 적재 중이면 거부 |
| 신규 | `adrag_backend/scripts/cleanup_qdrant_unregistered.py` | 수동 도구. 기본 미리보기, `--apply`, 운영은 `--database <DB 이름>` |
| 신규 | `adrag_backend/tests/test_qdrant_unregistered_cleanup.py` | 16건 |
| 수정 | `adrag_backend/init_database.py` | 빈 DB로 기동하고 `DEV_RESET_QDRANT_ON_FRESH_DB`가 켜져 있으면 정리 |
| 수정 | `docker-compose.dev.yml` | `DEV_RESET_QDRANT_ON_FRESH_DB=${…:-true}` |
| 수정 | `adrag_backend/app/core/config.py` | `qdrant_reject_leftover_collection`(기본 true), `qdrant_startup_consistency_check`(기본 true) |
| 수정 | `adrag_backend/app/repositories/vector_repository.py` | `count_points()` |
| 수정 | `adrag_backend/app/services/collection_service.py` | 대화 주제 생성 시 Qdrant에 데이터가 남은 같은 이름 컬렉션이 있으면 거부(`_ensure_no_leftover_qdrant_data`) |
| 수정 | `adrag_backend/app/routes/collections.py` | 위 거부를 409로 응답 |
| 수정 | `adrag_backend/app/services/ingest_pipeline.py` | 적재 실패 보상에서 Qdrant 삭제 결과를 확인하고, 실패하면 오류 로그를 남기고 재시도 표시 |
| 수정 | `adrag_backend/main.py` | 기동 시 DB·Qdrant 비교 경고(백그라운드, 읽기만) |
| 수정 | `adrag_backend/tests/test_collection_service.py` | 가짜 저장소 `count_points`, 생성 거부 테스트 3건 |
| 신규 | `docs/design/운영_Qdrant_미등록데이터_정리_절차_v1.0.md` | 운영 절차(미리보기 → 스냅샷 → 정리 → 확인 → 되돌리기) |
| 수정 | `docs/design/운영배포_수정배포_가이드_v1.1.md` | §4.5 표에 절차서 연결 |
| 수정 | `CLAUDE.md` | 자주 쓰는 명령 1줄 |

마이그레이션은 없다.

## 3. 테스트

| 파일 | 결과 |
|---|---|
| `tests/test_qdrant_unregistered_cleanup.py` | 16 passed |
| `tests/test_dev_admin_bootstrap.py` | 7 passed |
| `tests/test_collection_service.py` | 8 passed, 1 failed (`test_require_collection_manager_rejects_other_user`: 가짜 사용자에 `department_id` 없음) |
| `tests/test_deletion_consistency.py` | 9 passed, 7 failed (삭제 API가 권한 검사에서 403) |

실패 8건은 11-20·11-23 부서 기준 권한 변경 이후 테스트가 맞춰지지 않은 것으로, 이번 변경 경로와 무관하다. `test_collection_service.py`는 설정 모듈을 가짜로 바꾸므로 다른 파일과 한 번에 돌리면 수집 단계에서 충돌한다. 파일별로 돌린다. 전체 테스트는 돌리지 않았다.

## 4. dev 확인

**정리**
- 컬렉션 6개를 지웠다: `AIE_C2`, `AIE_임베딩 차원 변경`, `AIE_중대재해처벌법`, `eogns5514_테스트`, `manual_mgr_조립1팀 작업표준`, `user01_조립 작업표준`.
- `AIE_NEOCON C2`에서 예전 사본 2개(486개), `AIE_산업안전보건법`에서 예전 법령 2개(630개)를 지웠다.
- 정리 전에 8개 컬렉션 스냅샷을 떴다(`rag-qdrant-dev:/qdrant/snapshots/`, 약 180MB).
- 적재 중 안전장치는 사용자 승인으로 이번만 우회했다. 지울 목록이 미리 확인한 목록과 정확히 같을 때만 지우는 일회용 스크립트로 실행했다.

**질의**: 정리 후 "8계통 검사 참고 사진 및 검사 방법"은 출처가 지금 문서뿐이고 사진 4장이 나왔다(정리 전 0장). "볼트 체결 시 주의사항은?"은 사진 2장이 나왔다.

**기동 점검 로그**: 정리 전 `event=qdrant_consistency status=mismatch collections=6 documents=4 points=1116`.

**삭제 확인**
- **화면**: 11:12에 AIE가 NEOCON 문서(`71ad9245…`)를 삭제했다. 그 문서의 Qdrant 포인트 253개가 0개가 됐다.
- **API 재현** (`/api` 경로, 시험 엑셀 2개):

| 단계 | 결과 |
|---|---|
| 대화 주제 생성 | 201, Qdrant 컬렉션 생성 |
| 문서 A·B 등록 | A=1개, B=1개 |
| 문서 A 삭제 | 200, `deleted_vector_count=1`, `remaining=0`. 삭제 후 A=0, B=1 |
| 대화 주제 삭제 | 200, `qdrant_collection_deleted=True`. 삭제 후 Qdrant 컬렉션 없음 |

**최종 상태**: Qdrant 컬렉션 2개(`AIE_NEOCON C2`, `AIE_산업안전보건법`). 문서별 포인트가 DB 문서 5개와 일치한다.

## 5. 되돌리는 방법

- **코드**: 위 파일의 변경을 되돌린다(커밋 안 함). 설정으로만 끄려면 다음 값을 false로 둔다.
  - `QDRANT_REJECT_LEFTOVER_COLLECTION=false`
  - `QDRANT_STARTUP_CONSISTENCY_CHECK=false`
  - `DEV_RESET_QDRANT_ON_FRESH_DB=false`
- **dev 데이터**: 스냅샷으로 복구한다(운영 절차서 §4와 같은 방법, `rag-qdrant-dev` 기준).

## 6. 남은 이슈

1. **운영 반영**: 이 판을 배포한 뒤 운영 기동 로그의 `event=qdrant_consistency`를 확인한다. `mismatch`이면 운영 절차서대로 정리한다(사용자 실행).
2. **흐름도 청크의 문맥 점유**: 판단 노드 이름이 검사 시트 이름과 같은 "○○ 항목" 질문에서 흐름도 청크가 문맥을 차지한다. 완화안 A/B/C 결정 대기(`flowchart-vlm-6.md` §4).
3. **흐름도 그림 렌더링**: 11-30 등록에서 `RenderError`(그림 0장). 원인을 확인하지 않았다.
4. **테스트 정리**: 권한 변경 이후 맞지 않는 테스트 8건(3절).
5. **부작용**: 코드를 고칠 때마다 dev 백엔드가 자동 재시작돼 진행 중이던 법령 PDF 적재가 처음부터 다시 돌았다. 적재는 결국 완료됐다.
