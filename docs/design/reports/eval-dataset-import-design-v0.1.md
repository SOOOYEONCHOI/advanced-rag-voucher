# 질의셋 업로드 → 평가 데이터셋 생성 설계 v0.1

작성 2026-12-04 · sooyeon.choi · 상태: 설계(구현 전, 승인 필요)
관련 ID: TST-02(검증 질의셋), TST-01(평가 도구), F-6-05 · F-7-01 · F-6-06, R8-7, UI-16(평가 데이터셋 화면), API-EVAL-*
근거: 자체검증 결과보고서 3.2 ②(질의셋을 평가 도구에 등록), 현재 코드(`app/routes/evaluation.py`, `app/evaluation/dataset/`, `app/evaluation/batch/gold_matcher.py`)

---

## 1. 무엇을 만드는가

지금 평가 데이터셋(`tb_eval_datasets` → `tb_eval_qa_items` → `tb_eval_goldsets`)을 만드는 길은 **LLM 자동 생성 하나뿐**이다. 사람이 만든 질의셋(DS-01 같은 엑셀)을 넣을 길이 없다.

이 설계는 **질의셋 파일을 올리면 평가 실행에 필요한 요소를 채워 평가 데이터셋으로 만드는 등록 경로**를 추가한다. 핵심은 엑셀에 있는 "근거 문서명·근거 시트명" 같은 **사람의 표기**를 평가 실행이 쓰는 **근거 청크 ID**로 바꿔 주는 것이다.

범위에 넣는 것
- 질의셋 파일(xlsx·csv) 업로드 → 파싱·검증 → 데이터셋·QA 항목 생성
- 근거 청크 **자동 매칭**(기존 `gold_matcher` 재사용) + 후보 보관
- 검수 화면에서 **근거 청크 확인·교체**(미매칭 건 확정)
- 확정(`finalize`) → 골드셋 → 기존 평가 실행에 그대로 연결

범위에 넣지 않는 것
- 질의별 사람 판정(정답/부분정답/오답) 기록 — 별도 요구사항
- 자체검증 결과 기록 — 별도 요구사항
- 기존 LLM 자동 생성 경로 변경 — **건드리지 않는다**

---

## 2. 현재 흐름과 끼워 넣을 지점

```
[지금]  자동 생성 모달 → POST /eval/datasets → generator(LLM, 백그라운드)
                                                  ↓ status: generating → review
        QA 검토 화면(승인·수정·반려) → POST /datasets/{id}/finalize → 골드셋 → POST /eval/runs

[추가]  질의셋 업로드 모달 → POST /eval/datasets/import (파싱·매칭, 동기)
                                                  ↓ status: review (바로)
        QA 검토 화면(+ 근거 청크 확인·교체) → finalize → 골드셋 → 평가 실행  ← 이후 동일
```

검수·확정·실행은 **기존 화면과 API를 그대로 쓴다.** 새로 만드는 것은 등록 경로 1개와 근거 청크 편집 1개뿐이다.

---

## 3. 입력 파일 규격

DS-01·DS-02(각 100행 × 8열)를 기준으로 하되, 열 이름은 별칭으로 흡수한다(기존 `batch/file_reader.py`와 같은 방식: 공백·대소문자 무시).

| 역할 | 필수 | 열 이름 별칭 | 쓰임 |
|---|---|---|---|
| 질의ID | ✅ | 질의ID, 질의번호, query_id, id, qid | 질의 식별(중복 금지), `source_meta_json.query_key` |
| 질의문 | ✅ | 질의문, 질의, 질문, query, question | `question` |
| 정답 답변 | | 정답답변, 정답, gold_answer, answer | `gold_answer` |
| 질의 유형 | | 질의유형, 유형, query_type | 유형 매핑 + 태그 |
| 근거 문서명 | | 근거문서명, 근거문서, source_doc | 매칭 1단계(문서 찾기) |
| 근거 시트명·위치 | | 근거시트명, 근거위치, 근거시트, source_loc | 매칭 2단계(범위 좁히기) |
| 근거 내용 | | 근거내용, 근거원문, evidence_text | 매칭 3단계(본문 대조). **없으면 4.2의 대체 입력** |
| 청크ID | | 청크ID, chunk_id, chunk_ids | 있으면 매칭 없이 **확정**(0012와 동일 규칙) |
| 정답 판정 핵심 요소 | | 정답판정핵심요소, 핵심요소, key_points | `source_meta_json`(판정 보조) + 매칭 대체 입력 |
| 기대 사진 | | 기대사진, 기대이미지, expected_image | `source_meta_json`(이미지 포함률 산출 근거) |

검증(한 건이라도 어긋나면 **아무것도 만들지 않고** 400 + 행별 오류 반환 — 0012와 같은 원칙)
- 행 수 1 ~ `EVAL_IMPORT_MAX_ROWS`(기본 500)
- 질의ID 중복·빈 값 금지, 질의문 빈 값 금지, 질의문 길이 ≤ `EVAL_IMPORT_QUERY_MAX_CHARS`(기본 2000)
- 청크ID를 준 경우 그 컬렉션에 실제로 있는지 확인(`existing_chunk_ids` 재사용)

---

## 4. 데이터 매핑 — 이 설계의 핵심

### 4.1 엑셀 → `tb_eval_qa_items`

| QA 항목 필드 | 채우는 값 |
|---|---|
| `question` | 질의문 |
| `gold_answer` | 정답 답변(없으면 빈 문자열) |
| `gold_chunk_ids` | **자동 매칭 결과(= Qdrant 포인트 ID 문자열)**. 4.2 참조 |
| `gold_document_ids` | 매칭된 청크의 `document_id` 집합 |
| `gold_chunk_texts` | 매칭된 청크의 본문(검수 화면 '근거 원문' 표시용) |
| `question_type` | 유형 매핑(4.3) — CHECK 안의 4종으로 접는다 |
| `expected_behavior` | 기본 `answer`. 유형이 '근거 없음'이면 **`not_enough_info`** |
| `tags` | 원본 유형 태그(`src:작업 단계·공정 순서` 형태) — 유형별 지표 집계용 세그먼트 |
| `self_valid_rank` | (선택) 질의문으로 사전 검색했을 때 근거 청크의 순위. 검수 화면의 '검색 확인 필요' 칩을 그대로 쓸 수 있다 |
| `source_meta_json` | `query_key`, 원본 `query_type`, `source_doc`, `source_loc`, `key_points`, `expected_image`, `match`(상태·점수·후보), `imported_from`(파일명·sha256·행 번호) |
| `review_status` | `pending`(검수 대기) |

`source_meta_json`에 **후보까지 저장**하므로 검수 화면이 후보를 다시 계산하지 않는다(별도 API 불필요).

### 4.2 근거 청크 매칭 (기존 로직 재사용)

`app/evaluation/batch/gold_matcher.py`를 **수정하지 않고** 그대로 호출한다. 입력 3개를 만들어 주면 된다.

```
documents = EvalBatchRepository().collection_documents(qdrant_name)   # 컬렉션의 활성 문서
chunks    = EvalBatchRepository().active_chunks(documents)            # point_id::text AS chunk_id
matched   = gold_matcher.match_all(evidences, documents, chunks, threshold)
```

- 1단계 `find_documents`: 근거 문서명 → 문서(정확/부분/못 찾음)
- 2단계 `_narrow_by_location`: 근거 시트명으로 좁히고, 위치에 Step 번호가 있으면 `step_no`로 더 좁힌다
- 3단계 `containment`: 근거 내용이 청크 본문에 얼마나 들어 있는지(0~1), 임계값 이상이면 `auto`, 아니면 `unmatched`(후보만 제시)

**근거 내용 열이 없을 때(DS-01이 이 경우)**: `정답 답변` + `정답 판정 핵심 요소`를 이어 붙여 대조 입력으로 쓴다. 정답 답변은 근거를 요약·재구성한 문장이라 `containment`가 낮게 나올 수 있으므로, 이 경우에만 **임계값을 낮춘 별도 설정값**(`EVAL_IMPORT_MATCH_THRESHOLD_FALLBACK`, 기본 0.35)을 쓰고 상태를 `auto_weak`로 표시해 검수에서 반드시 확인하게 한다.

현실성 확인(dev 기준): DS-01의 근거 문서 `NEOCON C2 제조 관리 문서 대장.xlsx`는 **17시트·253청크**다. 시트명으로 좁히면 후보가 6~49개로 줄고, SOP 시트(FAN Module 조립 14청크 등)는 `step_no`까지 있어 더 좁혀진다. 즉 자동 매칭이 성립할 수 있는 규모다.

**ID 체계 주의(이미 한 번 사고가 난 지점)**: 평가 실행의 검색 결과 `chunk_id`는 **Qdrant 포인트 ID**(`chunk_store_adapter`의 `payload.setdefault("chunk_id", str(point.id))`)다. `tb_chunks.chunk_id`(`{document_id}:{version}:{source_key}#{part_no}`)를 넣으면 Recall이 항상 0이 된다. `active_chunks()`가 `point_id::text`를 돌려주므로 그대로 쓰면 맞는다. 테스트로 고정한다.

**검색 결과를 정답 근거로 자동 확정하지 않는다.** `GET /eval/chunks/search`(RRF)로 찾은 상위 청크를 gold로 자동 채우면, 그 검색 엔진으로 측정하는 Recall@K가 자기충족적으로 부풀려진다. RRF 후보는 **검수 화면에서 사람이 고르는 보조 수단으로만** 쓴다.

**'근거 없음' 유형**은 매칭을 건너뛰고 `gold_chunk_ids = []`, `expected_behavior = not_enough_info`로 둔다(보고서 기준: 근거 없는 질의에 "찾지 못했다"고 답하면 정답).

### 4.3 질의 유형 매핑

`tb_eval_qa_items.question_type`은 CHECK로 `factual/procedural/comparative/multihop/law/general`만 받는다(0013). 보고서의 한국어 5종은 들어가지 않는다.

| 원본 유형(DS-01) | `question_type` | `expected_behavior` | `tags` |
|---|---|---|---|
| 작업 단계·공정 순서 | `procedural` | answer | `src:work_step` |
| 검사 기준·수치 | `factual` | answer | `src:inspection_spec` |
| 품번·규격 | `factual` | answer | `src:part_spec` |
| 사진 포함 | `factual` | answer | `src:with_image` |
| 근거 없음(문서 범위 밖) | `factual` | **`not_enough_info`** | `src:no_evidence` |
| (그 밖·빈 값) | `factual` | answer | `src:unmapped` |

원본 유형 문자열은 `source_meta_json.query_type`에 **그대로** 보존한다. 유형별 정답률 집계는 `tags` 세그먼트로 낸다(`tb_eval_run_metrics.segment`가 이미 `tag:…`를 지원).

> 결정 필요(Q-1): CHECK에 한국어 유형 5종을 추가할지(마이그레이션 1건), 위 매핑+태그로 갈지. **매핑 권장** — 스키마를 건드리지 않고, 기존 검수 화면의 유형 필터도 그대로 쓸 수 있다.

### 4.5 자동 채움 — 질의문만 있는 질의셋 (2026-12-04 추가, B안)

사람이 근거를 적지 않고 **질의문만** 넣은 파일도 테스트셋이 되게 한다. 업로드 모달의 체크박스
[근거·정답을 자동으로 채우기]로 켠다(`auto_fill=true`). 끄면 4.2의 근거 표기 매칭 그대로다.

| 행의 상태 | 하는 일 | `match.status` |
|---|---|---|
| 질의 유형이 `근거 없음(문서 범위 밖)` | **검색하지 않는다.** 정답 답변이 비면 기본 문구를 넣는다 | `no_evidence` |
| 청크ID를 직접 적었다 | 그 청크를 근거로 확정(검색으로 덮지 않는다) | `confirmed` |
| 그 밖 | 질의문으로 운영과 같은 하이브리드 검색(`EvalRetriever.search_rrf`) → 상위 `gold_count`건(기본 1)을 근거로 | `auto_search` |
| 검색 결과 없음 | 근거 없이 넣는다(검수에서 사람이 고른다) | `unmatched` |

정답 답변은 파일에 있으면 그 값을 쓰고(`answer_source=file`), 비어 있으면 그 근거만으로 LLM에게
초안을 받는다(`answer_source=llm`, 실패 시 `none` — 빈 값으로 두고 검수에서 채운다).
프롬프트는 `prompts.build_gold_answer_prompt`(질문 + 근거 → 답변). 기존 생성 프롬프트는
"본문 → 질문+답변"이라 질문이 주어진 경우에 쓸 수 없어 따로 뒀다.

**검색 품질 지표와의 관계** — 근거를 검색으로 정했으므로 그 자체가 검색 품질의 증거가 될 수 없다.
그래서 `self_valid_rank`는 채우지 않고(검색 순위 배지 대신 "검색으로 채운 근거" 배지를 띄운다),
검색 순위·점수는 `source_meta_json.match.hits`에만 남긴다. Recall@K·NDCG@K를 보고서에 쓰려면
검수에서 근거를 사람이 확인·수정해야 한다. 등록 결과 패널에도 같은 경고를 띄운다.

**처리 방식** — 검색 + LLM이 건당 몇 초라 백그라운드다. 데이터셋을 `status='generating'`으로 먼저
만들고(`progress_total`=행 수) 설정값(`eval_import_auto_fill_concurrency`)만큼 동시에 돌리며
행 순서대로 적재한다. 끝나면 요약을 `gen_config.import.summary`에 넣고 `review`로 바꾼다.
화면은 기존 생성 진행률 폴링을 그대로 쓴다. 한 행이 실패해도 그 행만 `unmatched`로 넣고 계속한다.

모든 항목은 `review_status='pending'`으로 들어간다. **검수를 건너뛸 수 없다.**

> 2026-12-04 보완(D-27) — 검색 호출은 한 번에 하나씩 한다(Qdrant BM25 sparse 인코딩이 동시 호출에
> 안전하지 않다). `gold_count` 기본값은 **1**이다. 3건을 넣으면 보통 2건이 진짜 근거가 아니어서
> Recall@k·NDCG·인용 완전성이 구조적으로 깎인다(dev run 2에서 확인, 보고서 `eval-dataset-import-2.md` 8절).

---

## 5. 백엔드 변경

### 5.1 새 API 2개

**① 질의셋 업로드로 데이터셋 만들기**
```
POST /eval/datasets/import        (multipart/form-data, 관리자)
  file             : .xlsx | .csv
  collection_id    : int
  name             : str  (기본값 = 파일명)
  match_threshold  : float (선택, 기본 설정값)
→ 201 {
    dataset_id, name, total,
    matched, matched_weak, unmatched, no_evidence, document_not_found,
    types: {"작업 단계·공정 순서": 25, ...},
    file: {"filename": "...", "sha256": "..."}
  }
→ 400 {message, errors:[{row, column, reason}]}   # 한 건이라도 오류면 아무것도 만들지 않음
```
처리 순서: 파일 읽기 → 행 검증 → 컬렉션·문서·청크 로드 → `match_all` → `create_dataset`(`gen_config_json`에 `source: "import"`, 파일명·sha256·요약·임계값 저장) → `insert_qa_item` × N → `update_dataset_status(dataset_id, "review")` → 요약 응답.

**동기 처리**로 한다. DS-01 규모(100행 × 253청크)는 문자열 대조뿐이라 1초 안에 끝난다. 단 `행 수 × 청크 수`가 `EVAL_IMPORT_SYNC_MAX_PAIRS`(기본 200만)를 넘으면 413으로 거절하고, 그때는 자동 생성과 같은 백그라운드 방식(status `generating` + 진행률)으로 확장한다(2단계).

**② 근거 청크 확정 — 기존 PATCH 확장**
```
PATCH /eval/items/{qa_id}          # 이미 gold_chunk_ids·gold_document_ids를 받는다
```
지금은 `gold_chunk_ids`를 바꿔도 **`gold_chunk_texts`가 갱신되지 않아** 검수 화면의 '근거 원문'이 옛 값으로 남는다. 서버에서 `chunks_by_ids`로 본문을 다시 읽어 `gold_chunk_texts`·`gold_document_ids`를 함께 갱신한다. 새 엔드포인트를 만들지 않는다.

### 5.2 변경·신규 파일

| 파일 | 구분 | 내용 | 규모 |
|---|---|---|---|
| `app/evaluation/dataset/queryset_reader.py` | 신규 | 질의셋 파일 읽기·검증(열 별칭 10종, 행 오류 수집). `batch/file_reader.py`의 `read_table`·`_norm_header` 재사용 | ~150줄 |
| `app/evaluation/dataset/importer.py` | 신규 | 매칭 입력 만들기 → `gold_matcher.match_all` 호출 → 유형 매핑 → QA 항목 적재 → 요약 계산 | ~220줄 |
| `app/routes/evaluation.py` | 수정 | `POST /eval/datasets/import` 추가, `PATCH /eval/items/{qa_id}`에서 gold 본문 갱신 | +90줄 |
| `app/evaluation/schemas.py` | 수정 | `DatasetImportSummary` 등 응답 모델, `QaItemUpdateRequest`에 `gold_chunk_ids` 유효성(최대 개수) | +40줄 |
| `app/repositories/evaluation_repository.py` | 수정 | `update_qa_item`에 `gold_chunk_texts` 지원, `chunks_by_ids`(배치 리포지터리와 같은 쿼리) 추가 | +45줄 |
| `app/core/config.py` | 수정 | 설정값 5개(5.3) | +12줄 |
| `app/evaluation/batch/gold_matcher.py` | **수정 없음** | 그대로 호출(절대 규칙 5의 취지와 같게, 검증된 로직은 건드리지 않는다) | — |
| `app/evaluation/dataset/generator.py` | **수정 없음** | 기존 자동 생성 경로 불변 | — |
| 마이그레이션 | **없음** | 기존 테이블·컬럼으로 충분(Q-1을 매핑안으로 가면) | — |

### 5.3 설정값 (기본값은 기존 동작을 바꾸지 않음)

| 키 | 기본 | 뜻 |
|---|---|---|
| `EVAL_DATASET_IMPORT_ENABLED` | `true` | 기능 켜고 끄기(끄면 API 404, 버튼 숨김) |
| `EVAL_IMPORT_MAX_ROWS` | 500 | 한 파일 최대 행 |
| `EVAL_IMPORT_QUERY_MAX_CHARS` | 2000 | 질의문 최대 길이 |
| `EVAL_IMPORT_MATCH_THRESHOLD` | 0.6 | 근거 내용이 있을 때 `containment` 임계값 |
| `EVAL_IMPORT_MATCH_THRESHOLD_FALLBACK` | 0.35 | 근거 내용 없이 정답 답변으로 대조할 때 |

`eval_batch_gold_match_threshold`(0.6)와 같은 값이지만, 일괄 질의 쪽 동작을 바꾸지 않기 위해 **별도 키**로 둔다.

---

## 6. 프런트 변경

| 파일 | 내용 | 규모 |
|---|---|---|
| `src/api/evalApi.js` | `importDataset(formData)` 추가(multipart), `updateQaItem`은 그대로 사용 | +12줄 |
| `src/composables/useEvalDatasets.js` | 업로드 상태(`importing`, `importSummary`), 파일 검증(확장자·크기), 업로드 후 데이터셋 선택·목록 갱신, 근거 청크 편집 상태(후보·검색 결과·선택) | +180줄 |
| `src/views/EvalDatasetView.vue` | ① 목록 카드 헤더에 **[질의셋 업로드]** 버튼 ② 업로드 모달 ③ 업로드 결과 요약 패널 ④ QA 수정 모달에 **근거 청크 섹션** ⑤ 상태 칩에 '근거 확인 필요' | +260줄 |
| `src/styles/evalAdmin.css` | 요약 패널·근거 청크 선택 UI | +60줄 |

### 화면 흐름

```
[데이터셋 목록] ─ [자동 생성] [질의셋 업로드]
                                   │
                    ┌──────────────▼──────────────┐
                    │ 질의셋 업로드 모달            │
                    │  · 파일 선택(.xlsx/.csv)     │
                    │  · 대상 컬렉션(필수)          │
                    │  · 데이터셋 이름(기본=파일명)  │
                    │  · 미리보기 10행 + 열 인식 결과│
                    │  · [올리기]                  │
                    └──────────────┬──────────────┘
                                   ▼
                    총 100건 · 자동 매칭 83 · 확인 필요 7 · 근거 없음 10
                    (오류가 있으면 행 번호·열·사유 목록, 아무것도 만들지 않음)
                                   ▼
          [QA 검토] 상태 칩: 검수 대기 / 근거 확인 필요 / 승인 / 반려
                 항목 펼침 → 근거 원문, 매칭 상태·점수
                 [수정] → 근거 청크 섹션
                        · 선택된 청크(문서·시트·Step·본문 앞 200자, [빼기])
                        · 자동 매칭 후보(점수순, [넣기])
                        · 청크 검색(기존 /eval/chunks/search) → [넣기]
                 저장 → review_status='edited', 본문·문서ID 함께 갱신
                                   ▼
                    [골드셋 확정] → 기존 평가 실행 화면
```

업로드는 동기이므로 **폴링이 없다**(자동 생성의 `isGenerating` 폴링 경로는 그대로 둔다).

---

## 7. 검증 계획

신규 `adrag_backend/tests/test_eval_dataset_import.py`
1. 열 별칭 인식(한글·영문·공백 섞임), 질의ID 중복·빈 질의문·행 수 초과 → 400이고 **데이터셋이 만들어지지 않음**
2. 유형 매핑 5종 + 미지정 → `question_type`·`expected_behavior`·`tags` 확인
3. '근거 없음' → `gold_chunk_ids` 빈 배열, `expected_behavior = not_enough_info`
4. 근거 내용이 있을 때 자동 매칭 `auto`, 없을 때 `auto_weak`, 문서명을 못 찾으면 `unmatched` + 후보 보관
5. **`gold_chunk_ids`가 `tb_chunks.point_id` 문자열과 같음**(ID 체계 고정)
6. 청크ID 직접 지정 → 매칭 없이 확정, 컬렉션에 없는 ID → 400
7. `PATCH /eval/items/{qa_id}`로 `gold_chunk_ids` 변경 → `gold_chunk_texts`·`gold_document_ids` 동시 갱신
8. import → finalize → 골드셋 `items_snapshot_json`에 근거 청크가 실려 평가 실행이 생성됨(실행 자체는 모킹)

회귀 확인: 기존 `tests/test_eval_*`(자동 생성·합본·실행), `tests/test_database_migrations.py` 영향 없음(마이그레이션 없음).

실데이터 확인(dev): DS-01 100건을 `AIE_NEOCON C2`에 올려 자동 매칭률·미매칭 건수를 기록하고, 미매칭 건은 검수 화면에서 확정되는지 확인한다.

---

## 8. 단계 분할

| 단계 | 내용 | 비고 |
|---|---|---|
| 1단계 | 파일 읽기·검증 + 자동 매칭 + 데이터셋·QA 적재 + 업로드 모달·요약 패널 | 이 설계의 본체 |
| 2단계 | 검수 화면 근거 청크 편집(후보·검색·선택) + `gold_chunk_texts` 갱신 | 미매칭 건 확정 경로 |
| 3단계(선택) | `self_valid_rank` 기록(사전 검색 순위), 대용량 파일 백그라운드 처리, 질의셋 재업로드(버전 갱신) | 필요해지면 |

---

## 9. 결정 사항 (2026-12-04 확정)

| | 결정 | 근거 |
|---|---|---|
| **Q-1. 질의 유형** | **4.3 매핑 + 태그** (CHECK 그대로) | 마이그레이션 0건. 유형별 정답률은 `tb_eval_run_metrics.segment`의 `tag:…`로 그대로 집계된다. CHECK에 한국어를 넣으면 유형으로 분기하는 곳(자동 생성, 프런트 라벨, 지표 세그먼트)을 모두 손봐야 한다 |
| **Q-2. 근거 내용 열** | **선택 열**(있으면 우선, 없으면 정답 답변+핵심 요소로 대조) | 지금 질의셋 엑셀을 고치지 않아도 시작할 수 있다. 근거 시트명으로 후보가 6~49개로 줄고 SOP 시트는 `step_no`까지 있어 대체 입력으로도 매칭이 성립한다. 뒤에 '근거 내용' 열을 채우면 같은 코드가 더 정확해진다 |
| **Q-3. 미매칭 확정** | **검수 화면만** (엑셀 업·다운로드 없음) | 100건 규모에서는 엑셀 왕복이 과하다. 0012의 `gold-review.xlsx`는 질의 수천 건을 전제한 방식이다 |
| **Q-4. 재업로드** | **새 데이터셋** | `tb_eval_item_results`가 `UNIQUE(run_id, qa_id)`라, 데이터셋을 갱신하면 이미 끝난 회차의 결과가 바뀐 질의를 가리킨다. 보고서가 "DS-01 v1.0"을 명시하므로 데이터셋은 불변이어야 하고, 버전은 `finalize` → `tb_eval_goldsets`가 담당한다 |
| **Q-5. 컬렉션** | **1개 제한** | `tb_eval_datasets.collection_id`가 단일 FK이고, DS-01의 근거는 문서 1개(`NEOCON C2 제조 관리 문서 대장.xlsx`)다 |
| **Q-6. 기대 사진** | **1차 제외**(`source_meta_json`에 보관만) | 보고서가 이미지 포함률 83.3%를 "참고(측정·판정 대상 아님)"로 명시한다. 자동 산출은 답변 이미지 식별자 ↔ 기대 사진 매칭이 필요해 별도 설계 |

구현 상태: **1단계 완료**(2026-12-04, `docs/design/reports/eval-dataset-import-1.md`). 2단계(검수 화면 근거 청크 편집)는 1단계 실데이터 자동 매칭률을 보고 범위를 정한다.
