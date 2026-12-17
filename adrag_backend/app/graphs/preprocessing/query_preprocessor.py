"""
규칙 기반 질의 전처리 모듈.

LLM 호출 없이 동기적으로 실행되며, 텍스트 정규화, 사전 기반 약어 확장,
정규표현식 패턴 매칭, 형태소 분석 기반 키워드 추출을 수행한다.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from app.utils.dictionary_loader import load_korean_search_dictionary
from app.utils.kiwi_tokenizer import (
    _normalize_compound_spacing,
    expand_abbreviations,
    extract_search_terms,
    get_kiwi,
)
import logging

logger = logging.getLogger(__name__)

LAW_REFERENCE_PATTERN = re.compile(r"제\d+조(?:의\d+)?(?:\s*제\d+항)?")
DATE_PATTERN = re.compile(r"\d{4}[년.]\s*\d{1,2}[월.]?\s*\d{0,2}일?")
_SPACED_LAW_UNIT_PATTERN = re.compile(r"제\s*(\d+)\s*(조|항|호)(\s*의\s*\d+)?")
# 뒤가 끝·기호·조사일 때만 "제N조"로 바꾼다.
# ("3호기"→"제3호기", "2조립"→"제2조립", "제12조"→"제1제2조" 같은 오변환 방지)
_BARE_LAW_UNIT_PATTERN = re.compile(
    r"(?<![제0-9])(\d+)\s*(조|항|호)(\s*의\s*\d+)?"
    r"(?=$|[^0-9A-Za-z가-힣]|(?:은|는|이|가|을|를|의|에|도|만|와|과|로|으로|에서|부터|까지))"
)

# 제어 문자 제거용 패턴 (탭·줄바꿈 제외)
_CONTROL_CHAR_RE = re.compile(
    r"[^\S \t\n\r]|[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]"
)


@dataclass
class PreprocessResult:
    """규칙 기반 전처리 결과."""

    normalized_query: str = ""
    expanded_terms: List[str] = field(default_factory=list)
    matched_patterns: Dict[str, List[str]] = field(default_factory=dict)
    extracted_keywords: List[str] = field(default_factory=list)


class QueryPreprocessor:
    """규칙 기반 질의 전처리기.

    LLM 호출 없이 동기적으로 실행되며, 텍스트 정규화 → 약어 확장 →
    패턴 매칭 → 형태소 분석 키워드 추출 순서로 전처리를 수행한다.
    """

    def __init__(
        self,
        abbreviation_dict: Dict[str, str] | None = None,
        law_notation_normalize: bool = True,
        keyword_strip_particles: bool = False,
    ) -> None:
        # false면 법령 표기 변환·법령 조문 패턴 추출을 하지 않는다(SOP 전용)
        self._law_notation_normalize = law_notation_normalize
        # true면 추출 키워드의 어절 끝 조사·어미 제거(QUERY_KEYWORD_STRIP_PARTICLES)
        self._keyword_strip_particles = keyword_strip_particles
        try:
            dictionary = load_korean_search_dictionary()
            self._abbreviations = (
                abbreviation_dict
                if abbreviation_dict is not None
                else dictionary.abbreviations
            )
            self._aliases = dictionary.aliases
            self._compound_terms = dictionary.compound_terms
        except Exception:
            logger.exception("event=rag.preprocess status=degraded reason=dictionary_load_failed")
            self._abbreviations = abbreviation_dict or {}
            self._aliases = {}
            self._compound_terms = []

        if get_kiwi() is None:
            logger.warning("event=rag.preprocess status=degraded reason=kiwi_unavailable")

    def preprocess(self, query: str) -> PreprocessResult:
        """규칙 기반 전처리 수행 (동기)."""
        normalized = self._normalize_text(query)
        # 약어 확장 전에 복합어 띄어쓰기 변형을 표준화
        normalized = _normalize_compound_spacing(normalized, self._compound_terms)
        expanded_text, expanded_terms = self._expand_abbreviations(normalized)
        # 설정이 꺼지면 법령 표기 변환을 건너뛰고 law_references를 비운다
        if self._law_notation_normalize:
            expanded_text = self._normalize_law_reference_notation(expanded_text)
        matched_patterns = self._match_patterns(expanded_text)
        if not self._law_notation_normalize:
            matched_patterns["law_references"] = []
        extracted_keywords = self._extract_keywords(expanded_text)

        return PreprocessResult(
            normalized_query=expanded_text,
            expanded_terms=expanded_terms,
            matched_patterns=matched_patterns,
            extracted_keywords=extracted_keywords,
        )

    def _normalize_text(self, text: str) -> str:
        """연속 공백 → 단일 공백, 선행/후행 공백 제거, 제어 문자 제거."""
        text = unicodedata.normalize("NFC", text)
        text = _CONTROL_CHAR_RE.sub("", text)
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n+", "\n", text)
        return text.strip()

    def _expand_abbreviations(self, text: str) -> Tuple[str, List[str]]:
        """사전 기반 약어 확장. 확장된 정식 명칭 목록도 함께 반환.

        한글 약어는 본문에서 정식 명칭으로 치환하고, 영문 alias는 원문 토큰을 보존한 채
        expanded_terms에 정식 명칭을 추가해 양방향 검색 후보를 유지한다.
        """
        # 긴 약어 우선 1회 치환(normalize_query와 같은 함수)
        result, expanded_terms = expand_abbreviations(text, self._abbreviations)
        for alias, full_name in self._aliases.items():
            if alias in result and full_name not in expanded_terms:
                expanded_terms.append(full_name)
        return result, expanded_terms

    def _normalize_law_reference_notation(self, text: str) -> str:
        """조문 단위 표기를 ``제N조`` 형식으로 통일한다."""
        text = _SPACED_LAW_UNIT_PATTERN.sub(
            lambda match: f"제{match.group(1)}{match.group(2)}{(match.group(3) or '').replace(' ', '')}",
            text,
        )
        return _BARE_LAW_UNIT_PATTERN.sub(
            lambda match: f"제{match.group(1)}{match.group(2)}{(match.group(3) or '').replace(' ', '')}",
            text,
        )

    def _match_patterns(self, text: str) -> Dict[str, List[str]]:
        """정규표현식 기반 법령 조문/날짜 패턴 매칭."""
        law_refs = LAW_REFERENCE_PATTERN.findall(text)
        date_refs = DATE_PATTERN.findall(text)
        return {
            "law_references": law_refs,
            "date_references": date_refs,
        }

    def _extract_keywords(self, text: str) -> List[str]:
        """키워드 추출: 띄어쓰기 토큰 우선 보존 + Kiwi 형태소 보완.

                Kiwi만 쓰면 "파견근로자보호법" 같은 복합 법령명이 형태소 단위로 분해되므로
                띄어쓰기 분리 토큰을 먼저 수집해 복합어를 보존하고, Kiwi는 보완 역할만 한다.

                1단계 — 띄어쓰기 분리: 사용자가 붙여 쓴 복합어(법령명 등)를 단일 토큰으로 보존
                2단계 — Kiwi 형태소 추출(NNG/NNP/SL): 복합어 내 개별 명사를 추가 확보 (보완)
                3단계 — 합집합: 띄어쓰기 토큰 우선, 중복 제거, 순서 유지
                기능성 불용어는 최종 검색 후보에서 제외한다.

                예) "파견근로자보호법 개정안 알려줘"
                    → 띄어쓰기: ['파견근로자보호법', '개정안']
                    → Kiwi:     ['파견', '근로자', '보호', '개정안']
                    → 결과:     ['파견근로자보호법', '개정안', '파견', '근로자', '보호']
                    (Qdrant 실존 검증 단계에서 실제 없는 토큰은 자동 탈락)
        """
        return extract_search_terms(text, strip_particles=self._keyword_strip_particles)
