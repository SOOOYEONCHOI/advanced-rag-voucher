# AI+ 인증 시험 평가 대본 (Recall@10 · NDCG@5 · 반환 시간) — 시험 스크립트 기준

> 기준: `adrag_backend/scripts/aiplus_*.py` 시험 스크립트 · 관련 ID: R8-7, 시험합의서 시험 1·2·4
> 경로는 `adrag_backend/` 기준 · 줄 번호는 2026-11-24 작업 폴더 기준 · 각 항목의 ‘스크립트 위치’는 스크립트 `run()`/`main()` 안 단계 주석(`# 1.` ~ `# 6.`)
> 표기: 🗣 말할 내용 · 🖥 보여주기 · ▶ 실행 · 코드 발췌는 HTML 대본(`AI+인증_시험평가_대본.html`)에 있다

---

## 0. 사전 준비

- [ ] 관리자 > 평가 > 데이터셋 > **시험 데이터셋** 버튼으로 xlsx 받기(`질의`·`정답 근거` 시트). 아래 명령에서는 `aiplus_testset.xlsx`로 이름을 바꿔 쓴다
- [ ] 시험 1·2: 백엔드 컨테이너에 스크립트가 있는지 확인(`docker exec chatbot_backend ls scripts/aiplus_test1_recall10.py`)
- [ ] 시험 4: 시험 PC에 Python 3.10+, `pip install httpx openpyxl`, `aiplus_test4_latency.py`·`aiplus_common.py` 두 파일 복사, 시험 전용 계정 준비
- [ ] 리허설: 세 스크립트를 한 번씩 끝까지 돌려 결과 CSV가 생기는지 확인
- [ ] 코드 편집기에 `scripts/aiplus_test1_recall10.py`·`aiplus_test2_ndcg5.py`·`aiplus_test4_latency.py`·`aiplus_search.py`·`aiplus_common.py`와 `app/graphs/nodes/retrieve.py`·`rerank.py`를 열어 둔다
- [ ] **시험 4 판정 기준 확인**: 스크립트는 **최종 답변 완료 평균 ≤ 5초**(`TARGET_MS = 5000`)로 판정하고, 첫 토큰 평균은 참고로 함께 출력한다. 시험 담당자와 이 기준을 미리 맞춘다

## 1. 도입 (1분)

🗣 “합의서 방법대로 시험 1 검색 완전성(Recall@10), 시험 2 검색 최종 정합성(NDCG@5), 시험 4 답변 생성 평균 반환 시간을 스크립트로 확인하겠습니다. 지표마다 합의서의 소스 코드 확인 항목을 스크립트의 단계 번호 순서대로 보여 드린 뒤, 스크립트를 실행해 결과를 확인하겠습니다.”

| 시험 | 스크립트 | 실행 위치 | 무엇을 호출하나 |
|---|---|---|---|
| 1 Recall@10 | `scripts/aiplus_test1_recall10.py` | 백엔드 컨테이너 안 | 운영 검색 노드 `retrieve` |
| 2 NDCG@5 | `scripts/aiplus_test2_ndcg5.py` | 백엔드 컨테이너 안 | 운영 검색 노드 `retrieve` + 재랭킹 노드 `rerank` |
| 4 반환 시간 | `scripts/aiplus_test4_latency.py` | 시험 PC | 챗봇 화면과 같은 API `POST /api/query/stream` |

🗣 “시험 1·2는 서버 안에서 운영 챗봇의 검색·재랭킹 코드를 그대로 불러 쓰기 때문에 백엔드 컨테이너에서 실행합니다. 시험 4는 사용자와 같은 위치에서 시간을 재야 하므로 시험 PC에서 API를 호출합니다.”

---

## 2. 시험 1 · 검색 완전성 Recall@10

🗣 “질의마다 운영 챗봇과 같은 하이브리드 검색으로 상위 10개 청크를 뽑고, 그 안에 정답 근거 청크가 하나라도 있으면 ‘포함’으로 셉니다. 포함된 질의 수를 전체 질의 수로 나눈 값이고, 목표는 80% 이상입니다.”

**실행 흐름**: 실행 `aiplus_test1_recall10.py main() → run()` → 데이터 `load_testset()` → 구성 요소 `load_components()` → 질의마다 `hybrid_search() → top_k_chunk_ids() → hit_at_k()` → 집계 `hits ÷ 전체 질의 수`

### 소스 코드 확인

#### 1) 시험 데이터 및 정답 데이터를 불러오는 코드
_스크립트 위치: `aiplus_test1_recall10.py` # 1. (L41)_

| | 파일 | 함수 | 줄 |
|---|---|---|---|
| ① | `scripts/aiplus_test1_recall10.py` | run | L41–43 |
| ② | `scripts/aiplus_common.py` | load_testset ('질의' 시트) | L68–79 |
| ③ | `scripts/aiplus_common.py` | load_testset ('정답 근거' 시트) | L81–87 |
| ④ | `scripts/aiplus_common.py` | assign_collections | L102–113 |

**설명**

- ① 시험 데이터 파일(평가 > 데이터셋 > **시험 데이터셋** 버튼으로 받은 xlsx)을 불러오고, 질의마다 검색할 컬렉션을 정합니다.
- ② `질의` 시트를 위에서부터 읽어 질의ID·질의문·법령으로 시험 질의 목록을 만듭니다. 질의ID나 질의문이 비었거나 질의ID가 중복되면 시작 전에 멈춥니다.
- ③ `정답 근거` 시트의 **청크ID**를 질의ID별로 모아 **정답 근거 청크 집합**(`gold_chunk_ids`)을 만듭니다. 한 질의에 근거가 여러 개면 모두 정답입니다. 청크ID는 Qdrant 포인트 ID라 검색 결과의 ID와 그대로 비교됩니다.
- ④ 질의별 검색 컬렉션을 정합니다. 우선순위는 질의 시트 `컬렉션` 열 → `--collection-map`(법령=컬렉션) → `--collection`입니다.

🗣 **요약** “시험 데이터 파일에서 시험 질의와 질의별 정답 근거 청크ID를 읽어 옵니다.”

#### 2) 임베딩 모델 및 하이브리드 검색에 필요한 구성 요소를 불러오는 코드
_스크립트 위치: `aiplus_test1_recall10.py` # 2. (L45)_

| | 파일 | 함수 | 줄 |
|---|---|---|---|
| ① | `scripts/aiplus_test1_recall10.py` | run | L45–47 |
| ② | `scripts/aiplus_search.py` | load_components | L45–49 |
| ③ | `app/graphs/dependencies.py` | default_graph_dependencies | L16–18 |
| ④ | `app/core/container.py` | _EMBEDDING_FACTORIES · _VECTOR_STORE_FACTORIES · PipelineContainer.kiwi_bm25_encoder | L44 · L47–56 · L95–99 |
| ⑤ | `app/clients/embedding_client.py` | EmbeddingClient.__init__ | L33–39 |
| ⑥ | `app/clients/kiwi_bm25_encoder.py` | KiwiBm25Encoder.__init__ | L22–27 |
| ⑦ | `app/repositories/vector_repository.py` | VectorRepository.__init__ | L78 |
| ⑧ | `app/utils/kiwi_tokenizer.py` | get_kiwi → _build_kiwi | L127 → L155 |

**설명**

- ① 검색 구성 요소를 불러오고, 사용한 모델·검색 설정(임베딩 모델 이름, 가중 RRF k, 후보 수 등)을 화면 머리말에 출력합니다. 서버 주소·키는 출력하지 않습니다.
- ② 운영 그래프와 같은 의존성을 만들고 **임베딩 클라이언트**, **Kiwi BM25 인코더**, **Qdrant 저장소**를 미리 만들어 둡니다. 규칙 기반 질의 전처리기도 함께 준비합니다.
- ③ 운영 챗봇 그래프가 쓰는 것과 **같은 설정**(관리자 화면 설정 반영)과 컨테이너를 만듭니다.
- ④ 컨테이너가 실제 객체를 만듭니다. 처음 한 번 만들고 시험 질의 전체에서 재사용하므로 질의마다 다시 연결하지 않습니다.
- ⑤ 임베딩 모델 이름(`embedding_model_name`)과 GPU 서버 주소를 설정에서 읽습니다. 모델은 GPU 서버(vLLM)에서 서비스되고, 여기서는 그 서버를 부르는 클라이언트를 만듭니다.
- ⑥ BM25 상수(k1, b, 평균 문서 길이)와 Kiwi 토큰 정책 버전을 설정에서 읽습니다. 문서 적재 때와 같은 정책이라 질의와 문서가 같은 기준으로 단어가 나뉩니다.
- ⑦ Qdrant 벡터 DB에 연결합니다. 의미 검색과 BM25 검색 모두 이 연결로 수행합니다.
- ⑧ Kiwi 형태소 분석기를 처음 질의를 나눌 때 한 번 만들고 이후 재사용합니다.

🗣 **요약** “의미 검색용 임베딩 모델 클라이언트, 키워드 검색용 Kiwi BM25 인코더, 두 검색을 수행할 Qdrant 연결을 운영 챗봇과 같은 설정으로 불러옵니다.”

#### 3) 시험 데이터를 입력하여 임베딩 기반 의미 검색과 BM25 기반 키워드 검색을 수행하는 코드
_스크립트 위치: `aiplus_test1_recall10.py` # 3·4. (L54)_

| | 파일 | 함수 | 줄 |
|---|---|---|---|
| ① | `scripts/aiplus_test1_recall10.py` | run | L54–55 |
| ② | `scripts/aiplus_search.py` | _initial_state (호출: hybrid_search L104) | L74–90 |
| ③ | `scripts/aiplus_search.py` | hybrid_search | L105–111 |
| ④ | `app/graphs/nodes/retrieve.py` | retrieve (운영 검색 노드) | L175–180 · L221–233 |
| ⑤ | `app/graphs/nodes/retrieve.py` | _search_qdrant_hybrid | L100–111 |
| ⑥ | `app/clients/embedding_client.py` | EmbeddingClient.embed_query | L172–182 |
| ⑦ | `app/clients/kiwi_bm25_encoder.py` | KiwiBm25Encoder.encode_query | L63–68 |

**설명**

- ① 시험 질의를 한 건씩 하이브리드 검색 함수에 넣습니다.
- ② 운영 검색 노드에 넣을 입력을 만듭니다. 운영 챗봇의 질의 분석 중 **규칙 기반 전처리**(정규화·약어 확장·조문 패턴·키워드 추출, LLM 없음)만 하고, **LLM 질의 재작성은 하지 않습니다**. 그래서 검색어는 시험 질의 원문 하나입니다(`rewritten_queries=[question]`).
- ③ **운영 챗봇 그래프의 검색 노드 `retrieve`를 그대로 호출**하고 검색 시간을 잽니다. 검색이 실패하면 그 질의는 오류로 처리합니다.
- ④ 검색 노드가 검색어 묶음(의미 검색용 원문, BM25용 정규화 질의)을 만들고, 후보 수 `candidate_top_k`(설정값)로 Qdrant 하이브리드 검색을 실행합니다.
- ⑤ 의미 검색 질의 벡터(`embed_query`)와 BM25 키워드 질의(`encode_query`)를 만듭니다.
- ⑥ **의미 검색 질의**: 질의 앞에 모델 권장 안내문(instruct)을 붙여 GPU 서버의 임베딩 모델로 보내고, 받은 벡터를 정규화합니다.
- ⑦ **키워드 검색 질의**: Kiwi 형태소 분석으로 질의를 단어로 나누고(`normalize_query`) Qdrant BM25 형식으로 만듭니다.

🗣 **요약** “시험 질의 원문을 임베딩 모델로 벡터로 바꿔 의미 검색을, Kiwi 형태소 분석으로 키워드로 바꿔 BM25 검색을 합니다. 검색은 운영 챗봇의 검색 노드를 그대로 씁니다.”

#### 4) 검색 결과를 통합하여 질의별 상위 10개 문서 청크를 추출하는 코드
_스크립트 위치: `aiplus_test1_recall10.py` # 3·4. (L54)_

| | 파일 | 함수 | 줄 |
|---|---|---|---|
| ① | `app/graphs/nodes/retrieve.py` | retrieve (질의 유형·RRF 가중치) | L203–205 |
| ② | `app/graphs/nodes/retrieve.py` | _search_qdrant_hybrid | L115–136 |
| ③ | `app/repositories/vector_repository.py` | VectorRepository.search_hybrid | L608–643 |
| ④ | `app/graphs/nodes/retrieve.py` | retrieve (키워드 가산·후보 자르기·청크 변환) | L260–261 · L294–303 |
| ⑤ | `scripts/aiplus_test1_recall10.py` | run → top_k_chunk_ids | L57 → L30–37 |

**설명**

- ① 규칙 전처리 결과로 질의 유형(법령 조문·메뉴·사고 사례·개념 설명)을 나누고, 유형별 **RRF 가중치**(의미 검색과 키워드 검색의 비중)를 정합니다.
- ② 가중치와 RRF 상수 `k`(`hybrid_rrf_k`), 후보 수를 Qdrant 검색 함수에 넘깁니다.
- ③ Qdrant 한 번의 요청 안에서 **의미 검색**(`using="dense"`)과 **BM25 검색**(`kiwi_bm25`)으로 각각 후보를 뽑고(`Prefetch`), **가중 RRF**로 하나의 순위로 합칩니다. RRF 점수는 각 검색의 순위 r마다 가중치 ÷ (k + r)를 더한 값이라, 두 검색에서 모두 순위가 높은 청크가 위로 올라옵니다. 결과는 (청크ID, 점수, 본문 정보) 목록입니다.
- ④ 질의 키워드와 청크 키워드가 맞으면 점수를 조금 올린 뒤(`apply_soft_boost`) 후보 수만큼 자르고, 청크 형식으로 바꿔 돌려줍니다.
- ⑤ 통합 순위에서 같은 청크ID는 첫 순위만 남기고 **질의별 상위 10개 청크ID**를 뽑습니다(`TOP_K = 10`).

🗣 **요약** “의미 검색과 BM25 검색 결과를 Qdrant가 가중 RRF로 하나의 순위로 합치고, 스크립트가 그중 상위 10개 청크를 뽑습니다.”

#### 5) 상위 10개 검색 결과와 정답 데이터를 비교하여 정답 근거 청크의 포함 여부를 확인하는 코드
_스크립트 위치: `aiplus_test1_recall10.py` # 5. (L63)_

| | 파일 | 함수 | 줄 |
|---|---|---|---|
| ① | `scripts/aiplus_test1_recall10.py` | run | L63–67 |
| ② | `app/evaluation/metrics/retrieval_metrics.py` | hit_at_k | L43–51 |
| ③ | `app/evaluation/metrics/retrieval_metrics.py` | _dedup_preserve_order | L15–29 |
| ④ | `app/evaluation/metrics/retrieval_metrics.py` | first_rank (참고: 정답 첫 순위) | L114–125 |

**설명**

- ① 상위 10개 청크ID와 정답 청크ID 집합을 비교 함수에 넘겨 **포함 여부(1/0)**를 받습니다. 정답이 등록되지 않은 질의는 0으로 두고 상태를 `no_gold`로 표시합니다.
- ② 판정 함수입니다. **상위 10개 중 정답 청크가 하나라도 있으면 1.0, 없으면 0.0**입니다.
- ③ 같은 청크ID가 두 번 나오면 첫 번째만 남겨, 중복이 순위를 차지하지 않게 합니다.
- ④ (참고) 정답이 처음 나온 순위를 구해 결과 CSV에 남깁니다. 지표 계산에는 쓰지 않습니다.

🗣 **요약** “상위 10개 청크ID를 정답 청크ID와 비교해, 하나라도 맞으면 1, 없으면 0으로 질의별 포함 여부를 정합니다.”

#### 6) 전체 시험 데이터에 대한 검색 완전성(Recall@10)을 산출하는 코드
_스크립트 위치: `aiplus_test1_recall10.py` # 6. (L77)_

| | 파일 | 함수 | 줄 |
|---|---|---|---|
| ① | `scripts/aiplus_test1_recall10.py` | run (질의별 합계) | L68 |
| ② | `scripts/aiplus_test1_recall10.py` | run (합계 ÷ 전체 질의 수) | L77–79 |
| ③ | `scripts/aiplus_test1_recall10.py → scripts/aiplus_common.py` | write_csv · write_json | L81–84 · L105 → L116–122 |
| ④ | `scripts/aiplus_test1_recall10.py` | run (판정·출력) | L102–103 · L106–111 |

**설명**

- ① 질의마다 포함 여부(1/0)를 더합니다. 검색 오류·정답 없음 질의는 0으로 더해집니다.
- ② 계산식입니다. **정답이 포함된 질의 수 ÷ 전체 시험 질의 수 × 100**. 분모는 오류·정답 없음 질의를 포함한 전체입니다. 예: 117 ÷ 120 × 100 = 97.50%.
- ③ 질의별 결과(`test1_recall10_items.csv`: 포함 여부, 정답 첫 순위, 상위 10개 청크, 검색 시간)와 요약(`test1_recall10_summary.json`)을 저장합니다.
- ④ 목표 80% 이상과 비교해 만족 여부를 정하고 화면에 출력합니다.

🗣 **요약** “질의별 포함 여부(1/0)를 모두 더해 전체 시험 질의 수로 나눈 값이 검색 완전성 Recall@10이고, 질의별 결과는 CSV로 저장됩니다.”

### 실행 및 결과 확인

```bash
# 운영 WAS (컨테이너 chatbot_backend · /app 읽기 전용이라 결과는 /tmp 아래에 쓴다)
sudo docker cp aiplus_testset.xlsx chatbot_backend:/tmp/aiplus_testset.xlsx
sudo docker exec -w /app chatbot_backend python scripts/aiplus_test1_recall10.py \
    --file /tmp/aiplus_testset.xlsx \
    --collection-map "산업안전보건법=chatbot_산업안전보건법,중대재해처벌법=chatbot_중대재해처벌법" \
    --out /tmp/aiplus_result
sudo docker cp chatbot_backend:/tmp/aiplus_result ./aiplus_result

# dev (WSL, 저장소 루트 · 컨테이너 rag-backend-dev · dev 컬렉션 이름은 AIE_)
docker cp aiplus_testset.xlsx rag-backend-dev:/tmp/aiplus_testset.xlsx
docker exec -w /app rag-backend-dev python scripts/aiplus_test1_recall10.py \
    --file /tmp/aiplus_testset.xlsx --collection-map "산업안전보건법=AIE_산업안전보건법,중대재해처벌법=AIE_중대재해처벌법" --out /tmp/aiplus_result
```

🖥 화면 마지막 줄의 지표 값과 만족/불만족 표시 → `test1_recall10_items.csv`에서 질의별 결과 확인(선택: 질의 1건의 정답 청크ID와 상위 결과 대조)

---

## 3. 시험 2 · 검색 최종 정합성 NDCG@5

🗣 “하이브리드 검색 후보를 운영 챗봇과 같은 Reranker 모델로 다시 정렬하고, 상위 5개 안에 정답이 얼마나 높은 순위로 있는지 NDCG@5로 계산합니다. 질의별 값을 평균하고, 목표는 0.8 이상입니다.”

**실행 흐름**: 실행 `aiplus_test2_ndcg5.py main() → run()` → 데이터 `load_testset()` → 구성 요소 `load_components(with_reranker=True)` → 질의마다 `hybrid_search() → rerank_chunks() → 상위 5개 → ndcg_at_k()` → 집계 `NDCG@5 합 ÷ 전체 질의 수`

### 소스 코드 확인

#### 1) 시험 데이터 및 정답 데이터를 불러오는 코드
_스크립트 위치: `aiplus_test2_ndcg5.py` # 1. (L32)_

| | 파일 | 함수 | 줄 |
|---|---|---|---|
| ① | `scripts/aiplus_test2_ndcg5.py` | run | L32–34 |
| ② | `scripts/aiplus_common.py` | load_testset ('질의' 시트) | L68–79 |
| ③ | `scripts/aiplus_common.py` | load_testset ('정답 근거' 시트) | L81–87 |
| ④ | `scripts/aiplus_common.py` | assign_collections | L102–113 |

**설명**

- ① 시험 데이터 파일(평가 > 데이터셋 > **시험 데이터셋** 버튼으로 받은 xlsx)을 불러오고, 질의마다 검색할 컬렉션을 정합니다.
- ② `질의` 시트를 위에서부터 읽어 질의ID·질의문·법령으로 시험 질의 목록을 만듭니다. 질의ID나 질의문이 비었거나 질의ID가 중복되면 시작 전에 멈춥니다.
- ③ `정답 근거` 시트의 **청크ID**를 질의ID별로 모아 **정답 근거 청크 집합**(`gold_chunk_ids`)을 만듭니다. 한 질의에 근거가 여러 개면 모두 정답입니다. 청크ID는 Qdrant 포인트 ID라 검색 결과의 ID와 그대로 비교됩니다.
- ④ 질의별 검색 컬렉션을 정합니다. 우선순위는 질의 시트 `컬렉션` 열 → `--collection-map`(법령=컬렉션) → `--collection`입니다.

🗣 **요약** “시험 1과 같은 함수로 시험 질의와 질의별 정답 근거 청크ID를 읽어 옵니다.”

#### 2) 임베딩 모델 및 Reranker 모델을 불러오는 코드
_스크립트 위치: `aiplus_test2_ndcg5.py` # 2. (L36)_

| | 파일 | 함수 | 줄 |
|---|---|---|---|
| ① | `scripts/aiplus_test2_ndcg5.py` | run | L36–38 |
| ② | `scripts/aiplus_search.py` | load_components (with_reranker=True) | L45–53 |
| ③ | `app/graphs/dependencies.py` | default_graph_dependencies | L16–18 |
| ④ | `app/core/container.py` | _EMBEDDING_FACTORIES · _RERANKER_FACTORIES · PipelineContainer.reranker | L44 · L57 · L125–128 |
| ⑤ | `app/clients/embedding_client.py` | EmbeddingClient.__init__ | L33–39 |
| ⑥ | `app/clients/reranker_client.py` | RerankerClient.__init__ | L52–57 |

**설명**

- ① 검색 구성 요소와 Reranker를 불러오고, 사용한 임베딩·Reranker 모델 이름과 검색 설정을 화면 머리말에 출력합니다.
- ② 시험 1과 같은 검색 구성 요소(임베딩 클라이언트·Kiwi BM25 인코더·Qdrant)에 더해 **Reranker 클라이언트**를 만듭니다. Reranker가 설정에서 꺼져 있으면(`ENABLE_RERANKING=false`) 시작 전에 멈춥니다.
- ③ 운영 챗봇 그래프와 **같은 설정**과 컨테이너를 씁니다.
- ④ 컨테이너가 임베딩 클라이언트와 Reranker 클라이언트를 처음 한 번 만들고 재사용합니다.
- ⑤ 임베딩 모델 이름과 GPU 서버 주소를 설정에서 읽습니다(의미 검색용).
- ⑥ Reranker 설정입니다. 출력 개수(`reranker_top_k`), GPU 서버 주소, 모델 이름(`reranker_model_name`), 시간 제한을 설정에서 읽습니다. 모델은 GPU 서버(vLLM)에서 서비스됩니다.

🗣 **요약** “검색 후보를 찾는 임베딩 모델 클라이언트와, 후보를 다시 정렬하는 Reranker 모델 클라이언트를 운영 챗봇과 같은 설정으로 불러옵니다.”

#### 3) 시험 데이터를 입력하여 임베딩 기반 의미 검색과 BM25 기반 키워드 검색을 수행하는 코드
_스크립트 위치: `aiplus_test2_ndcg5.py` # 3. (L45)_

| | 파일 | 함수 | 줄 |
|---|---|---|---|
| ① | `scripts/aiplus_test2_ndcg5.py` | run | L45–46 |
| ② | `scripts/aiplus_search.py` | _initial_state (호출: hybrid_search L104) | L74–90 |
| ③ | `scripts/aiplus_search.py` | hybrid_search | L105–111 |
| ④ | `app/graphs/nodes/retrieve.py` | retrieve (운영 검색 노드) | L175–180 · L221–233 |
| ⑤ | `app/graphs/nodes/retrieve.py` | _search_qdrant_hybrid | L100–111 |
| ⑥ | `app/clients/embedding_client.py` | EmbeddingClient.embed_query | L172–182 |
| ⑦ | `app/clients/kiwi_bm25_encoder.py` | KiwiBm25Encoder.encode_query | L63–68 |

**설명**

- ① 시험 질의를 한 건씩 하이브리드 검색 함수에 넣습니다.
- ② 운영 검색 노드에 넣을 입력을 만듭니다. 운영 챗봇의 질의 분석 중 **규칙 기반 전처리**(정규화·약어 확장·조문 패턴·키워드 추출, LLM 없음)만 하고, **LLM 질의 재작성은 하지 않습니다**. 그래서 검색어는 시험 질의 원문 하나입니다(`rewritten_queries=[question]`).
- ③ **운영 챗봇 그래프의 검색 노드 `retrieve`를 그대로 호출**하고 검색 시간을 잽니다. 검색이 실패하면 그 질의는 오류로 처리합니다.
- ④ 검색 노드가 검색어 묶음을 만들고 Qdrant 하이브리드 검색을 실행합니다. 의미 검색·BM25 결과는 시험 1의 4)와 같은 방식(가중 RRF)으로 합쳐지고, 후보 `candidate_top_k`개가 다음 단계 Reranker의 입력이 됩니다.
- ⑤ 의미 검색 질의 벡터(`embed_query`)와 BM25 키워드 질의(`encode_query`)를 만듭니다.
- ⑥ **의미 검색 질의**: 질의 앞에 모델 권장 안내문(instruct)을 붙여 GPU 서버의 임베딩 모델로 보내고, 받은 벡터를 정규화합니다.
- ⑦ **키워드 검색 질의**: Kiwi 형태소 분석으로 질의를 단어로 나누고(`normalize_query`) Qdrant BM25 형식으로 만듭니다.

🗣 **요약** “시험 1과 같은 하이브리드 검색으로 Reranker에 넘길 후보 청크를 찾습니다.”

#### 4) 하이브리드 검색 결과를 Reranker 모델에 입력하여 질의와 문서 청크 간 관련도를 평가하고 검색 결과를 재정렬하는 코드
_스크립트 위치: `aiplus_test2_ndcg5.py` # 4. (L48)_

| | 파일 | 함수 | 줄 |
|---|---|---|---|
| ① | `scripts/aiplus_test2_ndcg5.py` | run | L48–49 |
| ② | `scripts/aiplus_search.py` | rerank_chunks | L123–129 |
| ③ | `app/graphs/nodes/rerank.py → app/graphs/utils.py` | rerank → dedup_chunks_by_text | L107 → L25–38 |
| ④ | `app/graphs/nodes/rerank.py` | rerank → _build_rerank_text | L164 → L49–74 |
| ⑤ | `app/graphs/nodes/rerank.py` | rerank (Reranker 호출) | L166–172 |
| ⑥ | `app/clients/reranker_client.py` | RerankerClient.rerank → _call_score_api | L87–92 → L99 |
| ⑦ | `app/graphs/nodes/rerank.py` | rerank (점수 순 결과) | L189–200 |

**설명**

- ① 하이브리드 검색 결과(검색 노드 출력이 담긴 state)를 재정렬 함수에 넘깁니다.
- ② **운영 챗봇 그래프의 재랭킹 노드 `rerank`를 그대로 호출**하고 재랭킹 시간을 잽니다. Reranker 장애·시간 초과로 운영이 대체 결과를 내는 경우는 정상 재랭킹이 아니므로 시험에서는 오류로 처리합니다.
- ③ 본문이 똑같은 청크는 점수가 높은 하나만 남깁니다(본문 해시 비교). 같은 내용이 순위 두 칸을 차지하지 않게 합니다.
- ④ Reranker가 문맥을 알 수 있도록 본문 앞에 `[문서명]`·`[섹션]` 머리말을 붙인 입력 텍스트를 만듭니다.
- ⑤ **시험 질의 원문과 청크 텍스트들을 Reranker 모델에 넣어** 재정렬을 요청합니다. 출력 개수는 `reranker_top_k`(설정값)입니다.
- ⑥ Reranker 모델(GPU 서버, vLLM `/v1/score`)이 **질의–청크 쌍마다 관련도 점수**를 매기고, 점수가 높은 순으로 정렬해 상위 개수만 돌려줍니다.
- ⑦ 점수 순서대로 원래 청크(청크ID·본문 정보)를 되찾고, 점수를 관련도 점수로 바꿔 재정렬 결과를 만듭니다.

🗣 **요약** “검색 후보를 문서명·섹션을 붙인 텍스트로 만들어 운영과 같은 Reranker 모델에 넣고, 질의와의 관련도 점수 순으로 다시 정렬합니다.”

#### 5) 재정렬된 상위 5개 문서 청크의 관련도 및 순위를 정답 데이터와 비교하여 질의별 NDCG@5를 산출하는 코드
_스크립트 위치: `aiplus_test2_ndcg5.py` # 5. (L60)_

| | 파일 | 함수 | 줄 |
|---|---|---|---|
| ① | `scripts/aiplus_test2_ndcg5.py` | run (상위 5개) | L51–52 |
| ② | `scripts/aiplus_test2_ndcg5.py` | run (질의별 NDCG@5) | L60–63 |
| ③ | `app/evaluation/metrics/retrieval_metrics.py` | ndcg_at_k | L88–103 |
| ④ | `app/evaluation/metrics/retrieval_metrics.py` | gold_ranks (참고: 정답 순위) | L106–111 |

**설명**

- ① 재정렬 결과에서 **상위 5개** 청크ID를 순위대로 뽑습니다(`TOP_K = 5`).
- ② 상위 5개 청크ID와 정답 청크ID 집합을 계산 함수에 넘겨 질의별 NDCG@5를 받습니다. 정답이 없거나 오류가 난 질의는 0점입니다.
- ③ 계산식입니다. · **관련도**: 정답 근거 청크면 1, 아니면 0. · **DCG@5**: 상위 5개 중 정답이 있는 순위 i마다 1/log₂(i+1)을 더합니다. 1위 1.0, 2위 0.63, 3위 0.5처럼 아래 순위일수록 작습니다. · **IDCG@5**: 정답이 1위부터 빈틈없이 있는 가장 이상적인 경우의 DCG입니다(정답 수와 5 중 작은 개수). · **NDCG@5 = DCG@5 ÷ IDCG@5**. 0~1 사이 값이고 정답이 위쪽에 있을수록 1에 가깝습니다. 같은 청크ID 중복은 먼저 제거합니다. 예: 정답 1개가 1위면 1.0, 2위면 0.63, 상위 5개에 없으면 0.
- ④ (참고) 정답 청크가 나온 순위들을 결과 CSV에 남깁니다. 지표 계산에는 쓰지 않습니다.

🗣 **요약** “재정렬 상위 5개에서 정답이 몇 위에 있는지 보고, 높은 순위일수록 큰 점수를 주는 NDCG@5를 질의마다 계산합니다.”

#### 6) 전체 시험 데이터에 대한 질의별 NDCG@5의 평균을 산출하는 코드
_스크립트 위치: `aiplus_test2_ndcg5.py` # 6. (L74)_

| | 파일 | 함수 | 줄 |
|---|---|---|---|
| ① | `scripts/aiplus_test2_ndcg5.py` | run (질의별 합계) | L64 |
| ② | `scripts/aiplus_test2_ndcg5.py` | run (합계 ÷ 전체 질의 수) | L74–76 |
| ③ | `scripts/aiplus_test2_ndcg5.py → scripts/aiplus_common.py` | write_csv · write_json | L78–81 · L102 → L116–122 |
| ④ | `scripts/aiplus_test2_ndcg5.py` | run (판정·출력) | L99–100 · L103–105 |

**설명**

- ① 질의마다 NDCG@5 값을 더합니다. 오류·정답 없음 질의는 0으로 더해집니다.
- ② 계산식입니다. **질의별 NDCG@5의 합 ÷ 전체 시험 질의 수**. 분모는 오류·정답 없음 질의를 포함한 전체입니다.
- ③ 질의별 결과(`test2_ndcg5_items.csv`: NDCG@5, 정답 순위, 재랭킹 상위 5개와 점수, 검색·재랭킹 시간)와 요약(`test2_ndcg5_summary.json`)을 저장합니다.
- ④ 목표 0.8(80%) 이상과 비교해 만족 여부를 정하고 화면에 출력합니다.

🗣 **요약** “질의별 NDCG@5를 모두 더해 전체 시험 질의 수로 나눈 평균이 검색 최종 정합성이고, 질의별 결과는 CSV로 저장됩니다.”

### 실행 및 결과 확인

```bash
# 운영 WAS (컨테이너 chatbot_backend · /app 읽기 전용이라 결과는 /tmp 아래에 쓴다)
sudo docker cp aiplus_testset.xlsx chatbot_backend:/tmp/aiplus_testset.xlsx
sudo docker exec -w /app chatbot_backend python scripts/aiplus_test2_ndcg5.py \
    --file /tmp/aiplus_testset.xlsx \
    --collection-map "산업안전보건법=chatbot_산업안전보건법,중대재해처벌법=chatbot_중대재해처벌법" \
    --out /tmp/aiplus_result
sudo docker cp chatbot_backend:/tmp/aiplus_result ./aiplus_result

# dev (WSL, 저장소 루트 · 컨테이너 rag-backend-dev · dev 컬렉션 이름은 AIE_)
docker cp aiplus_testset.xlsx rag-backend-dev:/tmp/aiplus_testset.xlsx
docker exec -w /app rag-backend-dev python scripts/aiplus_test2_ndcg5.py \
    --file /tmp/aiplus_testset.xlsx --collection-map "산업안전보건법=AIE_산업안전보건법,중대재해처벌법=AIE_중대재해처벌법" --out /tmp/aiplus_result
```

🖥 화면 마지막 줄의 지표 값과 만족/불만족 표시 → `test2_ndcg5_items.csv`에서 질의별 결과 확인(선택: 질의 1건의 정답 청크ID와 상위 결과 대조)

---

## 4. 시험 4 · 답변 생성 평균 반환 시간

🗣 “시험 PC에서 시험 질의를 챗봇 화면과 같은 We.RAG 스트리밍 API에 한 건씩 순서대로 보냅니다. 질의마다 요청을 보내기 직전부터 문서 검색, 재랭킹, 답변 생성이 모두 끝났다는 완료 신호를 받을 때까지 시간을 재고, 전체 평균을 냅니다.”

**실행 흐름**: 실행 (시험 PC) `aiplus_test4_latency.py main()` → 데이터 `load_testset(with_gold=False)` → 로그인 `login() → Bearer 토큰` → 질의마다 (1건씩) `ask() → POST /api/query/stream` → 집계 `최종 완료 시간 합 ÷ 전체 질의 수`

### 소스 코드 확인

#### 1) 시험 데이터를 불러오는 코드
_스크립트 위치: `aiplus_test4_latency.py` # 1. (L127)_

| | 파일 | 함수 | 줄 |
|---|---|---|---|
| ① | `scripts/aiplus_test4_latency.py` | main | L127–129 |
| ② | `scripts/aiplus_common.py` | load_testset ('질의' 시트) | L68–79 |
| ③ | `scripts/aiplus_common.py` | assign_collections | L102–113 |

**설명**

- ① 시험 데이터 파일을 불러옵니다. 반환 시간 측정에는 질의문만 있으면 되므로 정답 근거는 읽지 않습니다(`with_gold=False`).
- ② `질의` 시트를 위에서부터 읽어 시험 질의 목록을 만듭니다. 이 순서대로 질의를 보냅니다.
- ③ 질의별 검색 컬렉션을 정합니다(시험 1·2와 같은 규칙).

🗣 **요약** “시험 데이터 파일에서 시험 질의를 순서대로 읽어 옵니다.”

#### 2) 시험 데이터를 We.RAG에 입력하여 질의별 답변 생성을 요청하는 코드
_스크립트 위치: `aiplus_test4_latency.py` # 2~4. (L142)_

| | 파일 | 함수 | 줄 |
|---|---|---|---|
| ① | `scripts/aiplus_test4_latency.py` | main → login | L131–132 → L45–54 |
| ② | `scripts/aiplus_test4_latency.py` | main (1건씩 순차 요청) | L142–146 |
| ③ | `scripts/aiplus_test4_latency.py` | ask (스트리밍 요청) | L66–79 |
| ④ | `app/routes/query.py` | rag_query_stream (서버 API) | L203–220 |
| ⑤ | `app/services/rag_service.py` | _query_stream_from_graph (운영 그래프 실행) | L460–463 · L490 |
| ⑥ | `app/services/rag_service.py` | _query_stream_from_graph (토큰·인용·기록·완료) | L511–514 · L529–546 |

**설명**

- ① 시험 계정으로 로그인해 인증 토큰을 받습니다. 계정 ID·비밀번호는 환경변수(`AIPLUS_USER_ID`, `AIPLUS_PASSWORD`)에서만 읽어 명령 인자나 결과 파일에 남지 않습니다.
- ② 시험 질의를 **한 건씩 순서대로** 보냅니다. 앞 질의의 답변이 끝나야 다음 질의를 보내므로 동시 요청이 없습니다.
- ③ **챗봇 화면과 같은 스트리밍 질의 API** `POST /api/query/stream`에 질의문과 컬렉션을 보내고, 서버가 보내는 이벤트(`data:` 줄)를 차례로 읽습니다.
- ④ 서버 API입니다. 사용자·컬렉션 권한을 확인하고 RAG 스트리밍 응답을 시작합니다.
- ⑤ 운영 챗봇과 같은 RAG 그래프를 실행합니다. 그래프 안에서 **입력 검증 → 질의 분석·재작성 → 하이브리드 검색 → 재랭킹 → 답변 생성 → 인용 정리**가 차례로 이뤄집니다.
- ⑥ 답변 글자가 생성될 때마다 `token` 이벤트를 보내고, 끝나면 인용(`citations`)을 보낸 뒤 대화 기록·질의 로그를 저장하고 마지막으로 `done` 이벤트를 보냅니다.

🗣 **요약** “시험 질의를 1건씩 순서대로 챗봇 화면과 같은 API에 보내, 운영 챗봇과 같은 검색·재랭킹·답변 생성을 실행합니다.”

#### 3) 질의별 답변 생성 요청을 시작하는 시점부터 문서 검색, 재랭킹 및 최종 답변 생성이 완료되는 시점까지의 소요 시간을 측정하는 코드
_스크립트 위치: `aiplus_test4_latency.py` ask() (L57)_

| | 파일 | 함수 | 줄 |
|---|---|---|---|
| ① | `scripts/aiplus_test4_latency.py` | ask (시작 시점) | L61–64 |
| ② | `scripts/aiplus_test4_latency.py` | ask (참고: 첫 토큰 시점) | L80–83 |
| ③ | `scripts/aiplus_test4_latency.py` | ask (최종 완료 시점) | L91–93 |
| ④ | `scripts/aiplus_test4_latency.py` | ask (오류·끊김) | L88–90 · L94–98 |

**설명**

- ① 요청을 보내기 **직전에 시작 시각**을 기록합니다. `time.perf_counter()`는 시스템 시계가 바뀌어도 영향을 받지 않는 시간 측정용 시계입니다. 경과 시간은 (지금 − 시작) × 1000으로 ms 단위입니다.
- ② (참고) 첫 번째 답변 글자(`token` 이벤트)를 받은 시점까지를 **첫 토큰 시간**으로 기록합니다.
- ③ 서버가 검색·재랭킹·답변 생성·인용 정리까지 모두 마치고 보낸 `done` 이벤트를 받으면, 그 시점까지를 **최종 답변 완료 시간(반환 시간)**으로 기록합니다.
- ④ 오류 이벤트를 받거나, `done` 없이 연결이 끊기거나, 제한 시간(`--timeout`, 기본 120초)을 넘기면 그 시점까지 걸린 시간을 기록하고 상태를 오류로 둡니다.

🗣 **요약** “요청 직전부터 완료 신호(done)를 받을 때까지의 시간을 ms로 잽니다. 시험 PC에서 재므로 네트워크 전송 시간도 포함됩니다.”

#### 4) 질의별 답변 생성 반환 시간을 저장하는 코드
_스크립트 위치: `aiplus_test4_latency.py` # 2~4. (L142)_

| | 파일 | 함수 | 줄 |
|---|---|---|---|
| ① | `scripts/aiplus_test4_latency.py` | main (질의별 결과 모으기) | L147–152 |
| ② | `scripts/aiplus_test4_latency.py → scripts/aiplus_common.py` | write_csv | L162–165 → L116–122 |

**설명**

- ① 질의마다 측정 결과(첫 토큰 시간, 최종 답변 완료 시간, 상태, 생성 답변, 인용 수)를 목록에 모읍니다.
- ② 질의별 결과를 `test4_latency_items.csv`로 저장합니다. Excel에서 바로 열리도록 UTF-8(BOM)로 씁니다.

🗣 **요약** “질의마다 잰 첫 토큰 시간과 최종 답변 완료 시간을 생성 답변과 함께 질의별 CSV로 저장합니다.”

#### 5) 전체 시험 데이터의 반환 시간을 평균하여 답변 생성 평균 반환 시간을 산출하는 코드
_스크립트 위치: `aiplus_test4_latency.py` # 5. (L156)_

| | 파일 | 함수 | 줄 |
|---|---|---|---|
| ① | `scripts/aiplus_test4_latency.py` | main (전체 질의의 반환 시간) | L156–157 |
| ② | `scripts/aiplus_test4_latency.py` | stats (평균·분위수) | L102–113 |
| ③ | `scripts/aiplus_test4_latency.py` | main (참고: 첫 토큰 평균) | L158–159 |
| ④ | `scripts/aiplus_test4_latency.py` | main (판정·저장·출력) | L42 · L166–167 · L179–183 · L184–186 |

**설명**

- ① **전체 시험 질의**의 최종 답변 완료 시간을 모읍니다. 분모는 전체 시험 데이터 수이고, 오류 질의도 오류까지 걸린 시간으로 포함합니다.
- ② 평균(**합계 ÷ 건수**)과 최소·p50·p90·p95·최대를 구합니다. 예: 120건 합계 600,000ms → 600,000 ÷ 120 = 5,000ms(5초).
- ③ (참고) 첫 토큰을 받은 질의만 모아 첫 토큰 평균도 함께 구합니다.
- ④ 평균을 목표(`TARGET_MS = 5000`, 5초)와 비교해 만족 여부를 정하고, 요약(`test4_latency_summary.json`)을 저장한 뒤 화면에 출력합니다.

🗣 **요약** “전체 시험 질의의 최종 답변 완료 시간을 더해 질의 수로 나눈 값이 답변 생성 평균 반환 시간입니다.”

### 실행 및 결과 확인

```bat
REM 시험 PC · Windows 명령 프롬프트 (aiplus_test4_latency.py, aiplus_common.py를 같은 폴더에 둔다)
pip install httpx openpyxl
set AIPLUS_USER_ID=<시험 계정 ID>
set AIPLUS_PASSWORD=<비밀번호>
python aiplus_test4_latency.py --base-url <We.RAG 주소> --file aiplus_testset.xlsx ^
    --collection-map "산업안전보건법=chatbot_산업안전보건법,중대재해처벌법=chatbot_중대재해처벌법" ^
    --warmup-query "안전보건관리책임자의 업무는 무엇인가요" --out .\aiplus_result
```

```powershell
# PowerShell이면 환경변수만 이렇게 지정
$env:AIPLUS_USER_ID = "<시험 계정 ID>"
$env:AIPLUS_PASSWORD = "<비밀번호>"
```

🖥 화면 마지막 줄의 **답변 생성 평균 반환 시간(최종 완료)**과 만족/불만족, 참고로 첫 토큰 평균 → `test4_latency_items.csv`에서 질의별 시간·생성 답변 확인. 120건 순차 실행이라 15~20분쯤 걸리므로, 도는 동안 소스 코드를 설명한다

---

## 5. 마무리 (1분)

🖥 `--out` 폴더의 질의별 CSV(Excel에서 바로 열림)와 요약 JSON(사용 모델·설정, 시작·종료 시각, 오류 건수, 만족 여부)
🗣 “세 지표 모두 질의별 결과와 요약이 파일로 남아, 같은 명령으로 다시 돌려 결과를 재현할 수 있습니다.”

## 예상 질문 대응

| 질문 | 답변 |
|---|---|
| 스크립트는 운영 챗봇과 같은 코드인가요? | 검색과 재랭킹은 운영 챗봇 그래프의 `retrieve`·`rerank` 노드를 그대로 호출합니다(`aiplus_search.py` L106·L124). 설정도 운영과 같은 `default_graph_dependencies()`를 씁니다. 다른 점은 시험 1·2에서 LLM 질의 재작성을 하지 않는 것 하나입니다(합의서 “시험 데이터를 입력하여 의미 검색과 BM25 검색”). |
| Recall@10인데 왜 `hit_at_k`인가요? | 합의서 정의가 “상위 10개에 정답 근거 청크가 1개 이상 포함된 질의 비율”이기 때문입니다. 질의마다 포함되면 1, 아니면 0입니다. |
| 같은 청크가 여러 번 나오면? | 중복을 제거한 순위로 계산합니다(`retrieval_metrics.py` `_dedup_preserve_order` L15, 시험 1 `top_k_chunk_ids` L30). 재정렬 전에는 본문이 같은 청크도 하나로 합칩니다(`graphs/utils.py` `dedup_chunks_by_text` L25). |
| 오류 난 질의는 어떻게 세나요? | 시험 1·2는 0점으로 세고 분모는 전체 질의 수입니다(시험 1 L79, 시험 2 L76). 시험 4는 오류까지 걸린 시간을 그대로 평균에 넣습니다(L157). 오류 건수는 화면과 요약 JSON에 따로 표시됩니다. |
| Reranker가 장애일 때 운영처럼 대체 결과를 쓰나요? | 운영은 대체 결과로 답을 이어 가지만, 시험 2에서는 정상 재랭킹이 아니므로 오류로 처리합니다(`aiplus_search.py` L127–128). |
| 반환 시간에 네트워크 시간이 포함되나요? | 포함됩니다. 시험 PC에서 요청을 보내기 직전부터 완료 신호(`done`)를 받을 때까지를 재므로, 사용자가 화면에서 체감하는 시간과 같은 구간입니다. |
| 첫 질의가 느리게 나오지 않나요? | `--warmup-query`로 시험 데이터가 아닌 질의를 먼저 보내 연결·모델을 깨운 뒤 측정합니다. 워밍업 결과는 평균에서 뺍니다(L137–140). |
| 모델이나 DB에 질의마다 새로 연결하나요? | 아닙니다. 공용 컨테이너(`core/container.py`)가 처음 한 번 만들고 재사용합니다. |
