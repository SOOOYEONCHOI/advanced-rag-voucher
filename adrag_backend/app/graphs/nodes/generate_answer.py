"""
LLM 답변 생성 노드.

build_rag_messages()로 메시지를 구성하고, LLMService.chat()으로 답변을 생성한다.
Qwen3의 <think> 태그는 LLMService.strip_thinking()으로 분리한다.
LLM 호출 실패 시 error 필드를 설정하여 fallback_handler로 분기시킨다.
"""

import asyncio
import time

from langchain_core.callbacks.manager import adispatch_custom_event

from app.core.config import get_settings
from app.core.user_messages import (
    UserMessageType,
    get_user_message,
    is_no_context_answer,
)
from app.graphs.dependencies import GraphDependencies
# 2026.07.16(sooyeon.choi) 수정 - 프로바이더 문자열 분기를 레지스트리로 이동 (3단계)
#   신규 LLM(Gemini/Claude 등)은 registry 등록만으로 이 노드 수정 없이 편입된다.
from app.core.registry import resolve_llm_from_state
from app.graphs.nodes.collect_answer_images import context_with_images
from app.graphs.state import PipelineState
from app.graphs.utils import timed_node
from app.prompts.templates import build_rag_messages
# 2026.12.07(sooyeon.choi) 수정 - 답변 한자·중국어 혼입 차단
from app.utils.cjk_guard import allowed_cjk_chars, build_cjk_logit_bias, find_unexpected_cjk
from app.utils.log.log import LoggingLogger

# 로거 초기화
# 2026.07.16(sooyeon.choi) 수정 - 모듈별 named logger 적용
logger = LoggingLogger().getLogger(__name__)


# 2026.11.18(sooyeon.choi) 추가 - 첫 토큰 시각 기록 키(timing 사전, 단계 시간 합산에는 쓰지 않음)
FIRST_TOKEN_AT_KEY = "generate_first_token_at"


# 2026.12.07(sooyeon.choi) 수정 - 한자 차단 logit_bias 구성(로컬 vLLM + 토크나이저 경로 있을 때만)
async def _cjk_extra_body(settings, llm_service, allowed_chars: set) -> dict:
    tokenizer_path = getattr(settings, "answer_cjk_tokenizer_path", "")
    if not tokenizer_path or not getattr(llm_service, "supports_token_bias", False):
        return {}
    try:
        # 토크나이저 첫 로드는 수 초 걸릴 수 있어 이벤트 루프 밖에서 실행(보통은 기동 시 워밍업으로 캐시됨)
        bias = await asyncio.to_thread(build_cjk_logit_bias, tokenizer_path, allowed_chars)
        return {"logit_bias": bias} if bias else {}
    except Exception as e:
        # 토크나이저를 못 읽어도 답변은 계속한다(프롬프트 규칙·사후 검사만 적용)
        logger.warning(f"한자 차단 토큰 준비 실패 - 생성 단계 차단 없이 진행: {e}")
        return {}


@timed_node("generate_answer")
async def generate_answer(state: PipelineState, deps: GraphDependencies | None = None) -> dict:
    """컨텍스트 + 질의로 LLM 답변 생성."""
    settings = deps.settings if deps else get_settings()

    # 2026.07.16(sooyeon.choi) 수정 - 프로바이더 선택을 레지스트리에 위임 (3단계)
    #   (OpenAI: 요청별 인스턴스 / 로컬 vLLM: 싱글턴 재사용 정책은 레지스트리 팩토리가 유지)
    llm_service = resolve_llm_from_state(state, settings)

    # available_numbers: assemble_context가 실제로 포함한 청크 수 기준으로 계산.
    # reranked_chunks 전체 수를 쓰면 토큰 초과로 잘린 청크 번호까지 포함되어
    # LLM이 컨텍스트에 없는 번호를 인용하는 환각이 발생한다.
    n = state.get("context_chunk_count") or len(state.get("reranked_chunks", [])) or 1
    available_numbers = ", ".join(f"[{i + 1}]" for i in range(n))

    # 2026.12.07(sooyeon.choi) 수정 - 한자 차단(ANSWER_CJK_GUARD_ENABLED). 원문(컨텍스트·질문)의 한자는 허용
    cjk_guard = bool(getattr(settings, "answer_cjk_guard_enabled", False))
    context = context_with_images(state.get("final_context", ""), state.get("image_candidates") or [])
    allowed_chars = allowed_cjk_chars(context, state["original_query"]) if cjk_guard else set()
    extra_body = await _cjk_extra_body(settings, llm_service, allowed_chars) if cjk_guard else {}

    # build_rag_messages()로 메시지 구성 (RAG_SYSTEM_PROMPT 사용)
    messages = build_rag_messages(
        question=state["original_query"],
        # 2026.10.19 수정 - 사진 답변: 사진 후보가 있으면 컨텍스트 뒤에 "[관련 이미지 후보]" 목록을 붙인다
        context=context,
        available_numbers=available_numbers,
        cjk_guard=cjk_guard,
        # 2026.12.09(sooyeon.choi) 추가 - 인용 규칙 판(CITATION_STYLE, 기본 sentence = 기존 프롬프트)
        citation_style=getattr(settings, "citation_style", "sentence"),
    )

    try:
        answer_parts = []
        usage = {}
        # 2026.11.18(sooyeon.choi) 추가 - 첫 답변 토큰 수신 시각(epoch s). RAGService가 요청 시작 기준 ms로 바꾼다.
        #   재시도로 다시 생성하면 덮어써 마지막(화면에 남는) 생성 기준이 된다. timed_node와 같은 timing 사전에 기록.
        timing = state.get("timing")
        if isinstance(timing, dict):
            timing.pop(FIRST_TOKEN_AT_KEY, None)
        # 2026.11.24(sooyeon.choi) 추가 - AI+ 시험 소스 코드 확인 위치
        # [AI+ 시험] 반환 시간 - 3) 질의별 답변 생성 요청 시작 시점부터 문서 검색, 재랭킹 및 최종 답변 생성 완료 시점까지의 소요 시간을 측정하는 코드 (② (참고) 답변 첫 토큰 수신 시각 기록)
        # 2026.12.07(sooyeon.choi) 수정 - 한자 차단 logit_bias는 있을 때만 넘긴다(기존 프로바이더 호출 형태 유지)
        stream_kwargs = {"extra_body": extra_body} if extra_body else {}
        async for token in llm_service.chat_stream(messages, usage_sink=usage, **stream_kwargs):
            if not answer_parts and isinstance(timing, dict):
                # [AI+ 시험] 반환 시간 - 3) 질의별 답변 생성 요청 시작 시점부터 문서 검색, 재랭킹 및 최종 답변 생성 완료 시점까지의 소요 시간을 측정하는 코드 (참고: 첫 답변 토큰 시각)
                timing[FIRST_TOKEN_AT_KEY] = time.time()
            answer_parts.append(token)
            await adispatch_custom_event("rag_token", {"token": token})
        answer = "".join(answer_parts).strip()
        # LLMService.chat()에서 이미 strip_thinking() 처리됨
        # 2026.06.16(sooyeon.choi) 추가 - SCR-006 토큰 사용량 캡처 (비스트리밍 전용)
        usage = usage or None
        if not answer:
            return {
                "error": "LLM이 빈 응답을 반환했습니다.",
                "usage": usage,
                "outcome_code": "llm_error",
            }
        if is_no_context_answer(answer):
            return {
                "generated_answer": get_user_message(UserMessageType.NO_CONTEXT),
                "thinking": None,
                "citations": [],
                "error": None,
                "usage": usage,
                "outcome_code": "no_context",
            }
        # 2026.12.07(sooyeon.choi) 수정 - 사후 검사: 원문에 없는 한자가 남았으면 경고 로그(답변은 바꾸지 않음)
        if cjk_guard:
            unexpected = find_unexpected_cjk(answer, allowed_chars)
            if unexpected:
                logger.warning(
                    f"답변에 원문에 없는 한자 {len(unexpected)}종 포함: {''.join(unexpected[:20])} "
                    f"(생성 단계 차단={'적용' if extra_body else '미적용'})"
                )
        # 2026.06.19(sooyeon.choi) 추가 - 정상 답변 생성 결과 코드 기록
        return {
            "generated_answer": answer,
            "thinking": None,
            "error": None,
            "usage": usage,
            "outcome_code": "success",
        }
    except Exception as e:
        logger.error(f"LLM 답변 생성 실패: {e}")
        return {
            "error": f"LLM 답변 생성 실패: {str(e)}",
            "usage": None,
            "outcome_code": "llm_error",
        }
