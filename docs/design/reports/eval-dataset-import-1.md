# 질의셋 업로드 → 평가 데이터셋 1단계 구현 보고

작성 2026-12-04 · sooyeon.choi
설계: `docs/design/reports/eval-dataset-import-design-v0.1.md`(결정 사항 9장 확정 반영)
관련 ID: TST-02(검증 질의셋), TST-01(평가 도구), F-6-05 · F-7-01, R8-7, UI-16(평가 데이터셋 화면), API-EVAL-IMPORT
근거: 자체검증 결과보고서 3.2 ②("검증 질의셋 DS-01 v1.0(100건)을 평가 도구에 등록하고 질의 건수와 파일 해시값을 기록한다")

---

## 1. 무엇을 만들었나

사람이 만든 질의셋 파일(엑셀·CSV)을 올리면 **평가 실행에 필요한 요소를 채워 평가 데이터셋으로 만드는 등록 경로**를 추가했다.
핵심은 엑셀에 적힌 사람의 표기("근거 문서명", "근거 시트명")를 평가 실행이 쓰는 **근거 청크 ID(Qdrant 포인트 ID)** 로 바꿔 주는 것이다.

- 업로드 → 열 인식·행 검증 → 근거 청크 자동 매칭 → 데이터셋·QA 항목 적재(상태 `review`) → 요약 응답
- 검수(승인·수정·반려) → `finalize` → 골드셋 → 평가 실행은 **기존 화면·API를 그대로 쓴다**
- 기존 **LLM 자동 생성 경로(`POST /eval/datasets`, "테스트셋 생성" 버튼)는 건드리지 않았다** — 별개의 추가 기능이다

범위에서 뺀 것(설계 8장 2·3단계): 검수 화면의 근거 청크 편집 UI, `self_valid_rank` 기록, 대용량 백그라운드 처리, 재업로드 버전 갱신

## 2. 확정한 결정 사항

| | 결정 | 효과 |
|---|---|---|
| Q-1 질의 유형 | 매핑 + 태그(CHECK 유지) | **마이그레이션 0건**. 유형별 정답률은 `segment='tag:src:…'`로 집계 |
| Q-2 근거 내용 열 | 선택 열(있으면 우선, 없으면 정답 답변+핵심 요소) | 질의셋 엑셀을 고치지 않고 시작 가능. 대체 입력은 `auto_weak`로 표시해 검수 필수 |
| Q-3 미매칭 확정 | 검수 화면만 | 엑셀 업·다운로드(0012 방식) 미구현 |
| Q-4 재업로드 | 새 데이터셋 | 끝난 회차의 결과가 바뀐 질의를 가리키는 일이 없다 |
| Q-5 컬렉션 | 1개 제한 | 스키마(단일 FK) 그대로 |
| Q-6 기대 사진 | 보관만(`source_meta_json`) | 이미지 포함률 자동 산출은 별도 설계 |

## 3. 변경 파일

### 신규

| 파일 | 줄 | 내용 |
|---|---|---|
| `adrag_backend/app/evaluation/dataset/queryset_reader.py` | 159 | 질의셋 파일 읽기·열 별칭 인식(10역할)·행 검증. 파일 읽기는 `batch/file_reader.read_table` 재사용 |
| `adrag_backend/app/evaluation/dataset/importer.py` | 292 | 매칭 입력 구성 → `gold_matcher.match_all` 호출 → 유형 매핑 → 적재 → 요약 |
| `adrag_backend/tests/test_eval_dataset_import.py` | 459 | 테스트 20개(7장 검증 계획 전 항목) |

### 수정

| 파일 | 내용 |
|---|---|
| `app/core/config.py` | 설정값 7개 추가(아래 4절) |
| `app/routes/evaluation.py` | `POST /eval/datasets/import` 추가, `PATCH /eval/items/{qa_id}`에서 근거 본문·문서ID 재계산, `GET /eval/datasets` 응답에 `import_enabled` |
| `app/evaluation/schemas.py` | `QaItemUpdateRequest`의 `gold_chunk_ids`·`gold_document_ids` 최대 50개 |
| `app/repositories/evaluation_repository.py` | `create_imported_dataset()` 추가(데이터셋+항목 한 트랜잭션), `update_qa_item()`에 `gold_chunk_texts` 지원 |
| `.env.example` | 설정값 주석 |
| `adrag_frontend/src/api/evalApi.js` | `importDataset(formData)` |
| `adrag_frontend/src/composables/useEvalDatasets.js` | 업로드 상태·파일 검증·업로드 실행, 원본 유형 태그 라벨, `isImported`/`importInfo` |
| `adrag_frontend/src/views/EvalDatasetView.vue` | [질의셋 업로드] 버튼, 업로드 모달, 등록 결과 요약 패널, 목록의 '질의셋' 배지, 스타일 |

### 건드리지 않은 것

- `app/evaluation/batch/gold_matcher.py` — 검증된 매칭 로직을 그대로 호출만 한다
- `app/evaluation/dataset/generator.py`, `prompts.py`, `single_source.py` — 기존 자동 생성 경로 불변
- **마이그레이션 없음** — 기존 테이블·컬럼으로 충분하다

## 4. 설정값 (기본값은 기존 동작을 바꾸지 않는다)

| 키 | 기본 | 뜻 |
|---|---|---|
| `EVAL_DATASET_IMPORT_ENABLED` | `true` | 끄면 API 404 + 화면 버튼 숨김 |
| `EVAL_IMPORT_MAX_ROWS` | 500 | 한 파일 최대 행 |
| `EVAL_IMPORT_QUERY_MAX_CHARS` | 2000 | 질의문 최대 길이 |
| `EVAL_IMPORT_UPLOAD_MAX_MB` | 10 | 업로드 크기 |
| `EVAL_IMPORT_MATCH_THRESHOLD` | 0.6 | 근거 내용이 있을 때 포함률 임계값 |
| `EVAL_IMPORT_MATCH_THRESHOLD_FALLBACK` | 0.35 | 정답 답변으로 대조할 때(화면에서 임계값을 올리면 이 값도 그 이하로 맞춘다) |
| `EVAL_IMPORT_SYNC_MAX_PAIRS` | 2,000,000 | 행 수 × 청크 수 한계. 넘으면 413 |

일괄 질의의 `eval_batch_gold_match_threshold`와 값이 비슷하지만 **별도 키**다(일괄 질의 동작을 바꾸지 않기 위해).

## 5. API

```
POST /eval/datasets/import        (multipart/form-data, 관리자)
  file / collection_id / name(선택) / match_threshold(선택)
→ 201 {dataset_id, name, total, matched, matched_weak, confirmed, unmatched,
        no_evidence, document_not_found, types:{원본 유형: 건수}, columns:{역할: 열이름},
        file:{filename, sha256}}
→ 400 {message, errors:[{row, column, reason}]}   # 한 건이라도 오류면 아무것도 만들지 않는다
→ 404 설정이 꺼져 있거나 대화 주제가 없음 / 413 파일 초과·대조량 초과
```

응답의 `file.sha256`이 보고서 3.2 ②의 "파일 해시값"이고, `total`이 "질의 건수"다. 두 값은 `tb_eval_datasets.gen_config_json.import`에도 남는다.

`PATCH /eval/items/{qa_id}`(기존)는 `gold_chunk_ids`를 바꿀 때 서버가 `chunks_by_ids`로 본문을 다시 읽어 `gold_chunk_texts`·`gold_document_ids`를 함께 갱신하고, 그 대화 주제에 없는 청크ID는 400으로 거절한다.

## 6. 데이터 매핑

| 질의셋 열 | 평가 데이터셋 |
|---|---|
| 질의ID | `source_meta_json.query_key` + `query_id`(결과 Excel의 질의ID로 그대로 쓰인다) |
| 질의문 / 정답 답변 | `question` / `gold_answer` |
| 근거 문서명 + 근거 시트명 (+ 근거 내용) | 자동 매칭 → `gold_chunk_ids`(포인트 ID) · `gold_document_ids` · `gold_chunk_texts` |
| 청크ID | 있으면 매칭 없이 확정 |
| 질의 유형 | `question_type`(4종) + `expected_behavior` + `tags`(`src:…`), 원문은 `source_meta_json.query_type` |
| 핵심 요소 / 기대 사진 | `source_meta_json`(판정·이미지 포함률 근거) |

유형 매핑: 작업 단계·공정 순서 → `procedural`/`src:work_step`, 검사 기준·수치 → `src:inspection_spec`, 품번·규격 → `src:part_spec`, 사진 포함 → `src:with_image`, 근거 없음 → `expected_behavior=not_enough_info`/`src:no_evidence`, 그 밖 → `src:unmapped`. 모두 정규화 후 부분 일치라 "작업단계/공정순서"처럼 표기가 달라도 걸린다.

매칭 상태: `confirmed`(청크ID 직접 지정) · `auto`(근거 내용으로 임계값 통과) · `auto_weak`(정답 답변으로 대조) · `unmatched`(후보만 보관) · `no_evidence`(매칭 안 함).
`unmatched`·`auto_weak`는 후보 5개(본문 300자)를 `source_meta_json.match.candidates`에 남겨, 검수 화면이 후보를 다시 계산하지 않아도 된다.

## 7. 완료 기준 충족 근거

`pytest tests/test_eval_dataset_import.py -q` → **20 passed** (2026-12-04, `rag_chatbot_test`)

| 설계 7장 검증 항목 | 테스트 |
|---|---|
| 열 별칭(한글·영문·공백), 파일명 기본 이름 | `test_import_reads_korean_and_english_column_aliases`, `test_import_uses_filename_when_name_is_blank` |
| 행 오류 시 아무것도 만들지 않음 | `test_import_rejects_row_errors_and_creates_nothing`(중복·빈 질의ID·빈 질의문 3건 모두 행 번호로 보고, 데이터셋 0건) |
| 머리글 없음 / 행 수 초과 / 없는 컬렉션 / 설정 꺼짐 | `test_import_rejects_file_without_required_headers`, `…_row_count_over_limit`, `…_unknown_collection`, `…_api_is_404_when_disabled` |
| 유형 매핑 5종 + 미지정 | `test_import_maps_korean_query_types_to_schema_values` |
| '근거 없음' → 거절 기대·근거 없음 | `test_import_no_evidence_type_expects_refusal_without_gold_chunks` |
| 근거 내용 → `auto` | `test_import_matches_evidence_text_and_keeps_point_id_as_gold` |
| 근거 내용 없음 → `auto_weak`(임계값 0.35) | `test_import_without_evidence_column_uses_answer_as_weak_match` |
| 문서명 못 찾음 → `unmatched` + 후보 보관 | `test_import_unmatched_keeps_candidates_for_review` |
| **ID 체계 고정** | `test_gold_chunk_ids_are_point_ids_not_tb_chunks_chunk_ids` — gold가 `tb_chunks.point_id` 집합에 들어가고 `tb_chunks.chunk_id`와는 교집합이 없음을 확인 |
| 임계값 폼 값 우선 | `test_import_threshold_form_value_overrides_setting`(1.0 → 미매칭, 0.2 → 매칭) |
| 청크ID 직접 지정 확정 / 컬렉션 밖 ID 거절 | `test_import_confirms_rows_with_explicit_chunk_ids`, `…_rejects_chunk_ids_outside_collection` |
| PATCH로 근거 교체 시 본문·문서ID 동시 갱신 | `test_patch_item_refreshes_gold_texts_and_document_ids`, `…_clearing_gold_chunks_empties_texts`, `…_rejects_chunk_id_outside_collection` |
| import → 검수 → finalize → 골드셋 스냅샷에 근거 | `test_imported_dataset_is_ready_for_review_and_finalize` |

프런트: `npm run build` 성공(182 모듈, 5.73s). 청크 크기 경고는 기존 경고다.

회귀: `test_eval_routes · test_eval_dataset · test_eval_repository · test_eval_merged_dataset · test_eval_batch_query · test_eval_law_testset · test_eval_excel_export · test_database_migrations` → **125 passed / 6 failed / 3 skipped**.
실패 6건은 **모두 이번 변경 전부터 있던 것**이다.

- `test_database_migrations` 3건 — `TABLE_COUNT = 32`, `HEAD = "0010_drawing_ingest_steps"`가 0011~0016 추가 후 갱신되지 않았다(현재 head는 `0016_error_log`). 이번에 마이그레이션을 추가하지 않았으므로 그대로 두었다.
- `test_eval_dataset::test_deictic_filter_and_prompt`, `test_eval_law_testset` 2건 — 기대하는 프롬프트 문구·생성 건수가 현재 `prompts.py`·`single_source.py`와 어긋난다. 두 테스트 파일은 `single_source`·`generator`만 import하고, 이번에 바꾼 파일(설정·스키마·라우터·저장소)은 쓰지 않는다. 해당 모듈은 이번에 수정하지 않았다(`git status`에서 변경 없음).

## 8. 마이그레이션·되돌리기

- **마이그레이션 없음.** 스키마 변경이 없으므로 DB 작업이 필요하지 않다.
- 기능만 끄기: `EVAL_DATASET_IMPORT_ENABLED=false` → API 404, 화면 버튼 숨김. 이미 올린 데이터셋은 기존 검수·확정 경로로 그대로 쓸 수 있다.
- 코드 되돌리기: 신규 3개 파일 삭제 + 수정 8개 파일의 `2026.12.04(sooyeon.choi)` 주석 블록 제거. 다른 기능과 공유하는 코드는 `update_qa_item`의 `gold_chunk_texts` 인자(선택 인자, 안 주면 기존과 동일)뿐이다.
- 업로드로 만든 데이터셋만 지우려면 `gen_config_json->>'source' = 'import'`로 고를 수 있다.

## 9. 남은 이슈

1. **실데이터 확인 미실시** — DS-01 100건을 dev의 `AIE_NEOCON C2`에 올려 자동 매칭률·미매칭 건수를 재야 한다. 이 수치가 2단계(검수 화면 근거 청크 편집) 범위를 정한다. 미매칭이 적으면 기존 `GET /eval/chunks/search`에 버튼만 붙이면 되고, 많으면 후보·검색·선택 UI를 제대로 만들어야 한다.
2. **업로드 모달의 파일 미리보기(설계 6장)는 넣지 않았다** — 브라우저에서 xlsx를 파싱하려면 라이브러리를 새로 넣어야 한다. 대신 업로드 결과에 **열 인식 결과 표**를 보여, 어느 열이 어떤 역할로 잡혔는지 확인할 수 있게 했다.
3. **응답 Pydantic 모델(설계 5.2 `DatasetImportSummary`)은 만들지 않았다** — 이 라우터의 다른 엔드포인트가 모두 dict를 그대로 반환해 형식을 맞췄다.
4. `chunks_by_ids`는 설계대로 `evaluation_repository`에 새로 만들지 않고 `EvalBatchRepository`의 같은 쿼리를 재사용했다(중복 SQL 방지).
5. 기존 실패 6건(7절) — 고칠지는 별도 판단이 필요하다. 마이그레이션 테스트 상수 갱신은 간단하지만 이번 범위 밖이다.
6. 자체검증 보고서 기록(3회 반복 측정·측정 기간·유형별 정답률)은 **이 기능으로 질의셋을 등록한 다음** 단계다. 이번 구현은 그 선행 작업이다.

## 10. 요구사항 정의서·기능 목록에 반영할 것

- F-6-05(평가 데이터셋 생성)에 **등록 방식 2종**을 명시: ① LLM 자동 생성 ② 질의셋 파일 업로드(사람이 만든 검증 질의셋)
- UI-16(평가 데이터셋 화면)에 [질의셋 업로드] 버튼·업로드 모달·등록 결과 요약 패널 추가
- API 목록에 `API-EVAL-IMPORT = POST /api/eval/datasets/import` 추가
- TST-02(검증 질의셋)에 질의셋 파일 열 규격 추가: 질의ID·질의문 필수, 정답 답변·질의 유형·근거 문서명·근거 시트명·근거 내용·청크ID·정답 판정 핵심 요소·기대 사진 선택
- 질의 유형 표기는 `question_type`(영문 4종)과 `tags`(`src:…`)로 나눠 저장한다는 점을 테이블 정의서 비고에 반영
