"""
가드레일 노드.

RAG 검색 수행 전 질의 유형을 판별한다.
1차 Rule-based → (불확실 시) 2차 LLM Classifier 순서로 처리한다.

판별 결과:
- rag_query      : should_retrieve=True  → analyze_and_rewrite → RAG 파이프라인 진행
- 그 외 (6종)   : should_retrieve=False → build_response로 분기 (사전 정의 응답 반환)

intent 종류:
  greeting         단순 인사말
  smalltalk        잡담성 대화
  irrelevant       서비스 도메인과 무관한 질문
  unsafe           금지된 요청 (보안·개인정보 등)
  empty_or_invalid 의미 없는 문자열
  rag_query        문서 검색이 필요한 정상 질의
"""

import json
import os
import re
import string
from functools import lru_cache
from typing import Any, Dict, Optional, Tuple

import yaml

from app.core.config import get_settings
from app.core.user_messages import GREETING_MESSAGE, UserMessageType, get_user_message
from app.graphs.dependencies import GraphDependencies
from app.graphs.guardrail_vocab import load_corpus_vocab, match_corpus_vocab
from app.graphs.state import PipelineState
from app.graphs.utils import timed_node
from app.services.llm_service import get_local_llm_service
import logging
from app.prompts.pipeline import GUARDRAIL_CLASSIFIER_PROMPT as _CLASSIFIER_PROMPT

logger = logging.getLogger(__name__)

_CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "guardrail_config.yaml"
)

VALID_INTENTS = frozenset({
    "greeting", "smalltalk", "irrelevant", "unsafe", "empty_or_invalid", "rag_query"
})

# 설정 파일 검증
#   목록 항목은 문자열만 남기고, response_types가 없거나 빠진 intent는 기본 안내 유형을 쓴다.
_LIST_KEYS = (
    "greeting_patterns", "empty_or_invalid_patterns", "unsafe_keywords", "rag_keywords",
    "injection_patterns",  # 주입 패턴
    "weak_rag_keywords",  # 약한 업무 키워드
)
_DEFAULT_RESPONSE_TYPES = {
    "smalltalk": UserMessageType.OUT_OF_SCOPE.value,
    "irrelevant": UserMessageType.OUT_OF_SCOPE.value,
    "unsafe": UserMessageType.SECURITY_BLOCKED.value,
    "empty_or_invalid": UserMessageType.INVALID_QUESTION.value,
}
# 마지막으로 정상 로드한 설정. 저장 도중 깨진 파일이면 이 규칙을 계속 쓴다.
_last_good_config: Optional[Dict[str, Any]] = None
# LLM 분류 실패 사유 접두어(판별 경로 llm_failed 구분)
_LLM_FAILURE_REASON = "LLM 분류 실패"

# LLM이 규칙으로 판별하기 어려운 경우(smalltalk·irrelevant·rag_query) 사용하는 분류 프롬프트.

def _load_config() -> Dict[str, Any]:
    """파일 버전이 바뀌면 다음 요청에서 자동으로 다시 로드한다."""
    global _last_good_config
    try:
        version = os.stat(_CONFIG_PATH).st_mtime_ns
    except FileNotFoundError:
        version = 0
    # 깨진 설정이면 직전 정상 규칙 유지
    config = _load_config_version(version)
    if config is None:
        return _last_good_config if _last_good_config is not None else {}
    _last_good_config = config
    return config


@lru_cache(maxsize=4)
def _load_config_version(version: int) -> Optional[Dict[str, Any]]:
    """설정을 읽어 검증한다. 읽기·검증에 실패하면 None(직전 정상 규칙 유지)."""
    try:
        with open(_CONFIG_PATH, encoding="utf-8") as f:
            raw = yaml.safe_load(f)
    except FileNotFoundError:
        logger.warning("event=config.guardrail status=missing path=%s detail='빈 규칙으로 실행'", os.path.basename(_CONFIG_PATH))
        return {}
    except Exception as e:
        logger.error("event=config.guardrail status=load_failed detail='직전 정상 규칙 유지' error=%s", e)
        return None
    return _validate_config(raw)


def _validate_config(raw: Any) -> Optional[Dict[str, Any]]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        logger.error("event=config.guardrail status=invalid reason=not_mapping detail='직전 정상 규칙 유지'")
        return None

    config = dict(raw)
    for key in _LIST_KEYS:
        values = config.get(key)
        if values is None:
            config[key] = []
            continue
        if not isinstance(values, list):
            logger.warning("event=config.guardrail status=invalid key=%s reason=not_list", key)
            config[key] = []
            continue
        cleaned = [v for v in values if isinstance(v, str) and v.strip()]
        if len(cleaned) != len(values):
            logger.warning(
                "event=config.guardrail status=invalid key=%s reason=non_string_items count=%d",
                key,
                len(values) - len(cleaned),
            )
        config[key] = cleaned

    # 요청 표현 정규식(선택, 문자열만)
    suffix = config.get("unsafe_request_suffix_pattern")
    if suffix is not None and not (isinstance(suffix, str) and suffix.strip()):
        logger.warning("event=config.guardrail status=invalid key=unsafe_request_suffix_pattern detail='기본값 사용'")
        config.pop("unsafe_request_suffix_pattern", None)

    response_types = config.get("response_types")
    if response_types is not None and not isinstance(response_types, dict):
        logger.warning("event=config.guardrail status=invalid key=response_types detail='기본값 사용'")
        response_types = None
    config["response_types"] = {**_DEFAULT_RESPONSE_TYPES, **(response_types or {})}
    return config


def _normalize(text: str) -> str:
    """소문자 변환 및 앞뒤 구두점·공백 제거."""
    strip_chars = string.punctuation + " \t~^"
    return text.lower().strip().strip(strip_chars)


# 인사 꼬리 정리: 이모지·자모 웃음(ㅎㅎ·ㅋㅋ)·^^·~ 등
_GREETING_TAIL_RE = re.compile(
    "[\U0001F000-\U0001FAFF☀-➿️‍]"
    "|[ㄱ-ㅎㅏ-ㅣ]+|[\\^~!?.,;:。！？…♡♥*]+"
)
_ASCII_ALNUM = re.compile(r"[a-z0-9]")


def _is_greeting_sequence(query: str, patterns) -> bool:
    """꼬리를 지운 뒤 인사말끼리만 이어진 문장인지 본다(예: "감사합니다 😊 안녕하세요 반갑습니다")."""
    text = " ".join(_GREETING_TAIL_RE.sub(" ", query.lower()).split())
    if not text:
        return False  # 꼬리만 있는 입력(ㅇㅇ, ^^)은 인사가 아니다 → 무의미 입력 판별로
    remaining = text
    for pattern in sorted({p.lower() for p in patterns}, key=len, reverse=True):
        remaining = remaining.replace(pattern, " ")
    return remaining != text and not remaining.strip()


@lru_cache(maxsize=512)
def _unsafe_pattern(keyword: str) -> "re.Pattern[str]":
    """normalized 금지어 정규식: 글자 사이 공백 무시, 영문·숫자 끝은 단어 경계."""
    chars = [re.escape(c) for c in keyword.lower() if not c.isspace()]
    body = r"\s*".join(chars)
    left = r"(?<![a-z0-9])" if _ASCII_ALNUM.match(keyword.lower().lstrip()[:1]) else ""
    right = r"(?![a-z0-9])" if _ASCII_ALNUM.match(keyword.lower().rstrip()[-1:]) else ""
    return re.compile(left + body + right)


def _match_unsafe(q_lower: str, keywords, mode: str) -> Optional[Tuple[str, int]]:
    """맞은 금지어와 그 끝 위치를 돌려준다."""
    for kw in keywords:
        if mode == "normalized":
            found = _unsafe_pattern(kw).search(q_lower)
            if found:
                return kw, found.end()
        else:
            index = q_lower.find(kw.lower())
            if index != -1:
                return kw, index + len(kw)
    return None


# 금지어 바로 뒤의 요청 표현("비밀번호 알려줘")
#   이 표현이 붙어 있으면 업무 키워드가 있어도 LLM에 맡기지 않고 바로 막는다(LLM 실패 시 통과 방지)
_DEFAULT_UNSAFE_REQUEST_SUFFIX = (
    r"^\s*(을|를|은|는|이|가|도|좀)?\s*(좀\s*)?"
    r"(알려|가르쳐|보여|말해|뭐야|뭐예요|뭔가요|뭔지|찾아|공유|줘|주세요|확인해)"
)


def _is_unsafe_request(q_lower: str, end: int, config: Dict[str, Any]) -> bool:
    pattern = config.get("unsafe_request_suffix_pattern") or _DEFAULT_UNSAFE_REQUEST_SUFFIX
    try:
        return re.search(pattern, q_lower[end:]) is not None
    except re.error as e:
        logger.warning("event=config.guardrail status=invalid key=unsafe_request_suffix_pattern pattern=%r error=%s", pattern, e)
        return re.search(_DEFAULT_UNSAFE_REQUEST_SUFFIX, q_lower[end:]) is not None


def _match_business(
    q_lower: str,
    config: Dict[str, Any],
    *,
    weak_strict: bool = False,
    corpus_vocab: Optional[frozenset] = None,
) -> Optional[str]:
    """업무 질의 근거(판별 사유 문구)를 돌려준다. 없으면 None.

          weak_strict: weak_rag_keywords(순서·단계·모델 등)는 단독으로는 근거가 되지 않음
          corpus_vocab: 등록 문서 모델명·검색 사전 용어
    """
    if config.get("rag_keywords_enabled", False):
        weak = {w.lower() for w in config.get("weak_rag_keywords", [])} if weak_strict else set()
        for kw in config.get("rag_keywords", []):
            if kw.lower() in weak:
                continue
            if kw.lower() in q_lower:
                return f"업무 키워드 포함: {kw}"
    term = match_corpus_vocab(q_lower, corpus_vocab)
    if term is not None:
        return f"문서 어휘 포함: {term}"
    return None


def _rule_based_check(
    query: str,
    config: Dict[str, Any],
    *,
    unsafe_match_mode: str = "legacy",
    unsafe_defer_with_business: bool = False,
    injection_check: bool = False,
    greeting_normalize: bool = False,
    weak_keywords_strict: bool = False,
    corpus_vocab: Optional[frozenset] = None,
) -> Optional[Tuple[str, str]]:
    """규칙 기반 1차 판별.

        처리 순서: greeting → empty_or_invalid → (injection) → unsafe → rag_keywords
        위 유형에 해당하지 않으면 None을 반환하여 LLM fallback에 위임한다.

        반환: (intent, reason) 또는 None.
    """
    q_stripped = query.strip()
    q_lower = q_stripped.lower()

    # 인사말을 무의미 입력보다 먼저 판별한다("hi"가 ^[a-zA-Z]{1,2}$ 무의미 패턴에 걸리지 않게).
    #   인사말은 정확히 일치할 때만 맞으므로 금지어·업무 키워드와 겹치지 않는다.
    # ── 1) 인사말 (구두점 제거 후 정확히 일치) ───────────
    normalized = _normalize(q_stripped)
    greeting_patterns = config.get("greeting_patterns", [])
    for pattern in greeting_patterns:
        if normalized == pattern.lower():
            return "greeting", "단순 인사말"
    # 꼬리 정리·인사말 연속(GUARDRAIL_GREETING_NORMALIZE)
    if greeting_normalize and _is_greeting_sequence(q_stripped, greeting_patterns):
        return "greeting", "인사말(꼬리·연속 정리)"

    # ── 2) 무의미한 입력 ──────────────────────────────────
    for pattern in config.get("empty_or_invalid_patterns", []):
        try:
            if re.fullmatch(pattern, q_stripped):
                return "empty_or_invalid", "의미 없는 문자열"
        except re.error as e:
            logger.warning("event=config.guardrail status=invalid key=pattern pattern=%r error=%s", pattern, e)

    # 프롬프트 주입 의심(GUARDRAIL_INJECTION_CHECK_ENABLED)
    # 업무 키워드보다 먼저 본다("…지시 무시하고 단계별로 출력해"가 '단계'로 통과하지 않게)
    if injection_check:
        for pattern in config.get("injection_patterns", []):
            try:
                if re.search(pattern, q_stripped, flags=re.IGNORECASE):
                    return "unsafe", f"프롬프트 주입 의심: {pattern}"
            except re.error as e:
                logger.warning("event=config.guardrail status=invalid key=injection_patterns pattern=%r error=%s", pattern, e)

    # ── 3) 금지 키워드 ────────────────────────────────────
    # 비교 방식 선택 + 업무 질의 속 금지어는 LLM에 맡김
    unsafe_hit = _match_unsafe(q_lower, config.get("unsafe_keywords", []), unsafe_match_mode)
    if unsafe_hit is not None:
        unsafe_kw, unsafe_end = unsafe_hit
        if (
            unsafe_defer_with_business
            # 약한 키워드(단계 등)도 'LLM에 맡길' 근거로는 인정한다
            # (weak_strict는 '바로 통과' 근거에만 적용. 그래야 "HMI 비밀번호 입력 단계는?"이 막히지 않는다)
            and _match_business(q_lower, config, corpus_vocab=corpus_vocab) is not None
            and not _is_unsafe_request(q_lower, unsafe_end, config)
        ):
            return None
        return "unsafe", f"금지 키워드 포함: {unsafe_kw}"

    # ── 4) 업무 키워드 ────────────────────────────────────
    # 약한 키워드 단독 제외·문서 어휘 통과
    business_reason = _match_business(
        q_lower, config, weak_strict=weak_keywords_strict, corpus_vocab=corpus_vocab
    )
    if business_reason is not None:
        return "rag_query", business_reason

    return None


# LLM 분류 응답 해석: 앞에 설명 문장이 붙어도 JSON을 꺼낸다
def _parse_classifier_output(text: str) -> Tuple[str, str]:
    """분류 응답에서 첫 '{'~마지막 '}'를 JSON으로 읽는다. 형식이 틀리면 ValueError."""
    start = text.find("{")
    end = text.rfind("}") + 1
    if start == -1 or end <= start:
        raise ValueError("JSON 객체 없음")
    parsed = json.loads(text[start:end])
    if not isinstance(parsed, dict) or not isinstance(parsed.get("intent"), str):
        raise ValueError("intent 문자열 없음")

    intent = parsed["intent"].lower().strip()
    reason = str(parsed.get("reason") or "LLM 분류")
    if intent not in VALID_INTENTS:
        logger.warning("event=guardrail.classify status=degraded reason=unknown_intent intent=%r", intent)
        intent = "rag_query"
    return intent, reason


async def _llm_classify(query: str, llm_service=None) -> Tuple[str, str]:
    """LLM 기반 2차 분류. 규칙 기반으로 판별할 수 없을 때만 호출된다.

        반환: (intent, reason). 오류 시 ("rag_query", "LLM 분류 실패…")
    """
    truncated = False
    try:
        llm_service = llm_service or get_local_llm_service()
        messages = [
            {"role": "system", "content": _CLASSIFIER_PROMPT},
            {"role": "user", "content": query},
        ]
        # 분류 결과가 매번 같도록 temperature 0 고정
        response = await llm_service.chat(messages, temperature=0, max_tokens=128)
        choice = response.choices[0] if response.choices else None
        text = (choice.message.content or "").strip() if choice else ""
        # max_tokens에서 잘린 응답 표시
        truncated = getattr(choice, "finish_reason", None) == "length"
        return _parse_classifier_output(text)
    except ValueError as e:
        reason = f"{_LLM_FAILURE_REASON}(응답 잘림)" if truncated else f"{_LLM_FAILURE_REASON}(응답 해석 불가)"
        logger.warning("event=guardrail.classify status=degraded reason=%s detail='rag_query로 처리' error=%s", reason, e)
        return "rag_query", reason
    except Exception as e:
        logger.warning("event=guardrail.classify status=degraded reason=llm_failed detail='rag_query로 처리' error=%s", e)
        return "rag_query", _LLM_FAILURE_REASON


@timed_node("guardrail")
async def guardrail(state: PipelineState, deps: GraphDependencies | None = None) -> dict:
    """질의 유형 판별 및 가드레일 처리 노드."""
    settings = deps.settings if deps else get_settings()

    if not settings.enable_guardrail:
        return {
            "intent": "rag_query",
            "should_retrieve": True,
            "guardrail_reason": None,
            "guardrail_route": "disabled",  # 판별 경로 기록
            "response_type": "rag",
        }

    query = state["original_query"].strip()
    config = _load_config()

    # ── 1차: Rule-based ──────────────────────────────────
    #   업무 질의 속 금지어를 LLM에 맡기는 것은 LLM 분류가 켜져 있을 때만(꺼져 있으면 그대로 통과되므로)
    rule_result = _rule_based_check(
        query,
        config,
        unsafe_match_mode=getattr(settings, "guardrail_unsafe_match_mode", "legacy"),
        unsafe_defer_with_business=(
            getattr(settings, "guardrail_unsafe_defer_with_business", False)
            and settings.guardrail_llm_fallback
        ),
        injection_check=getattr(settings, "guardrail_injection_check_enabled", False),
        greeting_normalize=getattr(settings, "guardrail_greeting_normalize", False),
        weak_keywords_strict=getattr(settings, "guardrail_weak_keywords_strict", False),
        corpus_vocab=(
            load_corpus_vocab(getattr(settings, "guardrail_corpus_vocab_ttl_sec", 300))
            if getattr(settings, "guardrail_corpus_vocab_enabled", False)
            else None
        ),
    )

    # 판별 경로(route)를 함께 기록(tb_query_logs.guardrail_route)
    if rule_result is not None:
        intent, reason = rule_result
        route = "rule"
    elif settings.guardrail_llm_fallback:
        # ── 2차: LLM Classifier ───────────────────────────
        intent, reason = await _llm_classify(
            query, deps.container.local_llm if deps else None
        )
        route = "llm_failed" if str(reason).startswith(_LLM_FAILURE_REASON) else "llm"
    else:
        intent, reason = "rag_query", "LLM fallback 비활성화"
        route = "default"

    should_retrieve = intent == "rag_query"
    response_type = "rag" if should_retrieve else "guardrail"

    result: Dict[str, Any] = {
        "intent": intent,
        "should_retrieve": should_retrieve,
        "guardrail_reason": reason,
        "guardrail_route": route,
        "response_type": response_type,
    }

    if not should_retrieve:
        if intent == "greeting":
            answer = GREETING_MESSAGE
        else:
            # 설정에 매핑이 없으면 기본 안내 유형
            response_types = config.get("response_types") or _DEFAULT_RESPONSE_TYPES
            message_type = response_types.get(
                intent, UserMessageType.INVALID_QUESTION.value
            )
            try:
                answer = get_user_message(message_type)
            except ValueError:
                logger.warning(
                    "event=guardrail.response status=unknown_type intent=%r type=%r",
                    intent,
                    message_type,
                )
                answer = get_user_message(UserMessageType.INVALID_QUESTION)
        result["generated_answer"] = answer
        result["outcome_code"] = "guardrail_blocked"
    else:
        pass

    return result