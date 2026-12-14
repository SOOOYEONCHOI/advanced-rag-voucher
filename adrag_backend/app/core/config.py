"""
중앙 설정 모듈 (pydantic-settings 기반).

# 2026.04.21(sooyeon.choi) 수정 - .env 단일 소스 관리 방식으로 전환
#   배포 관련 기본값 제거, 타입 선언만 유지
#   모든 설정값은 .env 에서 관리
"""

import os
from functools import lru_cache
from typing import Literal, Optional
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """애플리케이션 전체 설정. 모든 값은 .env 에서 주입."""

    # ── FastAPI ──────────────────────────────────────────
    app_name: str = "Advanced RAG Framework API"
    debug: bool = False
    log_level: str = "DEBUG"
    log_retention_days: int = Field(default=30, gt=0)
    log_error_retention_days: int = Field(default=90, gt=0)

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("log_level is invalid")
        return normalized

    # ── vLLM LLM 서빙 ───────────────────────────────────
    vllm_api_url: str
    vllm_model_name: str
    vllm_api_key: str
    vllm_max_tokens: int
    vllm_temperature: float
    vllm_max_model_len: int
    vllm_tp_size: int
    vllm_timeout: float = 120.0             # 요청 타임아웃 (코드 레벨 기본값)

    # R5-1 / F-4-05: 사내 ASR 주소가 없으면 STT 비활성화(503).
    voice_asr_api_url: Optional[str] = None
    voice_asr_api_key: Optional[str] = None
    voice_asr_model_name: str = "Qwen/Qwen3-ASR-1.7B"
    voice_asr_timeout: float = Field(default=30.0, gt=0)
    voice_max_upload_bytes: int = Field(default=10 * 1024 * 1024, gt=0)

    # ── vLLM Embedding 서빙 ──────────────────────────────
    embedding_api_url: str
    embedding_api_key: str = "EMPTY"
    embedding_model_name: str
    embedding_dim: int
    embedding_max_model_len: int
    embedding_batch_size: int = 32          # 배치 크기 (코드 레벨 기본값)
    embedding_timeout: float = 60.0         # 요청 타임아웃 (코드 레벨 기본값)
    embedding_instruct_template: str = (
        "Instruct: Given a web search query, retrieve relevant passages "
        "that answer the query\nQuery: {query}"
    )
    # 2026.07.16(sooyeon.choi) 추가 - vLLM 서버측 토큰 truncation
    #   -1: 모델 최대 길이로 서버가 안전하게 잘라냄 (reranker와 동일 규약)
    #    0: 파라미터 미전송 (truncate_prompt_tokens를 지원하지 않는 서버용)
    #   >0: 지정 토큰 수로 truncation
    embedding_truncate_prompt_tokens: int = -1

    # ── Reranker (vLLM score API) ─────────────────────────
    # 2026.04.21(sooyeon.choi) reranker api 호출 분기 처리 추가
    enable_reranking: bool
    reranker_api_url: str
    reranker_api_key: str
    reranker_model_name: str
    reranker_timeout: float = 30.0          # 요청 타임아웃 (코드 레벨 기본값)
    # 2026.07.07(sooyeon.choi) 수정 - vLLM score 입력 truncation과 장애 시 후보 상한 명시
    reranker_truncate_prompt_tokens: int = -1
    reranker_degraded_top_k: int = 3
    # 2026.11.19(sooyeon.choi) 수정 - 리랭커 입력 형식 선택
    #   plain(기본·기존 동작): 질의·문서 텍스트를 그대로 /v1/score에 보낸다
    #   qwen3: Qwen3-Reranker 공식 지시문 형식(system 판정 지시 + <Instruct>/<Query>/<Document> + assistant 접미)
    #   형식을 바꾸면 점수 분포가 달라지므로 relevance_threshold를 평가셋 기준으로 다시 맞춘다
    reranker_prompt_format: Literal["plain", "qwen3"] = "plain"
    reranker_instruction: str = (
        "Given a question about Korean occupational safety and health laws, "
        "judge whether the document contains the law article or passage that answers the question"
    )
    retrieve_timeout: float = 90.0          # retrieve 노드 전체 타임아웃 (임베딩 + Qdrant 검색 합산)

    # ── Docling 파싱 서버 ───────────────────────────────
    docling_parser_host: str
    docling_api_key: str = ""               # 선택적 (없으면 빈 문자열)
    docling_connect_timeout: int = 10       # Docling 서버 TCP 연결 타임아웃 (초)
    docling_read_timeout: int = 1200        # Docling 파일 업로드·결과 조회 타임아웃 (초)
    docling_max_wait_seconds: int = 1200    # Docling Job 폴링 총 대기 상한 (초)

    # ── Qdrant ──────────────────────────────────────────
    qdrant_host: str
    qdrant_port: int
    # 2026.12.01(sooyeon.choi) 추가 - 대화 주제 생성 시 Qdrant에 같은 이름 컬렉션이 데이터와 함께 남아 있으면 생성 거부
    #   true(기본): 거부하고 정리 도구(scripts/cleanup_qdrant_unregistered.py) 안내. 비어 있는 컬렉션은 그대로 이어 쓴다
    #   false: 기존 동작(남은 데이터를 그대로 이어 씀 → DB에 없는 문서가 검색에 섞임)
    qdrant_reject_leftover_collection: bool = True
    # 2026.12.01(sooyeon.choi) 추가 - 기동 시 DB와 Qdrant를 비교해 미등록 데이터 건수만 경고 로그(읽기만, 삭제 안 함)
    qdrant_startup_consistency_check: bool = True

    # ── Sparse Vector 인코더 ─────────────────────────────
    # 2026.04.20(sooyeon.choi) 옵션 추가
    # "none"  : sparse vector 미사용
    # "bm42"  : fastembed BM42 로컬 실행
    # "splade": 외부 SPLADE 서버 API 호출
    sparse_encoder_type: str
    bm42_model_name: str = "Qdrant/bm42-all-minilm-l6-v2-attentions"
    splade_api_url: str = "http://splade-server:8000"
    splade_model_name: str = "naver/splade-cocondenser-ensembledistil"

    #   (app.core.db_config). 이 값으로 정하던 파일 폴더는 아래 "파일 저장" 설정(UPLOADED_FILES_BASE_DIR 기준)으로 옮김

    # ── 청킹 ────────────────────────────────────────────
    max_chunk_size: int
    chunk_overlap: int
    top_k_results: int
    max_query_top_k: int = 20               # 최대 쿼리 top_k (코드 레벨 기본값)
    # 2026.06.29(sooyeon.choi) 추가 - retrieve→rerank→assemble_context 단계별 독립 top_k
    candidate_top_k: int = 40              # 검색 후보 수 (retrieve 단계)
    # 2026.07.07(sooyeon.choi) 수정 - 중복 reranker_top_k 선언을 단계별 설정 한 곳으로 통합
    reranker_top_k: int = 10               # 재랭킹 대상 수 (rerank 단계)
    context_top_k: int = 6                 # 최종 LLM 컨텍스트 포함 수 (assemble_context 단계)
    # 2026.07.08(sooyeon.choi) 수정 - 단일 문서의 유사 청크가 컨텍스트를 독점하지 않도록 제한
    context_max_chunks_per_document: int = 2
    max_citation_results: int = 5           # 최대 인용 결과 수 (코드 레벨 기본값)
    max_collections: int = 10               # 사용자당 최대 컬렉션 수 (코드 레벨 기본값)
    max_context_chars: int = 32000          # assemble_context 최대 문자 수 (한국어 ~16,000 토큰)
    query_min_length: int = 2              # 질의 최소 문자 수
    query_max_length: int = 2000           # 질의 최대 문자 수

    # ── 시맨틱 보강 (LLM enrichment) ────────────────────
    enable_semantic_enrichment: bool

    # ── HuggingFace ──────────────────────────────────────
    hf_cache_dir: str
    hf_token: Optional[str] = None          # 선택적 (없으면 None)

    # ── 보안 ────────────────────────────────────────────
    jwt_secret_key: str
    jwt_algorithm: str
    jwt_expiration_minutes: int = 1440      # 토큰 만료 시간 (코드 레벨 기본값)

    # ── 메타데이터 필터링 ────────────────────────────────
    # 2026.04.21(sooyeon.choi) 수정 - enable_metadata_reranking, cross_encoder_weight,
    #   metadata_weight, filter_hard/soft_threshold 제거 (vLLM CE score 단일 방식 단순화)
    enable_metadata_filtering: bool
    enable_query_preprocessing: bool
    # 2026.11.10(sooyeon.choi) 추가 - 질의의 "N조/N항/N호"를 "제N조" 법령 표기로 바꾸고 법령 질의로 분류할지.
    #   기본 true(기존 동작). SOP 전용 환경은 false 권장
    query_law_notation_normalize: bool = True
    # 2026.12.08(sooyeon.choi) 추가 - 추출 키워드에서 어절 끝 조사·어미 제거("브라켓을"→"브라켓", "조이는" 제외).
    #   soft boost·하이라이트·질의 유형 분류·통계에 쓰이는 키워드 품질 개선. 기본 false(기존 동작)
    query_keyword_strip_particles: bool = False
    rag_diagnostic_log: bool = False
    # 2026.06.29(sooyeon.choi) 추가 - 기본 검색은 Dense+Kiwi BM25, BM42는 프로필로 선택
    retrieval_profile: str = "dense_kiwi"
    # 2026.07.07(sooyeon.choi) 수정 - Qdrant 서버 측 Dense+Kiwi BM25 hybrid 검색 전환
    retrieval_engine: str = "qdrant_hybrid"  # "legacy" | "qdrant_hybrid"
    hybrid_rrf_k: int = 60                  # Hybrid RRF 상수 (코드 레벨 기본값)
    # 2026.11.11(sooyeon.choi) 추가 - 질의 유형별 RRF 가중치 표. legacy=기존, sop=법령 조문 외 Dense 1.0/BM25 1.5
    query_type_profile: str = "legacy"
    # 2026.11.11(sooyeon.choi) 추가 - Dense 가중치 중 원문 질의 비중(0~1). 비우면 원문·재작성 질의 균등(기존)
    dense_original_query_share: Optional[float] = None
    # 2026.06.29(sooyeon.choi) 추가 - 법령 문서용 BM25 빈도 포화·문서 길이 보정값을 환경 설정으로 분리
    bm25_k1: float = 1.2
    bm25_b: float = 0.5
    bm25_avg_len: float = 128.0
    kiwi_bm25_vector_name: str = "kiwi_bm25"
    # 2026.11.10(sooyeon.choi) 수정 - 값이 토큰 정책도 고른다. v1=기존, kiwi-bm25-v2=모델 코드·규격·호기 보존
    #   (바꾸면 scripts/rebuild_kiwi_bm25.py로 기존 포인트 BM25 벡터를 다시 계산해야 한다)
    # 2026.12.08(sooyeon.choi) 수정 - kiwi-bm25-v3 추가(1음절 명사·질의 숫자/동사 어간·단위 경계)
    kiwi_bm25_encoder_version: str = "kiwi-bm25-v3"   # kiwi-bm25-v1 | kiwi-bm25-v2 | kiwi-bm25-v3
    dense_prefetch_k: int = 80
    sparse_prefetch_k: int = 80
    # relevance_threshold: float = 0.3        # rerank 후 컨텍스트 포함 최소 관련성 점수
    relevance_threshold: float = 0.25        # rerank 후 컨텍스트 포함 최소 관련성 점수
    fallback_relevance_threshold: float = 0.1  # fallback 재시도 시 완화된 관련성 점수
    fallback_max_retries: int = 1           # fallback 최대 재시도 횟수 (코드 레벨 기본값)
    soft_boost_keyword: float = 0.05
    soft_boost_tag: float = 0.03
    soft_boost_document_type: float = 0.10
    soft_boost_intent: float = 0.05
    # 2026.12.08(sooyeon.choi) 추가 - 질의의 "N단계·N번째·N번 작업"과 청크 step_no가 같으면 가산(비율). 0이면 끔(기존 동작)
    soft_boost_step_no: float = 0.0
    menu_hint_terms: list[str] = ["메뉴", "화면", "버튼", "탭", "페이지", "기능", "클릭", "선택"]
    narrative_hint_terms: list[str] = ["사고", "재해", "사례", "발생", "현장", "작업자", "피해", "원인", "경위"]
    embedding_provider: str = "vllm"
    vector_store_provider: str = "qdrant"
    reranker_provider: str = "vllm"
    # 2026.04.13(sooyeon.choi) 추가 - anonymous 사용자 기본 허용 컬렉션
    # 빈 리스트([])면 source_collection 필터 미적용 (전체 허용)
    anonymous_default_collections: str = "[]"

    # ── 가드레일 ────────────────────────────────────────
    # False로 설정하면 모든 질의를 RAG 파이프라인으로 통과시킨다.
    enable_guardrail: bool = True
    # False로 설정하면 Rule-based 판별 불가 시 rag_query로 처리 (LLM 호출 생략).
    guardrail_llm_fallback: bool = True
    # 2026.12.09(sooyeon.choi) 추가 - 가드레일 보완 3단계(질의처리 보완 G-4·G-6, 분석 I-1·I-3·I-4). 기본값은 모두 기존 동작
    #   금지어 비교 방식. legacy(기본·기존)=부분 일치 / normalized=금지어 글자 사이 띄어쓰기 무시
    #   ("비밀 번호"·"관리자계정"도 잡음) + 영문·숫자로 시작·끝나는 금지어는 앞뒤에 영문·숫자가 붙으면 제외("Xssd")
    guardrail_unsafe_match_mode: str = "legacy"
    #   true: 금지어와 업무 키워드가 함께 있으면 규칙으로 막지 않고 LLM 분류에 맡김("HMI 비밀번호 입력 단계는?")
    #   GUARDRAIL_LLM_FALLBACK=false면 적용하지 않음(LLM 없이 통과시키지 않도록)
    guardrail_unsafe_defer_with_business: bool = False
    #   true: guardrail_config.yaml injection_patterns(프롬프트 주입 의심)를 금지어보다 먼저 검사 → 보안 안내
    guardrail_injection_check_enabled: bool = False
    #   true: 인사 판별 전 이모지·ㅎㅎ·^^ 꼬리를 지우고, 인사말끼리만 이어진 문장("감사합니다 안녕하세요")도 인사로 봄
    guardrail_greeting_normalize: bool = False
    # 2026.12.09(sooyeon.choi) 추가 - 가드레일 보완 4단계(G-3·D-1). 기본값은 기존 동작
    #   true: 등록 문서 모델명(tb_documents.product_model)·검색 사전 용어가 질의에 있으면 LLM 분류 없이 통과
    guardrail_corpus_vocab_enabled: bool = False
    #   문서 어휘 캐시 유지 시간(초). 새 문서를 등록하면 이 시간 안에 반영된다
    guardrail_corpus_vocab_ttl_sec: int = 300
    #   true: guardrail_config.yaml weak_rag_keywords(순서·단계·모델)는 단독으로는 통과 근거가 되지 않음(LLM 분류로)
    guardrail_weak_keywords_strict: bool = False
    # 2026.12.07(sooyeon.choi) 수정 - 답변 한자·중국어 혼입 차단(app/utils/cjk_guard.py)
    #   true(기본): 프롬프트에 한자 금지 규칙 추가 + 원문(컨텍스트·질문)에 없는 한자를 경고 로그로 기록
    #         + answer_cjk_tokenizer_path가 있으면 로컬 vLLM 요청에 한자 토큰 logit_bias(-100)
    #   false: 기존 동작(프롬프트·생성 요청·사후 검사 모두 그대로)
    answer_cjk_guard_enabled: bool = True
    #   챗봇 LLM(VLLM_MODEL_NAME)과 같은 모델의 tokenizer.json 경로. 비우면 생성 단계 차단 없이 프롬프트·사후 검사만
    answer_cjk_tokenizer_path: str = ""
    # 2026.12.09(sooyeon.choi) 추가 - 답변 [n] 인용 번호 과다 완화(D-28)
    # 2026.12.10(sooyeon.choi) 수정 - 기본값을 paragraph·정리 켬으로 변경(운영 포함, 사용자 결정). 기존 동작은 sentence·false
    #   sentence: 기존 인용 규칙(근거 문장마다 [N], 관련 문서 모두 인용)
    #   paragraph(기본): 문단·목록 항목 끝에 한 번, 같은 번호 반복 금지, 한 자리 최대 2개, 표는 행 끝에 한 번
    citation_style: Literal["sentence", "paragraph"] = "paragraph"
    #   true: 답변 본문 [n] 정리([1][1]→[1], 같은 문단 안 같은 번호는 마지막 하나만, 묶음 안 번호 정렬)
    #         인용된 번호 종류는 그대로라 출처 카드·출처 기준 답변 사진은 바뀌지 않는다
    citation_compact_enabled: bool = True

    # ── Answer Correctness 평가 ─────────────────────────
    # 2026.11.17(sooyeon.choi) 수정 - Answer Correctness는 F2(문장 정렬 기반) 한 종류로 고정.
    #   answer_correctness_primary·fallback_chain·judge_* 설정 삭제. 아래 v2 값은 F2 계산 조건이다.
    answer_correctness_v2_dedupe_threshold: float = 0.92
    answer_correctness_v2_precision_candidate_ratio: int = 3
    answer_correctness_v2_min_sentence_chars: int = 10
    answer_correctness_v2_max_sentences_per_answer: int = 30
    # 2026.11.17(sooyeon.choi) 추가 - 평가 전용 인용 [N] 누락 보정(LLM 재호출). 운영과 같은 답변을 평가하도록 기본 끔
    eval_citation_repair_enabled: bool = False

    # ── 시험 대응 일괄 질의(eval-batch-query-design-v1.0.md 8장) ─────────
    # 2026.11.18(sooyeon.choi) 추가 - 질의 파일 일괄 실행·결과 CSV/xlsx. 기본 끔(끄면 API 404)
    eval_batch_query_enabled: bool = False
    eval_batch_max_rows: int = Field(default=500, ge=1)
    eval_batch_warmup_count: int = Field(default=3, ge=0)          # F-06 결과·평균에서 제외하는 사전 실행 건수
    eval_batch_retry_count: int = Field(default=0, ge=0)           # F-07 재시도 없음(응답시간 왜곡 방지)
    eval_batch_query_timeout_s: float = Field(default=120.0, gt=0)  # 질의 1건 제한 시간
    eval_batch_top_n_record: int = Field(default=10, ge=1)          # 재랭킹 전/후 기록 개수
    eval_batch_gold_match_threshold: float = Field(default=0.5, ge=0.0, le=1.0)  # F-11
    eval_batch_upload_max_mb: int = Field(default=10, ge=1)
    eval_batch_query_max_chars: int = Field(default=2000, ge=1)
    # ── 질의셋 업로드 → 평가 데이터셋 ─────
    # 2026.12.04(sooyeon.choi) 추가 - 업로드된 질의셋 파일로 평가 데이터셋 만들기
    #   끄면 API 404·화면 버튼 숨김. 기존 자동 생성 경로에는 영향 없음
    eval_dataset_import_enabled: bool = True
    eval_import_max_rows: int = Field(default=500, ge=1)               # 한 파일 최대 행
    eval_import_query_max_chars: int = Field(default=2000, ge=1)       # 질의문 최대 길이
    eval_import_upload_max_mb: int = Field(default=10, ge=1)
    # 근거 내용 열이 있을 때 containment 임계값. 일괄 질의(eval_batch_gold_match_threshold)와 별도 키로 둔다
    eval_import_match_threshold: float = Field(default=0.6, ge=0.0, le=1.0)
    # 근거 내용 열이 없어 정답 답변·핵심 요소로 대조할 때(점수가 낮게 나오므로 낮춘 값, 상태 auto_weak)
    eval_import_match_threshold_fallback: float = Field(default=0.35, ge=0.0, le=1.0)
    # 행 수 x 청크 수가 이 값을 넘으면 413(동기 처리 한계). 넘으면 백그라운드 방식으로 확장(2단계)
    eval_import_sync_max_pairs: int = Field(default=2_000_000, ge=1)
    # 2026.12.04(sooyeon.choi) 추가 - 질의셋 자동 채움(질의문만 있는 파일: 검색으로 근거를 찾고 LLM이 정답 초안을 쓴다).
    #   업로드 화면의 체크박스로 켠다. 끄면 체크박스를 숨기고 기존 '근거 표기 → 청크 ID' 방식만 쓴다
    eval_import_auto_fill_enabled: bool = True
    eval_import_auto_fill_top_k: int = Field(default=10, ge=1, le=50)      # 질의문으로 검색할 상위 건수
    # 2026.12.04(sooyeon.choi) 수정 - 3 → 1. 상위 3건을 다 넣으면 보통 2건이 진짜 근거가 아니어서
    #   Recall@k·NDCG·인용 완전성이 구조적으로 깎인다(recall@1 상한 1/3). 후보는 match.hits에 남는다
    eval_import_auto_fill_gold_count: int = Field(default=1, ge=1, le=10)  # 그중 근거로 넣을 상위 건수
    eval_import_auto_fill_answer: bool = True                              # 정답 답변이 빈 행을 LLM으로 채운다
    eval_import_auto_fill_concurrency: int = Field(default=4, ge=1, le=16)
    # 2026.11.20(sooyeon.choi) 수정 - 합본 평가 데이터셋(확정 데이터셋 여러 개 → 한 데이터셋, eval-merged-dataset-design-v1.0.md).
    #   끄면 합본 API 404·화면 버튼 숨김. 단독 데이터셋 기능에는 영향 없음
    eval_dataset_merge_enabled: bool = True
    # 2026.11.18(sooyeon.choi) 추가 - 데이터셋 생성에 쓸 추가 vLLM 모델("모델명=주소" 쉼표 구분).
    #   비우면 챗봇 기본 LLM(VLLM_API_URL·VLLM_MODEL_NAME)만 선택 가능(기존 동작). 인증 키는 VLLM_API_KEY 공용
    eval_gen_vllm_models: str = ""
    openai_api_key: Optional[str] = None

    # 2026.11.06(sooyeon.choi) 수정 - 복원은 보존을 전제로 한다(보존 OFF + 복원 ON이면 기동 실패, 설계 v1.1 10절)
    @model_validator(mode="after")
    def validate_document_version_restore(self):
        if self.document_version_restore_enabled and not self.document_version_vector_retention_enabled:
            raise ValueError(
                "DOCUMENT_VERSION_RESTORE_ENABLED=true에는 DOCUMENT_VERSION_VECTOR_RETENTION_ENABLED=true가 필요합니다."
            )
        return self

    # 2026.11.11(sooyeon.choi) 추가 - 빈 값은 미설정(균등 배분), 0~1 밖은 오류
    @field_validator("dense_original_query_share", mode="before")
    @classmethod
    def validate_dense_original_query_share(cls, value):
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        share = float(value)
        if not 0.0 <= share <= 1.0:
            raise ValueError("DENSE_ORIGINAL_QUERY_SHARE는 0~1 사이여야 합니다")
        return share

    # ── 파일 저장 ────────────────────────────────────────
    # 원본 업로드 파일 영구 보관 경로 (연/월 하위 폴더 자동 생성)
    uploaded_files_base_dir: str = "instance/data"
    #   chunk, db/ingest_jobs (예: /data/data → /data/chunk, /data/db/ingest_jobs). 계산은 app/core/storage_paths.py
    chunk_output_dir: str = ""
    ingest_queue_dir: str = ""
    # 2026.05.22(sooyeon.choi) 추가 - Docling 파싱 결과 마크다운 저장 경로 (빈 문자열이면 저장 안 함)
    md_save_dir: str = "instance/parsed_md"
    # 2026.10.16 추가 - 엑셀 전용 처리기(excel_ingest) 분기 모드
    #   docling(기본): 기존 동작 그대로 — 엑셀도 docling 파서로 처리하고 .xls는 거부
    #   backend      : xlsx·xlsm·xls를 excel_ingest로 처리(문서 유형·파서 선택 무시). .xls는 LibreOffice로 변환
    excel_parse_mode: Literal["docling", "backend"] = "backend"
    # 확인용 md를 실행(job)별로 몇 개까지 남길지 (md_save_dir/excel/{doc_key}/{job_id}/)
    excel_md_keep_last: int = Field(default=5, gt=0)
    # .xls → .xlsx LibreOffice 변환 제한 시간(초)
    excel_xls_convert_timeout: int = Field(default=120, gt=0)
    # 2026.10.28(woojin.jung) 추가 - LibreOffice UNO 기반 단일 시트 PDF 미리보기 실행 설정
    # 2026.10.28(woojin.jung) 수정 - 실행 위치와 무관하게 백엔드 instance를 기본 작업 경로로 사용
    sheet_preview_work_root: str = "instance/sheet_preview"
    sheet_preview_python: str = "/usr/bin/python3"
    sheet_preview_soffice: str = "/usr/bin/soffice"
    sheet_preview_timeout_seconds: int = Field(default=120, gt=0)
    sheet_preview_max_concurrency: int = Field(default=2, gt=0, le=4)
    # 2026.10.28(woojin.jung) 추가 - 완성된 시트 미리보기 PDF 디스크 캐시 설정
    sheet_preview_cache_enabled: bool = True
    sheet_preview_cache_ttl_hours: int = Field(default=168, gt=0)
    sheet_preview_cache_max_bytes: int = Field(default=1073741824, gt=0)
    # 2026.10.22(sooyeon.choi) 추가 - 엑셀 사진 전부 자동 연결
    #   true : 장식·양식 머리글을 뺀 모든 사진을 셀 위치 기준(Step → 행 겹침 → 가장 가까운 청크)으로 청크에 연결
    #   false: Phase 2 동작(SOP Step 사진만 연결). 이미 적재한 문서는 다시 등록해야 바뀐다
    excel_image_link_all: bool = True
    # 2026.12.10(sooyeon.choi) 추가 - 일반 엑셀 자동 분기(설계 엑셀_일반엑셀_분기_설계_v1.0.md)
    #   off(기본): 기존 동작 그대로
    #   auto     : sop·flowchart·register 시트가 없는 문서는 병합 셀 채우기·머리글 인식·행 단위 표 청크로 다시 만든다
    #              (SOP 문서는 결과가 바뀌지 않는다). 이미 적재한 문서는 다시 등록해야 바뀐다
    excel_general_mode: Literal["off", "auto"] = "off"
    #   일반 표 청크 하나의 본문 글자 한도(행 단위로 자른다)
    excel_general_chunk_chars: int = Field(default=800, gt=0)
    # 2026.11.12(sooyeon.choi) 도면 파싱 기능 추가
    #   off(기본): 기존 동작 그대로 — .dwg는 거부, .dxf는 지원하지 않는 형식
    #   backend  : .dwg·.dxf를 도면 처리기로 변환·추출·이미지 저장까지 처리한다(임베딩·검색 데이터 저장 없음)
    drawing_parse_mode: Literal["off", "backend"] = "off"
    # 2026.12.01(sooyeon.choi) 수정 - 읽는 곳 없는 dwg_converter 삭제(변환기는 libredwg_bin 하나)
    libredwg_bin: str = "dwg2dxf"
    dwg_convert_timeout_sec: int = Field(default=120, gt=0)
    dwg_convert_max_mem_mb: int = Field(default=2048, gt=0)  # 변환 프로세스 메모리 상한(Linux에서만 적용)
    drawing_max_upload_mb: int = Field(default=100, gt=0)
    drawing_template_dir: str = ""                            # 비우면 app/ingest/drawing/templates
    drawing_render_max_px: int = Field(default=4000, ge=800)  # 전체 도면 이미지 긴 변
    drawing_render_timeout_sec: int = Field(default=90, gt=0)
    drawing_md_keep_last: int = Field(default=5, gt=0)
    # 2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강(D-24, 설계 흐름도_VLM_보강_설계_v0.2.md)
    #   VLM 서버(OpenAI 호환 vLLM). 비어 있으면 VLM 단계를 건너뛴다(skipped:vlm_unconfigured)
    vlm_api_url: str = ""
    vlm_api_key: str = ""
    vlm_model_name: str = ""
    #   false(기본): 기존 동작 그대로 — 흐름도는 XML 결과만 적재
    excel_vlm_enabled: bool = False
    excel_vlm_timeout: float = Field(default=180.0, gt=0)
    excel_vlm_max_tokens: int = Field(default=4096, gt=0)
    # 2026.11.26(sooyeon.choi) 추가 - 흐름도 좌표 보강 + 공정단계 이름 매칭(A안, VLM 없이 결정적 계산)
    #   false(기본): 기존 동작 그대로. true: 흐름 청크 교체(flow_overview)·판단 청크(flow_branch) 추가·tb_flow_graphs 보강본 저장
    flowchart_geom_enabled: bool = False
    #   flowchart_geom_enabled일 때 공정단계 청크(flow_stage)에 흐름도 작업·이전/다음 작업·분기 줄을 붙인다
    flowchart_append_stage_flow: bool = True
    #   flowchart_geom_enabled일 때 흐름도를 도형 묶음 구역마다 PNG로 렌더링해 흐름 청크의 답변 사진으로 연결(구역당 약 5초, LibreOffice)
    flowchart_image_enabled: bool = False
    flowchart_image_dpi: int = Field(default=150, ge=72, le=300)
    # 2026.12.01(sooyeon.choi) 추가 - 흐름 청크 질문 의도 필터(A안, 보고서 flowchart-vlm-6.md §4 / R3-4)
    #   흐름도 보강을 켜면 판단 노드 이름이 검사 시트 이름과 같은 경우("전장 BOX 사전 검수" 등)
    #   "○○ 항목" 질문의 문맥을 흐름 청크가 차지한다. 질문에 흐름 의도가 없으면 흐름 청크를 문맥 뒤로 보낸다.
    #   false(기본): 기존 동작 그대로(정렬·문맥 구성 변화 없음)
    flow_chunk_filter_enabled: bool = False
    #   demote: 문맥 후보 맨 뒤로 보냄(권장) / drop: 문맥에서 제외
    flow_chunk_filter_mode: str = "demote"
    #   대상 청크 종류(payload content_type). flow_stage는 기존 공정단계 청크라 기본 대상이 아니다
    flow_chunk_filter_types: str = "flow_overview,flow_branch"
    #   흐름 의도 낱말(쉼표 구분). 비우면 기본 목록(app/graphs/flow_intent.py DEFAULT_FLOW_INTENT_KEYWORDS)
    flow_chunk_filter_keywords: str = ""
    # 2026.10.19 추가 - 문서 목록 [최신본 변경]
    document_version_replace_enabled: bool = True
    # 2026.11.06(sooyeon.choi) 수정 - 이전 버전 복원(UI-12, R1-5, D-22). 기본값은 기존 동작 그대로(둘 다 false)
    #   보존: 최신본 변경 후 이전 정상 버전의 Qdrant 포인트를 지우지 않는다(정리 경로 중단). 한번 보존한 데이터는 꺼도 자동 삭제하지 않음
    #   복원: 버전 이력에서 이전 버전 복원 신규 접수 허용(관리자 전용). 보존이 꺼져 있으면 기동 오류
    document_version_vector_retention_enabled: bool = False
    document_version_restore_enabled: bool = False
    # 2026.11.06(sooyeon.choi) 추가 - 검색의 비활성 버전 제외 조건 방식(설계 v1.1 7.3 C안)
    #   nested(기본·기존): 문서마다 중첩 조건 / doc_version: payload doc_version에 대한 match any 조건 1개.
    #   doc_version은 scripts/backfill_doc_version_payload.py로 기존 포인트를 채우고 미기록 0건을 확인한 뒤에 켠다
    document_version_filter_mode: Literal["nested", "doc_version"] = "nested"
    # 2026.10.19 추가 - 사진 답변·출처 패널·이미지 뷰어
    #   false면 사진 후보를 프롬프트에 넣지 않고 응답 images도 비운다(기존 답변 흐름 그대로).
    #   사진이 연결된 엑셀 문서가 근거일 때만 프롬프트가 바뀐다(그 외 문서는 후보 0건 → 기존과 같음).
    answer_images_enabled: bool = True
    rag_max_images: int = Field(default=4, ge=0)          # 답변 1건에 표시할 최대 사진 수(RAG_MAX_IMAGES)
    rag_image_candidates: int = Field(default=8, ge=0)    # LLM에 보여줄 사진 후보 수
    answer_image_auto_attach: bool = True                 # 인용이 없을 때 Step 사진 1장 자동 첨부
    # 2026.11.06(sooyeon.choi) 추가 - 답변 사진 선택 기준(ANSWER_IMAGE_SOURCE)
    #   llm(기본·기존): LLM이 [IMG:ref]로 인용한 사진 + 자동 첨부
    #   citation: 답변이 [n]으로 인용한 출처 청크의 resource_ids 사진(같은 그림 1장, 최대 rag_max_images장). 자동 첨부 안 함
    answer_image_source: Literal["llm", "citation"] = "llm"
    # 2026.08.27(sooyeon.choi) 추가 - excel resource 영구 저장/내부 업로드 설정
    resource_storage_root: str = "instance/xl_res"
    resource_internal_api_key: str = ""
    resource_max_upload_bytes: int = 50 * 1024 * 1024
    resource_staging_ttl_hours: int = Field(default=24, gt=0)
    resource_cleanup_interval_seconds: int = Field(default=3600, gt=0)
    # 2026.08.28(sooyeon.choi) 추가 - resource 전달 방식 (pull | push)
    resource_delivery: str = "pull"

    # ── CORS ────────────────────────────────────────────
    cors_origins: str

    # ── SCR-006 통계 ─────────────────────────────────────
    # 2026.06.16(sooyeon.choi) 추가 - 모델별 API 비용 단가 (USD per 1,000 tokens)
    model_pricing_usd: dict = {
        "gpt-4o-mini":  {"input": 0.00015, "output": 0.0006},
        "gpt-4.1":      {"input": 0.002,   "output": 0.008},
        "gpt-4.1-mini": {"input": 0.0004,  "output": 0.0016},
        "local":        {"input": 0.0,     "output": 0.0},
    }

    stats_dead_days: int = 60    # "미참조 경고" 판정: N일 이상 미인용

    # ── 오류 관리(오류 정제 로그) ─────────────────────────────
    # 2026.12.03(sooyeon.choi) 추가 - 오류 코드 7종 자동 기록(tb_error_log)
    #   false(기본): 아무것도 기록하지 않는다(기존 동작 그대로)
    error_log_enabled: bool = False
    #   종결·반려된 오류 행 보관 일수(지나면 삭제). 처리 중인 행은 지우지 않는다
    error_log_retention_days: int = Field(default=365, gt=0)
    #   detail(실패 단계·대표 log_id 등) 보관 일수(지나면 비움, 요약 message는 유지). ERROR 로그 파일 보관 기간과 맞춤
    error_log_detail_retention_days: int = Field(default=90, gt=0)

    model_config = SettingsConfigDict(
        # 2026.05.04(sooyeon.choi) 추가 - .env를 프로젝트 루트로 이동함에 따라 탐색 경로 추가
        # 우선순위: 환경변수 > ../.env (프로젝트 루트, 로컬 실행 시) > .env (하위 호환)
        # Docker 컨테이너 내부에서는 env_file + environment로 주입되므로 파일 탐색 불필요
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache()
def get_settings() -> Settings:
    """싱글턴 Settings 인스턴스를 반환합니다."""
    return Settings()


# 로거용 로그 저장 경로 — pydantic Settings 초기화 이전에도 사용 가능한 단순 상수
LOG_PATH = os.getenv("LOG_PATH", "./instance/log")
