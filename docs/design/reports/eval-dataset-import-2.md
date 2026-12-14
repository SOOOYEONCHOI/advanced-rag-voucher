# 질의셋 업로드 2단계 — 자동 채움(질의문만 넣기) 구현 보고

작성 2026-12-04 · sooyeon.choi
관련 ID: TST-02(검증 질의셋), F-6-05, R8-7, UI-16(평가 데이터셋), API-EVAL-DATASET-IMPORT
설계: `eval-dataset-import-design-v0.1.md` 4.5 · 1단계 보고: `eval-dataset-import-1.md`

---

## 1. 무엇을 만들었나

1단계는 사람이 파일에 적은 **근거 표기(문서명·시트명·내용)** 를 근거 청크 ID로 바꿨다.
이번에는 그 반대 방향 — **질의문만 적은 파일**을 올려도 테스트셋이 되게 했다(사용자 선택 B안).

업로드 모달의 체크박스 **[근거·정답을 자동으로 채우기]** 를 켜면

1. 질의문으로 운영과 같은 하이브리드 검색(`EvalRetriever.search_rrf`, 기본 상위 10건)을 돌려
   **상위 1건**을 근거 청크로 넣고(2026-12-04 수정, 아래 8절 — 3건이던 기본값을 내렸다),
2. 정답 답변 칸이 빈 질의는 그 근거만으로 LLM에게 정답 초안을 받는다.

체크를 풀면 1단계 방식(근거 표기 매칭) 그대로다. 기존 [테스트셋 생성](LLM 자동 생성) 경로는 건드리지 않았다.

### 검색으로 찾은 근거를 어떻게 다루는가

근거를 검색으로 정했으므로 그 근거로 Recall@K를 재면 **검색이 스스로를 채점**하는 셈이 된다. 그래서

- `self_valid_rank`를 채우지 않고, 검수 목록에 **"검색으로 채운 근거"** 배지를 띄운다
  (기존 "검색 확인 필요" 배지는 그 뜻이 아니므로 분리했다),
- 검색 순위·점수·후보 5건은 `source_meta_json.match.hits`에만 남겨 검수 참고용으로 쓰고,
- 등록 결과 패널에 "근거와 정답을 검색·LLM이 추정했다. 그대로 쓰면 검색 품질을 유리하게 평가할 수 있다"는
  경고를 띄운다,
- 모든 항목은 `review_status='pending'`으로 들어간다. **검수를 건너뛰고 골드셋을 확정할 수는 없다.**

### 행별 처리

| 행 | 검색 | 정답 답변 | `match.status` |
|---|---|---|---|
| 질의 유형 `근거 없음(문서 범위 밖)` | 하지 않음 | 파일 값, 없으면 기본 문구 | `no_evidence` |
| 청크ID를 직접 적음 | 하지 않음(검색으로 덮지 않음) | 파일 값, 없으면 LLM 초안 | `confirmed` |
| 그 밖 | 상위 `GOLD_COUNT`건(기본 1)을 근거로 | 파일 값, 없으면 LLM 초안 | `auto_search` |
| 검색 결과 없음 | — | 그대로 | `unmatched` |
| 그 행에서 오류(검색 실패 등) | — | 파일 값 | `unmatched` + `match.error` |

---

## 2. 변경 파일

### 신규
| 파일 | 내용 |
|---|---|
| `adrag_backend/app/evaluation/dataset/auto_fill.py` | 자동 채움 본체(검색 → 근거 → LLM 정답 → 적재), 요약, 빈 데이터셋 생성 |
| `adrag_backend/tests/test_eval_dataset_auto_fill.py` | 17건(검색기·LLM은 가짜 객체 주입 — Qdrant·vLLM 없이 검증) |

### 수정
| 파일 | 내용 |
|---|---|
| `app/core/config.py` | 설정값 5개 추가(3절) |
| `app/evaluation/dataset/prompts.py` | `GOLD_ANSWER_SYSTEM_PROMPT`, `build_gold_answer_prompt`(질문 + 근거 → 답변) 추가. 기존 프롬프트는 그대로 |
| `app/routes/evaluation.py` | `POST /eval/datasets/import`에 `auto_fill` 폼 값 + 백그라운드 분기, `GET /eval/datasets`에 `import_auto_fill_enabled` |
| `app/repositories/evaluation_repository.py` | `create_imported_dataset(status=, progress_total=)`, `update_dataset_import_summary()` 추가 |
| `adrag_frontend/src/composables/useEvalDatasets.js` | 체크박스 상태, `auto_fill` 전송, `generating` 응답 처리, 폴링 종료 시 요약 패널 표시 |
| `adrag_frontend/src/views/EvalDatasetView.vue` | 체크박스·안내 문구, 자동 채움용 요약 칸·경고, "검색으로 채운 근거" 배지, CSS |
| `adrag_backend/scripts/make_queryset_template.py` | 양식 '작성 안내'에 자동 채움 절 추가 |
| `docs/design/templates/질의셋_업로드_양식_v1.xlsx` | 위 스크립트로 다시 생성 |
| `.env.example` | 설정값 주석 |
| `tests/test_eval_dataset_import.py` | 설정 stub에 새 키 5개(1단계 테스트 내용은 그대로) |

### 건드리지 않은 것
- `app/evaluation/dataset/generator.py`(LLM 자동 생성), `single_source.py`, `batch/gold_matcher.py`
- 검수·승인·골드셋 확정·평가 실행 경로, `excel_ingest`, docling-parser
- 마이그레이션 **0건**(기존 테이블·컬럼만 쓴다)

---

## 3. 설정값 (기본값은 기존 동작을 바꾸지 않는다)

| 키 | 기본값 | 뜻 |
|---|---|---|
| `EVAL_IMPORT_AUTO_FILL_ENABLED` | `true` | 끄면 체크박스를 숨기고 `auto_fill=true` 요청은 400 |
| `EVAL_IMPORT_AUTO_FILL_TOP_K` | `10` | 질의문으로 검색할 상위 건수 |
| `EVAL_IMPORT_AUTO_FILL_GOLD_COUNT` | `1` | 그중 근거로 넣을 상위 건수(2026-12-04 3→1, 8절) |
| `EVAL_IMPORT_AUTO_FILL_ANSWER` | `true` | 끄면 근거만 채우고 정답 답변은 비워 둔다 |
| `EVAL_IMPORT_AUTO_FILL_CONCURRENCY` | `4` | 동시에 처리할 행 수(검색·LLM 부하) |

---

## 4. API

`POST /eval/datasets/import` (multipart) — `auto_fill=true` 하나만 늘었다.

```
file, collection_id, name?, match_threshold?, auto_fill?
```

- `auto_fill` 없음/false → 1단계와 같다(동기 처리, 201 + 등록 요약, 상태 `review`)
- `auto_fill=true` → 파일 검증까지만 동기로 하고 백그라운드로 넘긴다

```json
{"dataset_id": 12, "name": "DS-01", "status": "generating", "auto_fill": true,
 "total": 100, "columns": {...}, "file": {"filename": "...", "sha256": "..."}}
```

행 오류가 하나라도 있으면 **백그라운드를 시작하지 않고** 400 + 행별 오류를 돌려준다(1단계와 동일).
진행 중에는 `tb_eval_datasets.progress_done/total`이 올라가고, 끝나면 상태가 `review`,
요약은 `gen_config.import.summary`에 들어간다. 화면은 기존 생성 진행률 폴링을 그대로 쓴다.

`GET /eval/datasets` 응답에 `import_auto_fill_enabled`가 추가됐다(체크박스 표시 여부).

---

## 5. 완료 기준 충족 근거

`pytest tests/test_eval_dataset_auto_fill.py` → **17 passed** (22초, 테스트 DB `rag_chatbot_test`)

| 확인한 것 | 테스트 |
|---|---|
| 검색 상위 결과가 근거로 들어가고 LLM 정답이 채워진다 | `test_search_fills_gold_chunks_and_llm_answer` |
| **`gold_chunk_ids`가 Qdrant 포인트 ID**다(`tb_chunks.chunk_id`가 아니다 — 넣으면 Recall 0) | `test_gold_chunk_ids_are_point_ids_not_tb_chunks_chunk_ids` |
| 파일에 정답이 있으면 LLM을 부르지 않는다 | `test_file_answer_is_kept_and_llm_not_called` |
| 정답 생성을 끄면 근거만 채운다 | `test_answer_generation_can_be_disabled` |
| LLM 실패·응답 파싱 실패 시 정답을 비워 두고 계속한다 | `test_llm_failure_leaves_answer_empty`, `test_unparsable_llm_response_leaves_answer_empty` |
| `근거 없음` 유형은 검색·LLM을 부르지 않고 `not_enough_info`로 들어간다 | `test_no_evidence_type_skips_search` |
| 청크ID를 직접 적은 행은 검색 없이 확정된다 | `test_direct_chunk_ids_are_confirmed_without_search` |
| 검색 결과가 없으면 `unmatched`, 본문이 빈 포인트는 근거로 넣지 않는다 | `test_no_search_hits_becomes_unmatched`, `test_blank_text_hits_are_ignored` |
| 한 행이 실패해도 나머지가 적재된다(사유는 `match.error`) | `test_one_failed_row_does_not_stop_the_rest` |
| 진행률 0/N → N/N, 상태 `generating` → `review`, 요약·파일 행 순서 유지 | `test_dataset_becomes_review_with_progress_and_summary` |
| 전체 실패 시 상태 `failed` + 사유 | `test_failure_marks_dataset_failed` |
| 라우터가 백그라운드로 넘기고 `status=generating`을 준다(항목은 아직 없다) | `test_route_hands_auto_fill_to_background` |
| 행 오류면 백그라운드를 시작하지 않는다 | `test_route_rejects_row_errors_before_starting` |
| 설정을 끄면 400이고, 기존 방식은 그대로 된다 | `test_route_refuses_when_auto_fill_disabled` |
| 화면이 체크박스를 띄울 설정값을 받는다 | `test_datasets_endpoint_reports_auto_fill_flag` |
| 검수는 건너뛸 수 없다(모두 `pending`) | `test_search_fills_gold_chunks_and_llm_answer`의 `review_status` 단정 |

회귀
- `tests/test_eval_dataset_import.py` **20 passed**(1단계 기능 그대로)
- 평가 관련 9개 파일 묶음 **135 passed / 3 skipped / 3 failed** — 실패 3건은
  `test_eval_dataset.py::test_deictic_filter_and_prompt`, `test_eval_law_testset.py` 2건으로
  **이번 변경 전부터 있던 프롬프트 문구·생성 건수 기대값 불일치**다(이 테스트가 기대하는
  "모든 항목에 빠짐없이" 같은 문구가 현재 `prompts.py`의 `_COMMON_RULES`에 없다. 이번에 추가한
  함수는 새 함수뿐이고 기존 문구는 바꾸지 않았다).
- 전체 묶음 실행은 수집 단계에서 깨진다(`'SimpleNamespace' object has no attribute
  'sheet_preview_max_concurrency'`). 다른 테스트가 `app.core.config`를 stub으로 바꿔 끼워
  `app/routes/ingest.py`의 모듈 수준 설정 읽기와 충돌하는 **기존 순서 의존 문제**로,
  이번 변경과 무관하다(파일별로 돌리면 통과).
- 프런트: `npx vite build` 성공(8.56초).

---

## 6. 마이그레이션·되돌리기

- 마이그레이션 **없음**. `tb_eval_datasets`·`tb_eval_qa_items`의 기존 컬럼만 쓴다.
- 기능 끄기: `EVAL_IMPORT_AUTO_FILL_ENABLED=false` → 체크박스가 사라지고 1단계 방식만 남는다.
  업로드 자체를 끄려면 `EVAL_DATASET_IMPORT_ENABLED=false`.
- 코드 되돌리기: `auto_fill.py`·테스트 삭제 + 위 수정 7개 파일 되돌리기. 다른 기능에 남는 영향 없음.
- 이미 만들어진 자동 채움 데이터셋은 일반 데이터셋이므로 화면에서 삭제하면 된다.

---

## 7. 남은 이슈

1. **실데이터 확인이 안 됐다.** dev에서 DS-01 질의로 올려 보고, 검색 상위 3건이 실제 근거를 포함하는
   비율을 봐야 `GOLD_COUNT`·`TOP_K` 기본값을 정할 수 있다(지금은 10/3로 둔 추정값).
2. **정답 초안 품질**은 챗봇 기본 LLM(`VLLM_API_URL`·`VLLM_MODEL_NAME`)으로 만든다. 모델을 고를 수 있게
   할지(생성 화면처럼 `llm_backend`·모델 선택) 미결. 지금은 `vllm` 고정.
3. 검수 화면에서 **근거 청크를 직접 고르는 UI**(설계 2단계)는 아직 없다. 지금은 `PATCH /eval/items/{qa_id}`로
   청크ID를 넣어 바꿀 수 있고, 후보 5건은 `match.hits`에 들어 있지만 화면에 목록으로 띄우지는 않는다.
4. 기존 실패 3건(프롬프트 문구·생성 건수 기대값)과 전체 묶음 수집 오류는 이 작업 범위 밖이다. 고칠지 판단 필요.
5. 자동 채움 중에 서버가 재시작되면 그 데이터셋은 `generating`에 남는다(기존 LLM 생성 경로와 같은 한계).
   되살리는 방법은 삭제 후 다시 올리기.

---

## 8. dev 실행 결과 확인과 수정 (2026-12-04 추가)

DS-01 100건(거절 10건 포함)을 자동 채움으로 올려 평가한 결과(dev run 2)가 이상하게 낮게 나와 원인을 확인했다. **검색이 나빠진 것이 아니라 네 가지가 겹친 것**이다. 결정 사항은 변경로그 D-27.

### 8.1 run 2 원본 값과 원인

| 지표 | run 2 (자동 채움 100건) | run 1 (LLM 생성 30건) | 원인 |
|---|---|---|---|
| 거절 정확률 | **0.000** (10건 전부 실패) | — | 원인 ① |
| 기대 동작 적합률 | 0.900 | 1.000 | 원인 ① |
| 시험1 `rrf.hit@10` | **0.730** (73/100) | 1.000 | 원인 ②③④ |
| 시험2 `rerank.ndcg@5` | 0.319 | 0.881 | 원인 ③ |
| `rrf.recall@10` | 0.628 | 1.000 | 원인 ③ |
| `rrf.recall@1` | 0.171 | 0.600 | 원인 ③ (상한 1/3) |
| 인용 완전성 | 0.190 | 0.933 | 원인 ③ |
| 답변 정답률(F2) | 0.718 | 0.759 | 정상 |

**① 거절 성공 10건을 전부 실패로 셌다** — 챗봇은 10건 모두 표준 문구로 정확히 거절했다. 두 곳에서 오판:
`REFUSAL_PATTERNS`에 실제 문구("…근거를 찾지 못했습니다")가 없었고, `not_enough_info`의 기대 동작 판정이
`correct = not has_answer`여서 거절 문구를 답변으로 내보내는 파이프라인에서는 영원히 실패했다.

**② 그 10건이 검색 지표 분모에서 0점으로 잡혔다** — 합의서 시험1·2는 분모가 전체 질의 수인데
거절 문항은 `not_enough_info`가 `_SKIP_RETRIEVAL_BEHAVIORS`에 없어 gold 0건으로 계산돼 '정답 없음' 제외로
잡히고 0점이 됐다. 거절 10건이 섞인 질의셋은 시험1 상한이 0.90이 된다.

**③ 근거를 3건 박은 탓에 구조적으로 깎였다** — 85건 전부 gold 3건인데 보통 그중 1건만 진짜 근거다.
`recall@1`은 수학적 상한이 1/3, 인용 완전성은 `인용된 gold / 3`(챗봇은 보통 2건 인용) → 0.19.
gold 3건 중 top-10에 든 개수 분포: 0건 12 / 1건 15 / 2건 27 / 3건 31 → recall@10 = 162/255 = 0.635.
가장 잘 맞은 gold의 평가 검색 순위는 **1위 44건**, 2~8위 29건, 10위 밖 12건 → 85건 기준 hit@10 0.859.
110개 청크가 258개 gold 칸을 채웠고 한 청크는 14개 질의의 gold에 들어갔다(모든 질의에 끌려오는 범용 청크).

**④ 자동 채움 검색 4건이 실패했다(이번 구현의 버그)** — Q008·Q009·Q030·Q033의 `match.error`:
`Conversion between sparse and regular vectors failed`, `dictionary changed size during iteration`.
행 4건을 동시에 돌렸는데 Qdrant BM25 sparse 인코딩이 동시 호출에 안전하지 않다
(같은 이유로 `retrieval_adapter._KIWI_EVAL_LOCK`이 이미 있지만 하이브리드 경로에는 없었다).

**덧붙여** 자동 채움은 `EvalRetriever.search_rrf`(LLM 재작성 없음), 평가는 운영 그래프 전체
(`analyze_and_rewrite` → `build_metadata_filter` → `retrieve`)를 돈다. 경로가 달라 gold 3건이 모두
평가 상위 10 밖인 문항이 12건(14%) 나왔다. 자기 채점이 성립하지 않는 이유이기도 하고, 해석이 어려운 이유이기도 하다.

### 8.2 고친 것

| 파일 | 내용 |
|---|---|
| `app/evaluation/metrics/answer_correctness_v1.py` | `is_system_refusal()` 추가 — 챗봇 표준 안내 문구(`user_messages`의 `no_context`·`out_of_scope`)를 거절로 인정. 패턴에 "찾지 못했"·"지원하지 않습니다" 추가 |
| `app/evaluation/runner/e2e_evaluator.py` | `not_enough_info` 판정을 '거절 문구면 정답'으로. `_SKIP_RETRIEVAL_BEHAVIORS`에 `not_enough_info` 추가(검색·재랭킹 지표를 매기지 않음) |
| `app/evaluation/metric_catalog.py` | `NO_GOLD_BY_DESIGN_REASONS` 추가(거절·가드레일·권한 거부) |
| `app/evaluation/runner/eval_runner.py` | 합의서 시험1·2 분모에서 위 사유의 제외 문항을 뺀다. 실행 오류·근거 미확정은 그대로 0점 |
| `app/core/config.py`, `.env.example` | `EVAL_IMPORT_AUTO_FILL_GOLD_COUNT` 기본값 **3 → 1** |
| `app/evaluation/dataset/auto_fill.py` | 검색 호출을 `_SEARCH_LOCK`으로 직렬화(정답 생성은 그대로 동시 실행) |
| `tests/test_eval_e2e.py` | 거절 판정 2건 보강 + 분모 테스트 2건 추가 |
| `tests/test_eval_dataset_auto_fill.py` | 검색 비동시 실행 회귀 테스트 추가 |

테스트: `test_eval_e2e.py` **20 passed / 1 skipped**, `test_eval_dataset_auto_fill.py` **18 passed**,
평가 관련 12개 파일 묶음 **167 passed / 4 skipped / 3 failed**(실패 3건은 이전부터 있던
프롬프트 문구·생성 건수 기대값 불일치로 이번 변경과 무관).

### 8.3 다시 측정해야 한다

run 2 값은 폐기한다. 수정 뒤 **질의셋을 다시 올려(근거 1건, 검색 직렬) 평가를 재실행**해야 보고서에 쓸 값이 나온다.
같은 질의셋으로 환산한 기대치: 거절 정확률 1.00, 기대 동작 적합률 1.00, 시험1 분모 90(거절 10건 제외).

### 8.4 남은 확인 사항

- **운영 하이브리드 검색에 동시 호출 락이 없다.** 자동 채움에서 드러났지만 원인은 공용 경로
  (`retrieve._search_qdrant_hybrid` → `KiwiBm25Encoder.encode_query` → qdrant_client 로컬 추론)에 있다.
  동시 사용자 부하에서 같은 오류가 날 수 있으므로 별도 확인·대응이 필요하다(이번 범위 밖).
- 자동 채움 검색 경로를 평가와 같은 운영 그래프로 맞출지 미결. 맞추면 해석이 쉬워지지만 자기 채점이 더 세진다.

---

## 9. 요구사항 정의서·기능 목록에 반영할 것

- F-6-05(평가 데이터셋 등록)에 "질의문만 있는 질의셋 업로드 → 근거·정답 자동 채움(검수 필수)" 추가
- TST-02 완료 기준에 "자동 채움으로 만든 근거는 검수 승인 후에만 골드셋으로 확정" 명시
- UI-16 화면 설명에 체크박스 [근거·정답을 자동으로 채우기]와 진행률 표시 추가
