"""가드레일 문서 어휘(코퍼스 어휘) 로더.

등록 문서의 모델명(tb_documents.product_model)과 검색 사전(korean_search_dictionary.yaml)의
용어가 질의에 있으면 업무 질의로 보고 LLM 분류 없이 통과시킨다.
(예: "S2802916 브라켓"처럼 업무 키워드에 없는 질의가 LLM 분류로 넘어가지 않게 한다)

- 어휘는 통과 여부 판단에만 쓰고 사용자에게 보여 주지 않는다(권한 없는 문서의 내용 노출 없음).
- DB 조회 결과는 ttl_sec 동안 재사용한다. 조회에 실패하면 검색 사전 용어만 쓴다.
"""

import re
import threading
import time
from functools import lru_cache
from typing import FrozenSet, Iterable, Optional

import logging

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[0-9A-Za-z가-힣][0-9A-Za-z가-힣\-]*")
_HAS_ALPHA = re.compile(r"[A-Za-z]")
_HAS_DIGIT = re.compile(r"[0-9]")
_ASCII_ONLY = re.compile(r"^[0-9a-z\-]+$")

_lock = threading.Lock()
_cache: dict = {"loaded_at": 0.0, "vocab": frozenset()}


def extract_model_terms(product_model: str) -> list[str]:
    """모델명 문자열에서 어휘 후보를 뽑는다.

    - 영문+숫자 코드 4자 이상(S2802916, XG-500A)
    - 한글 3자 이상 단어(산업안전보건법)
    - 숫자만·한두 글자·순번 접두어(00_)는 제외
    """
    terms = []
    for token in _TOKEN_RE.findall(product_model or ""):
        token = token.strip("-")
        if _HAS_ALPHA.search(token) and _HAS_DIGIT.search(token) and len(token) >= 4:
            terms.append(token)
        elif re.fullmatch(r"[가-힣]{3,}", token):
            terms.append(token)
    return terms


def _dictionary_terms() -> list[str]:
    try:
        from app.utils.dictionary_loader import load_korean_search_dictionary

        dictionary = load_korean_search_dictionary()
    except Exception as e:  # 사전이 없거나 깨져도 가드레일은 계속 동작
        logger.warning("event=guardrail.vocab status=degraded reason=dictionary_load_failed error=%s", e)
        return []
    terms: list[str] = []
    terms.extend(dictionary.abbreviations.keys())
    terms.extend(dictionary.abbreviations.values())
    terms.extend(dictionary.compound_terms)
    terms.extend(dictionary.aliases.keys())
    terms.extend(dictionary.aliases.values())
    return terms


def _model_terms_from_db() -> list[str]:
    from app.repositories.database import get_database_manager

    rows = get_database_manager().execute_query(
        """
        SELECT DISTINCT product_model
        FROM tb_documents
        WHERE deleted_at IS NULL AND status = 'ready' AND product_model IS NOT NULL
        """
    )
    terms: list[str] = []
    for row in rows:
        terms.extend(extract_model_terms(row["product_model"]))
    return terms


def build_vocab(terms: Iterable[str]) -> FrozenSet[str]:
    """소문자로 맞추고 너무 짧은 용어를 뺀다(영문 3자 미만, 한글 2자 미만)."""
    vocab = set()
    for term in terms:
        term = " ".join(str(term).lower().split())
        if not term:
            continue
        if _ASCII_ONLY.match(term.replace(" ", "")):
            if len(term.replace(" ", "")) < 3:
                continue
        elif len(term.replace(" ", "")) < 2:
            continue
        vocab.add(term)
    return frozenset(vocab)


def load_corpus_vocab(ttl_sec: int = 300) -> FrozenSet[str]:
    """문서 어휘를 돌려준다(ttl_sec 동안 캐시)."""
    now = time.monotonic()
    with _lock:
        if _cache["loaded_at"] and now - _cache["loaded_at"] < max(ttl_sec, 0):
            return _cache["vocab"]
    terms = _dictionary_terms()
    try:
        terms.extend(_model_terms_from_db())
    except Exception as e:
        logger.warning("event=guardrail.vocab status=degraded reason=model_names_failed error=%s", e)
    vocab = build_vocab(terms)
    with _lock:
        _cache["loaded_at"] = now
        _cache["vocab"] = vocab
    return vocab


def reset_corpus_vocab_cache() -> None:
    with _lock:
        _cache["loaded_at"] = 0.0
        _cache["vocab"] = frozenset()


@lru_cache(maxsize=2048)
def _term_pattern(term: str) -> "re.Pattern[str]":
    """영문·숫자로 시작·끝나는 용어는 앞뒤에 영문·숫자가 붙지 않을 때만 맞춘다."""
    body = r"\s*".join(re.escape(part) for part in term.split())
    left = r"(?<![a-z0-9])" if re.match(r"[a-z0-9]", term[:1]) else ""
    right = r"(?![a-z0-9])" if re.match(r"[a-z0-9]", term[-1:]) else ""
    return re.compile(left + body + right)


def match_corpus_vocab(q_lower: str, vocab: Optional[Iterable[str]]) -> Optional[str]:
    """질의에 들어 있는 문서 어휘 하나를 돌려준다(긴 용어 우선)."""
    if not vocab:
        return None
    for term in sorted(vocab, key=len, reverse=True):
        if _term_pattern(term).search(q_lower):
            return term
    return None
