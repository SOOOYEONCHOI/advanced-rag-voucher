"""벡터 저장소 인터페이스(검색 경로 계약).

기준 구현: app/repositories/vector_repository.py VectorRepository (Qdrant)
다른 벡터DB로 바꿀 때 이 계약을 기준으로 어댑터를 작성한다.
검색 결과는 (chunk_id, score, payload) 튜플 리스트.
"""

from typing import Any, Dict, List, Optional, Protocol, Tuple, runtime_checkable

SearchResult = Tuple[str, float, Dict[str, Any]]


@runtime_checkable
class VectorStore(Protocol):
    """질의 파이프라인용 벡터 검색 계약."""

    def search_similar(
        self,
        query_vector: List[float],
        top_k: int,
        collection_name: Optional[str] = None,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[SearchResult]:
        """Dense 벡터 유사도 검색."""
        ...

    def search_bm25(
        self,
        query_text: str,
        top_k: int,
        collection_name: Optional[str] = None,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[SearchResult]:
        """키워드(BM25) 검색."""
        ...

    def search_sparse(
        self,
        sparse_indices: List[int],
        sparse_values: List[float],
        top_k: int,
        collection_name: Optional[str] = None,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[SearchResult]:
        """Sparse 벡터(BM42/SPLADE) 검색."""
        ...

    def search_kiwi_bm25(
        self,
        query: Any,
        top_k: int,
        collection_name: Optional[str] = None,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[SearchResult]:
        """Qdrant kiwi_bm25 named sparse vector를 직접 검색한다."""
        ...

    def search_hybrid(self, *args: Any, **kwargs: Any) -> List[SearchResult]:
        """서버측 Dense+Sparse hybrid 검색 (가중 RRF 병합)."""
        ...

    def ensure_collection(self, collection_name: str, vector_size: int) -> bool:
        """컬렉션과 payload 인덱스가 없으면 만든다."""
        ...

    def upsert_points(self, collection_name: str, points: List[Any], batch_size: int = 64) -> bool:
        """인덱싱된 포인트를 넣거나 갱신한다."""
        ...

    def delete_by_document_id(self, document_id: str, collection_name: str) -> bool:
        """한 문서에 속한 포인트를 모두 지운다."""
        ...

    def delete_collection(self, collection_name: str) -> bool:
        """컬렉션을 지운다."""
        ...
