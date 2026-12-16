"""
중앙 설정 모듈 (pydantic-settings 기반).

# 2026.04.21(sooyeon.choi) 수정 - .env 단일 소스 관리 방식으로 전환
# 2026.12.16(sooyeon.choi) 수정 - 설정값 정비
#   설정을 세 종류로 나눈다.
#     ① 환경별 설정   : .env 로 주는 값(주소·키·모델명·경로). 기본값이 없으면 필수
#     ② 운영 조정값   : .env 로 바꿀 수 있는 선택 값(기본값 있음)
#   2026.12.17(sooyeon.choi) 수정 - 결정 대기였던 가드레일·검색·일반 엑셀 값은 dev 검증값으로 ③에 고정(D-31 보완)
#     ③ 내부 기본값   : internal(...) 로 선언. .env·환경 변수로 바꿀 수 없다(코드의 단일 기본값)
#   우선순위: 관리자 화면 런타임 설정(tb_app_settings, runtime_settings.py)
#            > 프로세스 환경 변수 > .env(../.env → .env) > 필드 기본값
#   런타임 설정은 허용 키(검색 튜닝값)만 바꾼다. 이 키들은 ③ 내부 기본값이라 .env 로는 바꿀 수 없다
#   내부 기본값·삭제한 키가 환경 변수나 .env 에 남아 있으면 기동 시 키 이름만 경고한다(find_ignored_env_keys).
"""

import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Optional

from dotenv import dotenv_values
from pydantic import Field, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

# 2026.12.16(sooyeon.choi) 추가 - 로거는 Settings 초기화 전에 동작하므로 로그 관련 값은 모듈 상수로 둔다
#   LOG_PATH·LOG_LEVEL 은 환경 변수로만 읽는다(app/utils/log/log.py, Settings 필드 아님). 보관 일수는 내부 고정값
LOG_PATH = os.getenv("LOG_PATH", "./instance/log")
LOG_RETENTION_DAYS = 30
LOG_ERROR_RETENTION_DAYS = 90

# 2026.12.16(sooyeon.choi) 추가 - 삭제한 설정 키(남아 있으면 경고만 하고 무시)
REMOVED_ENV_KEYS = frozenset({
    "vllm_tp_size",              # 읽는 곳 없음(vLLM 서버 기동 값)
    "top_k_results",             # 읽는 곳 없음(단계별 candidate/reranker/context_top_k로 대체)
    "hf_cache_dir",              # 읽는 곳 없음(compose 볼륨 변수로만 사용)
    "hf_token",                  # 읽는 곳 없음
    "chunk_output_dir",          # 원본 보관 폴더 기준으로 계산(storage_paths.py)
    "ingest_queue_dir",          # 원본 보관 폴더 기준으로 계산(storage_paths.py)
    "log_retention_days",        # 내부 상수 LOG_RETENTION_DAYS
    "log_error_retention_days",  # 내부 상수 LOG_ERROR_RETENTION_DAYS
    "max_prompt_tokens",         # 코드에 없는 이전 키
    "ollama_api_url",            # 코드에 없는 이전 키
    "ollama_model_name",         # 코드에 없는 이전 키
    "vllm_gpu_memory_utilization",  # 코드에 없는 이전 키(vLLM 서버 기동 값)
    # 2026.12.16(sooyeon.choi) 추가 - 엑셀 처리 경로 정리(docling 스프레드시트 경로·파서 resource 전달·분석 API 삭제)
    "excel_parse_mode",          # 엑셀은 항상 excel_ingest(서식 파일·.xls 포함)
    "excel_image_link_all",      # 사진은 항상 셀 위치 기준으로 연결
    "backend_callback_url",      # 파서 resource push 회신 주소
    "resource_internal_api_key", # 파서 resource 업로드·분석 등록 내부 API 키
    "resource_max_upload_bytes", # 파서 resource 업로드 크기 상한
    "resource_staging_ttl_hours",  # 파서 staging 보관 시간
    "resource_delivery",         # 파서 resource 전달 방식(로더는 pull 고정)
})

_INTERNAL_SCOPE = {"scope": "internal"}


def internal(default: Any, **kwargs: Any) -> Any:
    """내부 기본값 필드. .env·환경 변수 값을 읽지 않는다(생성자 인자와 런타임 설정은 허용)."""
    return Field(default=default, json_schema_extra=_INTERNAL_SCOPE, **kwargs)


class ConfigurationError(ValueError):
    """필수 설정 누락·잘못된 값. 메시지에는 키 이름과 사유만 담는다(값은 담지 않음)."""


class _ExternalOnlySource(PydanticBaseSettingsSource):
    """환경 변수·.env 소스에서 내부 기본값 필드를 걸러내는 래퍼."""

    def __init__(self, inner: PydanticBaseSettingsSource) -> None:
        super().__init__(inner.settings_cls)
        self._inner = inner

    def _set_current_state(self, state: dict[str, Any]) -> None:
        super()._set_current_state(state)
        self._inner._set_current_state(state)

    def _set_settings_sources_data(self, states: dict[str, dict[str, Any]]) -> None:
        super()._set_settings_sources_data(states)
        self._inner._set_settings_sources_data(states)

    def get_field_value(self, field, field_name):
        return self._inner.get_field_value(field, field_name)

    def __call__(self) -> dict[str, Any]:
        internal_fields = internal_field_names(self.settings_cls)
        return {key: value for key, value in self._inner().items() if key not in internal_fields}


class Settings(BaseSettings):
    """애플리케이션 전체 설정. 분류는 모듈 머리말 참고."""

    # ═════════════════════════════════════════════════════
    # ① 환경별 설정 (.env, 기본값 없으면 필수)
    # ═════════════════════════════════════════════════════

    # ── vLLM LLM 서빙 ───────────────────────────────────
    vllm_api_url: str
    vllm_model_name: str
    vllm_api_key: str
    vllm_max_tokens: int = Field(gt=0)
    vllm_temperature: float = Field(ge=0.0)
    vllm_max_model_len: int = Field(gt=0)

    # R5-1 / F-4-05: 사내 ASR 주소가 없으면 STT 비활성화(503).
    voice_asr_api_url: Optional[str] = None
    voice_asr_api_key: Optional[str] = None
    voice_asr_model_name: str = "Qwen/Qwen3-ASR-1.7B"

    # ── vLLM Embedding 서빙 ──────────────────────────────
    embedding_api_url: str
    embedding_api_key: str = "EMPTY"
    embedding_model_name: str
    embedding_dim: int = Field(gt=0)
    embedding_max_model_len: int = Field(gt=0)

    # ── Reranker (vLLM score API) ─────────────────────────
    enable_reranking: bool
    reranker_api_url: str
    reranker_api_key: str
    reranker_model_name: str
    # 2026.11.19(sooyeon.choi) 수정 - 리랭커 입력 형식 선택(리랭커 모델과 짝이라 .env 에 둔다)
    #   plain: 질의·문서 텍스트를 그대로 /v1/score에 보낸다
    #   qwen3: Qwen3-Reranker 공식 지시문 형식(system 판정 지시 + <Instruct>/<Query>/<Document> + assistant 접미)
    #   형식을 바꾸면 점수 분포가 달라지므로 relevance_threshold를 평가셋 기준으로 다시 맞춘다
    # 2026.12.16(sooyeon.choi) 수정 - 기본값 plain → qwen3(dev·운영 값)
    reranker_prompt_format: Literal["plain", "qwen3"] = "qwen3"

    # ── Docling 파싱 서버 ───────────────────────────────
    docling_parser_host: str
    docling_api_key: str = ""               # 선택적 (없으면 빈 문자열)

    # ── Qdrant ──────────────────────────────────────────
    qdrant_host: str
    qdrant_port: int = Field(gt=0)

    # ── 보안 ────────────────────────────────────────────
    jwt_secret_key: str
    cors_origins: str

    # ── 파일 저장 경로 ───────────────────────────────────
    # 원본 업로드 파일 영구 보관 경로 (연/월 하위 폴더 자동 생성). 청크·적재 대기 폴더는 상위 폴더 기준(storage_paths.py)
    uploaded_files_base_dir: str = "instance/data"
    # 2026.05.22(sooyeon.choi) 추가 - Docling 파싱 결과 마크다운 저장 경로 (빈 문자열이면 저장 안 함)
    md_save_dir: str = "instance/parsed_md"
    # 2026.10.28(woojin.jung) 수정 - 실행 위치와 무관하게 백엔드 instance를 기본 작업 경로로 사용
    sheet_preview_work_root: str = "instance/sheet_preview"
    # 2026.08.27(sooyeon.choi) 추가 - excel resource 영구 저장/내부 업로드 설정
    resource_storage_root: str = "instance/xl_res"

    # ── 흐름도 VLM 서버 (D-24) ───────────────────────────
    # 2026.11.26(sooyeon.choi) 추가 - VLM 서버(OpenAI 호환 vLLM). 비어 있으면 VLM 단계를 건너뛴다(skipped:vlm_unconfigured)
    vlm_api_url: str = ""
    vlm_api_key: str = ""
    vlm_model_name: str = ""

    # ── 평가 ────────────────────────────────────────────
    # 2026.11.18(sooyeon.choi) 추가 - 데이터셋 생성에 쓸 추가 vLLM 모델("모델명=주소" 쉼표 구분).
    #   비우면 챗봇 기본 LLM(VLLM_API_URL·VLLM_MODEL_NAME)만 선택 가능. 인증 키는 VLLM_API_KEY 공용
    eval_gen_vllm_models: str = ""
    openai_api_key: Optional[str] = None
    # 2026.12.07(sooyeon.choi) 수정 - 챗봇 LLM(VLLM_MODEL_NAME)과 같은 모델의 tokenizer.json 경로.
    #   비우면 생성 단계 한자 차단 없이 프롬프트·사후 검사만
    answer_cjk_tokenizer_path: str = ""

    # ═════════════════════════════════════════════════════
    # ② 운영 조정값 (.env 로 바꿀 수 있음, 기본값 = 운영 검증값)
    # ═════════════════════════════════════════════════════

    # ── 서버 처리 용량 (서버 성능에 따라 조정) ───────────
    embedding_batch_size: int = Field(default=32, gt=0)
    embedding_timeout: float = Field(default=60.0, gt=0)
    voice_asr_timeout: float = Field(default=30.0, gt=0)
    voice_max_upload_bytes: int = Field(default=10 * 1024 * 1024, gt=0)
    jwt_expiration_minutes: int = Field(default=1440, gt=0)   # 로그인 토큰 만료 시간(분)

    # ── 청킹 (바꾸면 문서 재적재 필요) ───────────────────
    max_chunk_size: int = Field(gt=0)
    chunk_overlap: int = Field(ge=0)
    # ── 시맨틱 보강 (LLM enrichment) ────────────────────
    enable_semantic_enrichment: bool

    # 진단 로그(검색 단계별 후보·점수). 운영 장애 분석 때만 켠다
    rag_diagnostic_log: bool = False

    # ═════════════════════════════════════════════════════
    # ③ 내부 기본값 (.env 로 바꿀 수 없음)
    #    2026.12.16(sooyeon.choi) 수정 - 외부 노출 제거. 운영 .env 가 덮던 값은 운영 값을 기본값으로 올림(표시 ※)
    # ═════════════════════════════════════════════════════

    # ── 애플리케이션 ─────────────────────────────────────
    app_name: str = internal("Advanced RAG Framework API")
    debug: bool = internal(False)

    # ── 외부 서버 호출 ───────────────────────────────────
    vllm_timeout: float = internal(120.0, gt=0)            # LLM 요청 타임아웃(초)
    embedding_instruct_template: str = internal(
        "Instruct: Given a web search query, retrieve relevant passages "
        "that answer the query\nQuery: {query}"
    )
    # 2026.07.16(sooyeon.choi) 추가 - vLLM 서버측 토큰 truncation
    #   -1: 모델 최대 길이로 서버가 잘라냄 / 0: 파라미터 미전송 / >0: 지정 토큰 수
    embedding_truncate_prompt_tokens: int = internal(-1)
    reranker_timeout: float = internal(30.0, gt=0)
    # 2026.07.07(sooyeon.choi) 수정 - vLLM score 입력 truncation과 장애 시 후보 상한 명시
    reranker_truncate_prompt_tokens: int = internal(-1)
    reranker_degraded_top_k: int = internal(3, gt=0)
    reranker_instruction: str = internal(
        "Given a question about Korean occupational safety and health laws, "
        "judge whether the document contains the law article or passage that answers the question"
    )
    retrieve_timeout: float = internal(90.0, gt=0)         # retrieve 노드 전체 타임아웃 (임베딩 + Qdrant 검색 합산)
    docling_connect_timeout: int = internal(10, gt=0)      # Docling 서버 TCP 연결 타임아웃 (초)
    docling_read_timeout: int = internal(1200, gt=0)       # Docling 파일 업로드·결과 조회 타임아웃 (초)
    docling_max_wait_seconds: int = internal(1200, gt=0)   # Docling Job 폴링 총 대기 상한 (초)

    # ── 구성 요소 선택 (구현이 하나뿐이거나 운영에서 쓰지 않는 선택지) ──
    # 2026.04.20(sooyeon.choi) 옵션 추가 - none: 미사용 / bm42: fastembed 로컬 / splade: 외부 SPLADE 서버
    sparse_encoder_type: Literal["none", "bm42", "splade"] = internal("none")
    bm42_model_name: str = internal("Qdrant/bm42-all-minilm-l6-v2-attentions")
    splade_api_url: str = internal("http://splade-server:8000")
    splade_model_name: str = internal("naver/splade-cocondenser-ensembledistil")
    # 2026.06.29(sooyeon.choi) 추가 - 기본 검색은 Dense+Kiwi BM25, BM42는 프로필로 선택
    retrieval_profile: Literal["dense_kiwi", "dense_bm42", "dense_kiwi_bm42"] = internal("dense_kiwi")
    # 2026.07.07(sooyeon.choi) 수정 - Qdrant 서버 측 Dense+Kiwi BM25 hybrid 검색 전환
    retrieval_engine: Literal["legacy", "qdrant_hybrid"] = internal("qdrant_hybrid")
    embedding_provider: str = internal("vllm")
    vector_store_provider: str = internal("qdrant")
    reranker_provider: str = internal("vllm")

    # ── Qdrant 정합성 ───────────────────────────────────
    # 2026.12.01(sooyeon.choi) 추가 - 대화 주제 생성 시 같은 이름 컬렉션이 데이터와 함께 남아 있으면 생성 거부
    qdrant_reject_leftover_collection: bool = internal(True)
    # 2026.12.01(sooyeon.choi) 추가 - 기동 시 DB와 Qdrant를 비교해 미등록 데이터 건수만 경고 로그(읽기만)
    qdrant_startup_consistency_check: bool = internal(True)

    # ── 검색·컨텍스트 한도 ───────────────────────────────
    max_query_top_k: int = internal(20, gt=0)              # 요청 top_k 상한
    # 2026.07.08(sooyeon.choi) 수정 - 단일 문서의 유사 청크가 컨텍스트를 독점하지 않도록 제한
    context_max_chunks_per_document: int = internal(2, gt=0)
    max_citation_results: int = internal(5, gt=0)          # 최대 인용 결과 수
    max_collections: int = internal(10, gt=0)              # 사용자당 최대 컬렉션 수
    max_context_chars: int = internal(32000, gt=0)         # assemble_context 최대 문자 수 (한국어 ~16,000 토큰)
    query_min_length: int = internal(2, gt=0)              # 질의 최소 문자 수
    query_max_length: int = internal(2000, gt=0)           # 질의 최대 문자 수
    bm25_avg_len: float = internal(128.0, gt=0)
    kiwi_bm25_vector_name: str = internal("kiwi_bm25")
    dense_prefetch_k: int = internal(80, gt=0)
    sparse_prefetch_k: int = internal(80, gt=0)
    fallback_max_retries: int = internal(1, ge=0)          # fallback 최대 재시도 횟수
    # 2026.04.13(sooyeon.choi) 추가 - anonymous 사용자 기본 허용 컬렉션. 빈 리스트([])면 필터 미적용
    anonymous_default_collections: str = internal("[]")

    # ── 검색 튜닝값 (관리자 런타임 설정으로만 조정: app_settings_repository.SETTING_TYPES) ──
    #    2026.12.17(sooyeon.choi) 수정 - .env 노출 제거(D-31 보완). 기본값은 그대로, 운영 중 조정은 /api/admin/settings
    # 2026.06.29(sooyeon.choi) 추가 - retrieve→rerank→assemble_context 단계별 독립 top_k
    candidate_top_k: int = internal(40, gt=0)             # 검색 후보 수 (retrieve 단계)
    reranker_top_k: int = internal(10, gt=0)              # 재랭킹 대상 수 (rerank 단계)
    context_top_k: int = internal(6, gt=0)                # 최종 LLM 컨텍스트 포함 수 (assemble_context 단계)
    relevance_threshold: float = internal(0.25)           # rerank 후 컨텍스트 포함 최소 관련성 점수
    fallback_relevance_threshold: float = internal(0.1)   # fallback 재시도 시 완화된 관련성 점수
    # 2026.12.17(sooyeon.choi) 수정 - 기본값 60 → 20(dev 검증값을 운영에도 적용, D-31 보완)
    hybrid_rrf_k: int = internal(20, gt=0)                # Hybrid RRF 상수
    # 2026.06.29(sooyeon.choi) 추가 - 법령 문서용 BM25 빈도 포화·문서 길이 보정값
    bm25_k1: float = internal(1.2)
    bm25_b: float = internal(0.5)
    soft_boost_keyword: float = internal(0.05)
    soft_boost_tag: float = internal(0.03)
    soft_boost_document_type: float = internal(0.10)
    soft_boost_intent: float = internal(0.05)
    menu_hint_terms: list[str] = internal(["메뉴", "화면", "버튼", "탭", "페이지", "기능", "클릭", "선택"])
    narrative_hint_terms: list[str] = internal(["사고", "재해", "사례", "발생", "현장", "작업자", "피해", "원인", "경위"])

    # ── 검색 정책 (2026.12.17(sooyeon.choi) 수정 - dev 검증값을 운영에도 적용, D-31 보완) ──
    # 2026.11.10(sooyeon.choi) 수정 - 값이 토큰 정책도 고른다. v1=기존, v2=모델 코드·규격·호기 보존,
    #   v3=1음절 명사·질의 숫자/동사 어간·단위 경계(12-08). ※ 운영 v1 → v3.
    #   바뀐 환경은 scripts/rebuild_kiwi_bm25.py --apply 로 기존 포인트 BM25 벡터·버전 프로필을 다시 계산해야 한다
    kiwi_bm25_encoder_version: Literal["kiwi-bm25-v1", "kiwi-bm25-v2", "kiwi-bm25-v3"] = internal("kiwi-bm25-v3")
    # 2026.11.11(sooyeon.choi) 추가 - 질의 유형별 RRF 가중치 표. legacy=기존, sop=법령 조문 외 Dense 1.0/BM25 1.5
    query_type_profile: Literal["legacy", "sop"] = internal("legacy")
    # 2026.11.11(sooyeon.choi) 추가 - Dense 가중치 중 원문 질의 비중(0~1). None이면 원문·재작성 질의 균등. ※ 균등 → 0.5
    dense_original_query_share: Optional[float] = internal(0.5)
    # 2026.12.08(sooyeon.choi) 추가 - 추출 키워드에서 어절 끝 조사·어미 제거("브라켓을"→"브라켓")
    query_keyword_strip_particles: bool = internal(False)
    # 2026.12.08(sooyeon.choi) 추가 - 질의의 "N단계·N번째·N번 작업"과 청크 step_no가 같으면 가산(비율). 0이면 끔
    soft_boost_step_no: float = internal(0.0)
    # 2026.12.10(sooyeon.choi) 추가 - 일반 엑셀 자동 분기(D-29). ※ off → auto(SOP가 아닌 문서는 행 단위 표 청크, 재등록해야 반영)
    excel_general_mode: Literal["off", "auto"] = internal("auto")
    # 2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강(D-24 A안: VLM 안 씀)
    excel_vlm_enabled: bool = internal(False)

    # ── 질의 처리·가드레일 ───────────────────────────────
    jwt_algorithm: str = internal("HS256")
    enable_metadata_filtering: bool = internal(True)
    enable_query_preprocessing: bool = internal(True)
    # 2026.11.10(sooyeon.choi) 추가 - 질의의 "N조/N항/N호"를 "제N조" 법령 표기로 바꾸고 법령 질의로 분류
    query_law_notation_normalize: bool = internal(True)
    enable_guardrail: bool = internal(True)
    guardrail_llm_fallback: bool = internal(True)          # Rule-based 판별 불가 시 LLM 분류
    # 2026.12.09(sooyeon.choi) 추가 - 가드레일 보완 3·4단계(G-3·G-4·G-6·D-1, I-1·I-3·I-4). ※ 아래 6개 dev 값으로 켬
    #   금지어 비교 방식. legacy=부분 일치 / normalized=금지어 글자 사이 띄어쓰기 무시
    #   + 영문·숫자로 시작·끝나는 금지어는 앞뒤에 영문·숫자가 붙으면 제외("Xssd")
    guardrail_unsafe_match_mode: Literal["legacy", "normalized"] = internal("normalized")
    #   true: 금지어와 업무 키워드가 함께 있으면 규칙으로 막지 않고 LLM 분류에 맡김
    guardrail_unsafe_defer_with_business: bool = internal(True)
    #   true: guardrail_config.yaml injection_patterns(프롬프트 주입 의심)를 금지어보다 먼저 검사 → 보안 안내
    guardrail_injection_check_enabled: bool = internal(True)
    #   true: 인사 판별 전 이모지·ㅎㅎ·^^ 꼬리를 지우고, 인사말끼리만 이어진 문장도 인사로 봄
    guardrail_greeting_normalize: bool = internal(True)
    #   true: 등록 문서 모델명·검색 사전 용어가 질의에 있으면 LLM 분류 없이 통과
    guardrail_corpus_vocab_enabled: bool = internal(True)
    #   문서 어휘 캐시 유지 시간(초). 새 문서를 등록하면 이 시간 안에 반영된다
    guardrail_corpus_vocab_ttl_sec: int = internal(300, gt=0)
    #   true: weak_rag_keywords(순서·단계·모델)는 단독으로는 통과 근거가 되지 않음(LLM 분류로)
    guardrail_weak_keywords_strict: bool = internal(True)
    # 2026.12.07(sooyeon.choi) 수정 - 답변 한자·중국어 혼입 차단(app/utils/cjk_guard.py)
    answer_cjk_guard_enabled: bool = internal(True)
    # 2026.12.10(sooyeon.choi) 수정 - 답변 [n] 인용 번호 과다 완화(D-28). paragraph·정리 켬으로 확정
    citation_style: Literal["sentence", "paragraph"] = internal("paragraph")
    citation_compact_enabled: bool = internal(True)

    # ── 답변 사진 (D-23) ─────────────────────────────────
    answer_images_enabled: bool = internal(True)
    rag_max_images: int = internal(4, ge=0)                # 답변 1건에 표시할 최대 사진 수
    rag_image_candidates: int = internal(8, ge=0)          # LLM에 보여줄 사진 후보 수
    answer_image_auto_attach: bool = internal(True)        # 인용이 없을 때 Step 사진 1장 자동 첨부(llm 방식)
    # ※ llm → citation. citation: 답변이 [n]으로 인용한 출처 청크의 사진(같은 그림 1장)
    answer_image_source: Literal["llm", "citation"] = internal("citation")

    # ── 문서 버전 (D-22) ─────────────────────────────────
    document_version_replace_enabled: bool = internal(True)
    # ※ false → true. 최신본 변경 후 이전 버전 Qdrant 포인트 보존·관리자 복원 허용
    document_version_vector_retention_enabled: bool = internal(True)
    document_version_restore_enabled: bool = internal(True)
    # nested: 문서마다 중첩 조건 / doc_version: payload doc_version match any(백필 확인 후 사용)
    document_version_filter_mode: Literal["nested", "doc_version"] = internal("nested")

    # ── 엑셀 처리 ───────────────────────────────────────
    excel_md_keep_last: int = internal(5, gt=0)            # 확인용 md를 실행(job)별로 남길 개수
    excel_xls_convert_timeout: int = internal(120, gt=0)   # .xls → .xlsx 변환 제한 시간(초)
    excel_general_chunk_chars: int = internal(800, gt=0)   # 일반 표 청크 하나의 본문 글자 한도
    excel_vlm_timeout: float = internal(180.0, gt=0)
    excel_vlm_max_tokens: int = internal(4096, gt=0)
    # 2026.10.28(woojin.jung) 추가 - LibreOffice UNO 기반 단일 시트 PDF 미리보기
    sheet_preview_python: str = internal("/usr/bin/python3")
    sheet_preview_soffice: str = internal("/usr/bin/soffice")
    sheet_preview_timeout_seconds: int = internal(120, gt=0)
    sheet_preview_max_concurrency: int = internal(2, gt=0, le=4)
    sheet_preview_cache_enabled: bool = internal(True)
    sheet_preview_cache_ttl_hours: int = internal(168, gt=0)
    sheet_preview_cache_max_bytes: int = internal(1073741824, gt=0)

    # ── 흐름도 ────────────────────────────────────
    # ※ false → true. 좌표 보강 + 공정단계 이름 매칭(흐름 청크 교체·판단 청크·보강본 저장)
    flowchart_geom_enabled: bool = internal(True)
    flowchart_append_stage_flow: bool = internal(True)
    # ※ false → true. 흐름도 구역 PNG를 흐름 청크의 답변 사진으로 연결
    flowchart_image_enabled: bool = internal(True)
    flowchart_image_dpi: int = internal(150, ge=72, le=300)
    # ※ false → true. 질문에 흐름 의도가 없으면 흐름 청크를 문맥 뒤로 보냄(R3-4)
    flow_chunk_filter_enabled: bool = internal(True)
    flow_chunk_filter_mode: Literal["demote", "drop"] = internal("demote")
    flow_chunk_filter_types: str = internal("flow_overview,flow_branch")
    #   흐름 의도 낱말(쉼표 구분). 비우면 기본 목록(app/graphs/flow_intent.py DEFAULT_FLOW_INTENT_KEYWORDS)
    flow_chunk_filter_keywords: str = internal("")

    # ── 도면 ───────────────────────────────────
    # 2026.11.12(sooyeon.choi) 도면 파싱 기능 추가. ※ off → backend
    drawing_parse_mode: Literal["off", "backend"] = internal("backend")
    libredwg_bin: str = internal("dwg2dxf")
    dwg_convert_timeout_sec: int = internal(120, gt=0)
    dwg_convert_max_mem_mb: int = internal(2048, gt=0)     # 변환 프로세스 메모리 상한(Linux에서만 적용)
    drawing_max_upload_mb: int = internal(60, gt=0)        # ※ 100 → 60
    drawing_template_dir: str = internal("")               # 비우면 app/ingest/drawing/templates
    drawing_render_max_px: int = internal(4000, ge=800)    # 전체 도면 이미지 긴 변
    drawing_render_timeout_sec: int = internal(90, gt=0)
    drawing_md_keep_last: int = internal(5, gt=0)

    # ── resource 정리 ────────────────────────────────────
    # 삭제 실패 resource 재시도·이전 버전 포인트 정리 주기(main.py)
    resource_cleanup_interval_seconds: int = internal(3600, gt=0)

    # ── 평가 ────────────────────────────────────────────
    # 2026.11.17(sooyeon.choi) 수정 - Answer Correctness는 F2(문장 정렬 기반) 한 종류로 고정. 아래는 F2 계산 조건
    answer_correctness_v2_dedupe_threshold: float = internal(0.92)
    answer_correctness_v2_precision_candidate_ratio: int = internal(3)
    answer_correctness_v2_min_sentence_chars: int = internal(10)
    answer_correctness_v2_max_sentences_per_answer: int = internal(30)
    # 2026.11.17(sooyeon.choi) 추가 - 평가 전용 인용 [N] 누락 보정(LLM 재호출). 운영과 같은 답변을 평가하도록 끔
    eval_citation_repair_enabled: bool = internal(False)
    # 2026.11.18(sooyeon.choi) 추가 - 시험 대응 일괄 질의(eval-batch-query-design-v1.0.md 8장). ※ false → true
    eval_batch_query_enabled: bool = internal(True)
    eval_batch_max_rows: int = internal(500, ge=1)
    eval_batch_warmup_count: int = internal(3, ge=0)            # F-06 결과·평균에서 제외하는 사전 실행 건수
    eval_batch_retry_count: int = internal(0, ge=0)             # F-07 재시도 없음(응답시간 왜곡 방지)
    eval_batch_query_timeout_s: float = internal(120.0, gt=0)   # 질의 1건 제한 시간
    eval_batch_top_n_record: int = internal(10, ge=1)           # 재랭킹 전/후 기록 개수
    eval_batch_gold_match_threshold: float = internal(0.5, ge=0.0, le=1.0)  # F-11
    eval_batch_upload_max_mb: int = internal(10, ge=1)
    eval_batch_query_max_chars: int = internal(2000, ge=1)
    # 2026.12.04(sooyeon.choi) 추가 - 질의셋 업로드 → 평가 데이터셋
    eval_dataset_import_enabled: bool = internal(True)
    eval_import_max_rows: int = internal(500, ge=1)               # 한 파일 최대 행
    eval_import_query_max_chars: int = internal(2000, ge=1)       # 질의문 최대 길이
    eval_import_upload_max_mb: int = internal(10, ge=1)
    # 근거 내용 열이 있을 때 containment 임계값. 일괄 질의(eval_batch_gold_match_threshold)와 별도 키로 둔다
    eval_import_match_threshold: float = internal(0.6, ge=0.0, le=1.0)
    # 근거 내용 열이 없어 정답 답변·핵심 요소로 대조할 때(점수가 낮게 나오므로 낮춘 값, 상태 auto_weak)
    eval_import_match_threshold_fallback: float = internal(0.35, ge=0.0, le=1.0)
    # 행 수 x 청크 수가 이 값을 넘으면 413(동기 처리 한계)
    eval_import_sync_max_pairs: int = internal(2_000_000, ge=1)
    # 2026.12.04(sooyeon.choi) 추가 - 질의셋 자동 채움(검색으로 근거를 찾고 LLM이 정답 초안을 쓴다)
    eval_import_auto_fill_enabled: bool = internal(True)
    eval_import_auto_fill_top_k: int = internal(10, ge=1, le=50)      # 질의문으로 검색할 상위 건수
    # 2026.12.04(sooyeon.choi) 수정 - 3 → 1(recall@1 상한 1/3 문제). 후보는 match.hits에 남는다
    eval_import_auto_fill_gold_count: int = internal(1, ge=1, le=10)  # 그중 근거로 넣을 상위 건수
    eval_import_auto_fill_answer: bool = internal(True)               # 정답 답변이 빈 행을 LLM으로 채운다
    eval_import_auto_fill_concurrency: int = internal(4, ge=1, le=16)
    # 2026.11.20(sooyeon.choi) 수정 - 합본 평가 데이터셋(eval-merged-dataset-design-v1.0.md)
    eval_dataset_merge_enabled: bool = internal(True)

    # ── 통계·오류 관리 ───────────────────────────────────
    # 2026.06.16(sooyeon.choi) 추가 - 모델별 API 비용 단가 (USD per 1,000 tokens)
    model_pricing_usd: dict = internal({
        "gpt-4o-mini":  {"input": 0.00015, "output": 0.0006},
        "gpt-4.1":      {"input": 0.002,   "output": 0.008},
        "gpt-4.1-mini": {"input": 0.0004,  "output": 0.0016},
        "local":        {"input": 0.0,     "output": 0.0},
    })
    stats_dead_days: int = internal(60, gt=0)              # "미참조 경고" 판정: N일 이상 미인용
    # 2026.12.03(sooyeon.choi) 추가 - 오류 코드 자동 기록(tb_error_log). ※ false → true
    error_log_enabled: bool = internal(True)
    #   종결·반려된 오류 행 보관 일수(지나면 삭제). 처리 중인 행은 지우지 않는다
    error_log_retention_days: int = internal(365, gt=0)
    #   detail 보관 일수(지나면 비움, 요약 message는 유지). ERROR 로그 파일 보관 기간과 맞춤
    error_log_detail_retention_days: int = internal(90, gt=0)

    # 2026.11.06(sooyeon.choi) 수정 - 복원은 보존을 전제로 한다(보존 OFF + 복원 ON이면 오류, 설계 v1.1 10절)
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

    model_config = SettingsConfigDict(
        # 2026.05.04(sooyeon.choi) 추가 - .env를 프로젝트 루트로 이동함에 따라 탐색 경로 추가
        # 우선순위: 환경변수 > ../.env (프로젝트 루트, 로컬 실행 시) > .env (하위 호환)
        # Docker 컨테이너 내부에서는 env_file + environment로 주입되므로 파일 탐색 불필요
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # 2026.12.16(sooyeon.choi) 추가 - 환경 변수·.env 에서는 내부 기본값을 읽지 않는다
    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls,
        init_settings,
        env_settings,
        dotenv_settings,
        file_secret_settings,
    ):
        return (
            init_settings,
            _ExternalOnlySource(env_settings),
            _ExternalOnlySource(dotenv_settings),
            file_secret_settings,
        )


def internal_field_names(settings_cls: type[BaseSettings] = Settings) -> frozenset[str]:
    """internal(...) 로 선언한 필드 이름."""
    return frozenset(
        name
        for name, field in settings_cls.model_fields.items()
        if isinstance(field.json_schema_extra, dict) and field.json_schema_extra.get("scope") == "internal"
    )


def find_ignored_env_keys(env_files: Optional[tuple[str, ...]] = None) -> list[str]:
    """환경 변수·.env 에 남아 있지만 읽지 않는 키(내부 기본값·삭제한 키) 이름. 값은 다루지 않는다."""
    ignored = internal_field_names() | REMOVED_ENV_KEYS
    names = {key.lower() for key in os.environ}
    for env_file in env_files if env_files is not None else Settings.model_config.get("env_file") or ():
        path = Path(env_file)
        if path.is_file():
            names.update(key.lower() for key in dotenv_values(path, encoding="utf-8"))
    return sorted(name.upper() for name in names if name in ignored)


def _describe_validation_error(exc: ValidationError) -> str:
    missing = sorted({str(err["loc"][0]).upper() for err in exc.errors() if err["type"] == "missing"})
    invalid = [
        f"{str(err['loc'][0]).upper()}: {err['msg']}"
        for err in exc.errors()
        if err["type"] != "missing" and err["loc"]
    ]
    parts = []
    if missing:
        parts.append("필수 설정 누락: " + ", ".join(missing))
    if invalid:
        parts.append("잘못된 설정값: " + "; ".join(invalid))
    return " / ".join(parts) or "설정 검증 실패"


def load_settings(**overrides: Any) -> Settings:
    """설정을 만든다. 누락·잘못된 값은 키 이름만 담은 ConfigurationError로 바꿔 기동을 멈춘다."""
    try:
        return Settings(**overrides)
    except ValidationError as exc:
        raise ConfigurationError(_describe_validation_error(exc)) from None


@lru_cache()
def get_settings() -> Settings:
    """싱글턴 Settings 인스턴스를 반환합니다."""
    return load_settings()
