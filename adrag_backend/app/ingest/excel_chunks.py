"""excel_ingest 청크 → 적재 파이프라인 청크(LCDocument) 변환.

- 기존 임베딩·Qdrant 적재 단계를 그대로 쓰도록 docling 스프레드시트 청크와 같은 메타데이터 이름을 쓴다
  (``sheet_name``·``source_range``·``display_markdown``·``chunk_key``·``block_type``, 출처 표시).
- 이미지 청크(content_type=image)는 적재하지 않는다(사진 포인트는 넣지 않음).
  사진은 배치 행으로 저장되고 텍스트 청크의 ``resource_ids``로 연결된다.
- 버전 무관 키 ``source_key``(예: ``09:step:6``), ``MAX_CHUNK_SIZE`` 초과 시 행 단위 분할
  (머리말 ``[… > …]``·열 안내 줄을 조각마다 반복, ``part_no``).
"""
from __future__ import annotations

from typing import Any, Iterable, Optional

from app.parsers.models import LCDocument

EXCEL_ENGINE = "excel_ingest"
SKIPPED_CONTENT_TYPES = frozenset({"image"})


def _sheet_index(chunk_id: str) -> int | None:
    parts = chunk_id.split(":")
    try:
        return int(parts[1]) if len(parts) > 1 else None
    except ValueError:
        return None


def _row_text(rows: Any) -> str | None:
    if isinstance(rows, (list, tuple)) and len(rows) == 2 and all(isinstance(r, int) for r in rows):
        return f"{rows[0]}:{rows[1]}"  # 엑셀 행 범위 표기(예: 5:12)
    return None


def _source_range(meta: dict[str, Any], fallback_rows: Any = None) -> str | None:
    """청크 자체의 행 범위 → 도형 범위 → IR에서 찾은 행 범위 순서로 쓴다.
    흐름 청크는 흐름도 전체 범위(``shape_range``)를 일부러 쓰므로 IR 행 범위보다 앞에 둔다."""
    return _row_text(meta.get("rows")) or meta.get("shape_range") or _row_text(fallback_rows)


def source_key_of(chunk_id: str) -> str:
    """excel_ingest 청크 ID ``{doc_key}:{시트}:{종류}:{블록}``에서 문서 키를 뗀 버전 무관 키."""
    _, _, rest = (chunk_id or "").partition(":")
    return rest or chunk_id or "chunk"


def split_text(text: str, max_chars: int) -> list[str]:
    """``max_chars`` 이하 조각으로 나눈다. 첫 줄(머리말)과 ``(열: …)`` 줄은 조각마다 반복한다."""
    if max_chars <= 0 or len(text) <= max_chars:
        return [text]
    lines = text.split("\n")
    header = [lines[0]]
    body = lines[1:]
    if body and body[0].startswith("(열:"):
        header.append(body.pop(0))
    prefix = "\n".join(header)
    room = max(max_chars - len(prefix) - 1, max_chars // 4)
    parts: list[str] = []
    current: list[str] = []
    size = 0
    for line in body:
        while len(line) > room:  # 한 줄이 너무 길면 자른다
            if current:
                parts.append(current)
                current, size = [], 0
            parts.append([line[:room]])
            line = line[room:]
        if current and size + len(line) + 1 > room:
            parts.append(current)
            current, size = [], 0
        current.append(line)
        size += len(line) + 1
    if current:
        parts.append(current)
    return [prefix + "\n" + "\n".join(part) for part in parts] or [text[:max_chars]]


def excel_chunks_to_documents(
    chunks: Iterable[dict[str, Any]],
    *,
    max_chunk_size: int = 0,
    resource_ids_by_index: Optional[dict[int, list[str]]] = None,
    keep_indexes: Iterable[int] = (),
    flow_image_resources: Optional[dict[str, str]] = None,
    rows_by_index: Optional[dict[int, tuple[int, int]]] = None,
) -> list[LCDocument]:
    """``resource_ids_by_index``(청크 순번 → 사진, ``link_excel_images`` 결과)로 사진을 연결하고,
        ``keep_indexes``의 이미지 청크는 적재한다.
        ``rows_by_index``(청크 순번 → 행 범위, ``chunk_row_ranges`` 결과)는 청크에 위치가 없을 때 출처 범위로 쓴다.
    """
    documents: list[LCDocument] = []
    used_keys: dict[str, int] = {}
    keep = set(keep_indexes)
    for index, chunk in enumerate(chunks):
        content_type = chunk.get("content_type")
        text = (chunk.get("text") or "").strip()
        if (content_type in SKIPPED_CONTENT_TYPES and index not in keep) or not text:
            continue
        meta = chunk.get("meta") or {}
        chunk_id = chunk.get("chunk_id") or ""
        key = source_key_of(chunk_id)
        # excel_ingest가 같은 ID를 두 번 낼 수 있다(예: Step 0) → 버전 안에서 유일하게
        seen = used_keys.get(key, 0)
        used_keys[key] = seen + 1
        if seen:
            key = f"{key}~{seen + 1}"
        resource_ids = list((resource_ids_by_index or {}).get(index, []))
        # 흐름도 그림(FLOWCHART_IMAGE_ENABLED): 흐름 청크는 흐름도 구역 그림을 맨 앞에
        flow_ids = [flow_image_resources[k] for k in meta.get("flow_image_keys") or [] if k in (flow_image_resources or {})]
        if flow_ids:
            resource_ids = flow_ids + [r for r in resource_ids if r not in flow_ids]
        pieces = split_text(text, max_chunk_size)
        for part_no, piece in enumerate(pieces):
            documents.append(LCDocument(
                page_content=piece,
                metadata={
                    "processing_engine": EXCEL_ENGINE,
                    "chunk_key": chunk_id,
                    "source_key": key,
                    "part_no": part_no,
                    "sheet_name": chunk.get("sheet"),
                    "sheet_index": _sheet_index(chunk_id),
                    "block_type": content_type,
                    "chunk_type": content_type,
                    "content_type": content_type,
                    "source_range": _source_range(meta, (rows_by_index or {}).get(index)),
                    "display_markdown": piece,
                    "section_type": meta.get("section_type"),
                    "step_no": meta.get("step_no"),
                    "revision": meta.get("revision"),
                    "resource_ids": resource_ids,
                },
            ))
    return documents
