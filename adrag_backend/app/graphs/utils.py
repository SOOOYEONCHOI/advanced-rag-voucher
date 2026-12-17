"""
LangGraph 파이프라인 공통 유틸리티.

timed_node 데코레이터: 노드 실행 시간을 timing 딕셔너리에, 실행 순서를 node_path 목록에 기록한다.
"""

import functools
import hashlib
import time
from typing import Any, Dict, Iterable, List

import logging

logger = logging.getLogger(__name__)


# 텍스트 해시 기반 청크 중복 제거 공통 헬퍼
#   동일 본문 청크 중 score가 가장 높은 청크를 유지한다 (첫 등장 위치 보존).
#   SHA256 사용: 재시작·분산 환경에서도 결정적.
# AI+ 시험 소스 코드 확인 위치
# [AI+ 시험] NDCG@5 - 4) 하이브리드 검색 결과를 Reranker 모델에 입력하여 질의와 문서 청크 간 관련도를 평가하고 검색 결과를 재정렬하는 코드 (③ 본문이 같은 청크는 점수 높은 하나만 유지)
def dedup_chunks_by_text(chunks: List[Dict]) -> List[Dict]:
    """텍스트 해시 기반 중복 제거 — 동일 본문 중 score 최고 청크 유지."""
    seen: Dict[str, int] = {}  # text_hash → result 인덱스
    result: List[Dict] = []
    for chunk in chunks:
        text_hash = hashlib.sha256(chunk["text"].strip().encode()).hexdigest()
        if text_hash not in seen:
            seen[text_hash] = len(result)
            result.append(chunk)
        else:
            existing_idx = seen[text_hash]
            if chunk.get("score", 0.0) > result[existing_idx].get("score", 0.0):
                result[existing_idx] = chunk
    return result


#   우선순위: threshold_override(시스템 폴백 전용) > relevance_threshold(사용자/요청) > settings 기본값
#   check_relevance 엣지·assemble_context·스트리밍 경로가 동일 규칙을 공유한다.
def effective_threshold(state, settings) -> float:
    """현재 state에 적용할 관련성 임계값을 반환한다."""
    override = state.get("threshold_override")
    if override is not None:
        return override
    threshold = state.get("relevance_threshold")
    if threshold is not None:
        return threshold
    return settings.relevance_threshold


def preview_list(items: Iterable[Any] | None, limit: int = 10, max_len: int = 80) -> list[str]:
    """로그 출력용으로 일부 데이터만 잘라서 문자열 목록으로 반환"""
    if not items:
        return []
    return [str(item)[:max_len] for item in list(items)[:limit]]


def chunk_log_payload(chunks: Iterable[dict] | None) -> list[dict]:
    """RAG 결과 로그용 청크 요약 정보를 만든다(본문은 넣지 않고 길이만)."""
    payload: list[dict] = []
    for idx, chunk in enumerate(chunks or [], start=1):
        metadata = chunk.get("metadata") or {}
        text = chunk.get("text") or ""
        payload.append(
            {
                "rank": idx,
                "chunk_id": chunk.get("chunk_id"),
                "document_id": chunk.get("document_id"),
                "filename": metadata.get("filename"),
                "section_name": metadata.get("section_name"),
                "page_number": metadata.get("page_number"),
                "score": chunk.get("score"),
                "text_length": len(text),
            }
        )
    return payload


def timed_node(node_name: str):
    """노드 실행 시간을 timing 딕셔너리에, 실행 순서를 node_path에 기록하는 데코레이터.

        node_name: 노드 이름(timing 키, node_path 항목)
    예외가 나면 예외 객체에 rag_failed_node·rag_node_path를 붙여 다시 올린다
    (그래프 밖에서 질의 완료 로그 1줄에 실패 노드를 남기기 위해, 여기서는 로그를 남기지 않는다).
    """
    def decorator(func):
        @functools.wraps(func)
        async def wrapper(state, *args, **kwargs):
            start = time.perf_counter()
            node_path = [*(state.get("node_path") or []), node_name]
            logger.debug("event=rag.node node=%s status=started", node_name)
            try:
                result = await func(state, *args, **kwargs)
            except Exception as e:
                if not hasattr(e, "rag_failed_node"):
                    e.rag_failed_node = node_name
                    e.rag_node_path = node_path
                raise
            elapsed_seconds = time.perf_counter() - start
            timing = state.get("timing", {})
            timing[f"{node_name}_s"] = elapsed_seconds
            result["timing"] = timing
            result["node_path"] = node_path
            logger.debug(
                "event=rag.node node=%s status=completed elapsed_ms=%s", node_name, int(elapsed_seconds * 1000)
            )
            return result
        return wrapper
    return decorator
