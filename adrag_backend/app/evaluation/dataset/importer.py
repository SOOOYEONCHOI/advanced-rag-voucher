# 2026.12.04(sooyeon.choi) 추가 - 질의셋 → 평가 데이터셋 적재 (설계 4장, TST-02, F-6-05)
"""질의셋 행 목록을 평가 데이터셋(tb_eval_datasets + tb_eval_qa_items)으로 만든다.

하는 일
1. 근거 표기(문서명·시트명·내용)를 근거 청크 ID로 바꾼다 — ``batch/gold_matcher.match_all``을 그대로 호출
2. 한국어 질의 유형을 question_type(CHECK 4종)으로 접고, 원본 유형은 tags·source_meta_json에 남긴다
3. 데이터셋과 QA 항목을 한 트랜잭션으로 넣고 요약을 돌려준다

ID 체계 주의: gold_chunk_ids는 **Qdrant 포인트 ID**(검색 결과 chunk_id와 같은 값)여야 한다.
``EvalBatchRepository.active_chunks()``가 ``point_id::text``를 주므로 그 값을 그대로 쓴다.
tb_chunks.chunk_id를 넣으면 Recall이 항상 0이 된다.
"""

import hashlib
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.evaluation.batch.gold_matcher import match_all, normalize_text
from app.evaluation.dataset.queryset_reader import QuerysetFileResult, QuerysetRow
from app.repositories.eval_batch_repository import EvalBatchRepository
from app.repositories.evaluation_repository import EvalRepository
from app.utils.log.log import LoggingLogger

logger = LoggingLogger().getLogger(__name__)

# 설계 4.3 — 원본 유형(정규화 후 부분 일치) → (question_type, expected_behavior, tag)
# 위에 적은 규칙이 먼저 걸린다('근거 없음'이 가장 특수하므로 맨 위)
_TYPE_RULES: Sequence[Tuple[Tuple[str, ...], str, str, str]] = (
    (("근거없음", "범위밖", "해당없음", "noevidence", "outofscope"), "factual", "not_enough_info", "src:no_evidence"),
    (("작업단계", "공정순서", "작업순서", "절차", "workstep", "procedure"), "procedural", "answer", "src:work_step"),
    (("검사기준", "검사항목", "수치", "inspection"), "factual", "answer", "src:inspection_spec"),
    (("품번", "규격", "partno", "partspec"), "factual", "answer", "src:part_spec"),
    (("사진", "이미지", "image", "photo"), "factual", "answer", "src:with_image"),
)
_DEFAULT_RULE = ("factual", "answer", "src:unmapped")

class ImportTooLargeError(Exception):
    """행 수 x 청크 수가 동기 처리 한계를 넘었다(라우터에서 413으로 바꾼다)."""

    def __init__(self, pairs: int, limit: int):
        super().__init__(f"대조량이 한계를 넘었습니다({pairs} > {limit})")
        self.pairs = pairs
        self.limit = limit


MAX_SAVED_CANDIDATES = 5     # source_meta_json에 남기는 후보 수(검수 화면에서 고를 용도)
CANDIDATE_TEXT_CHARS = 300   # 후보 본문 미리보기 길이
MAX_GOLD_CHUNKS = 10         # 자동 매칭으로 넣는 근거 청크 상한


def map_query_type(raw: Any) -> Tuple[str, str, str]:
    """원본 유형 문자열 → (question_type, expected_behavior, tag)."""
    normalized = normalize_text(raw)
    if normalized:
        for keywords, question_type, behavior, tag in _TYPE_RULES:
            if any(keyword in normalized for keyword in keywords):
                return question_type, behavior, tag
    return _DEFAULT_RULE


def is_no_evidence(raw: Any) -> bool:
    return map_query_type(raw)[1] == "not_enough_info"


def _evidence_input(row: QuerysetRow) -> Tuple[str, bool]:
    """본문 대조에 쓸 문자열과 '대체 입력인지' 여부.

    근거 내용 열이 있으면 그 값을 쓰고(강한 입력), 없으면 정답 답변+핵심 요소를 이어 붙인다(대체 입력).
    대체 입력은 근거를 요약·재구성한 문장이라 포함률이 낮게 나오므로 임계값을 낮춰 쓰고 auto_weak로 표시한다.
    """
    if row.evidence_text:
        return row.evidence_text, False
    fallback = " ".join(part for part in (row.gold_answer, row.key_points) if part).strip()
    return fallback, True


def _shrink_candidates(candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        {**candidate, "text": (candidate.get("text") or "")[:CANDIDATE_TEXT_CHARS]}
        for candidate in candidates[:MAX_SAVED_CANDIDATES]
    ]


def _build_item(
    row: QuerysetRow,
    matched: Optional[Dict[str, Any]],
    chunk_index: Dict[str, Dict[str, Any]],
    *,
    weak: bool,
    file_info: Dict[str, Any],
) -> Dict[str, Any]:
    question_type, behavior, tag = map_query_type(row.query_type)
    gold_ids: List[str] = []
    status = "no_evidence"
    match_meta: Dict[str, Any] = {}

    if matched is not None:
        raw_status = matched["match_status"]
        matched_json = matched.get("matched_json") or {}
        candidates = matched_json.get("candidates") or []
        if raw_status == "confirmed":
            status = "confirmed"
            gold_ids = list(matched.get("confirmed_ids") or [])
        elif raw_status == "auto":
            status = "auto_weak" if weak else "auto"
            gold_ids = list(matched_json.get("auto_ids") or [])[:MAX_GOLD_CHUNKS]
        else:
            status = "unmatched"
        match_meta = {
            "status": status,
            "doc_match": matched_json.get("doc_match"),
            "location_used": matched_json.get("location_used"),
            "threshold": matched_json.get("threshold"),
            "fallback_input": weak,
            "top_score": candidates[0]["score"] if candidates else None,
            "candidates": _shrink_candidates(candidates),
        }

    chunks = [chunk_index[cid] for cid in gold_ids if cid in chunk_index]
    document_ids: List[str] = []
    for chunk in chunks:
        if chunk.get("document_id") and chunk["document_id"] not in document_ids:
            document_ids.append(chunk["document_id"])

    source_meta: Dict[str, Any] = {
        "query_key": row.query_key,
        # 결과 Excel·화면의 질의ID로 그대로 쓰인다(routes/evaluation.py의 _attach_query_ids)
        "query_id": row.query_key,
        "query_type": row.query_type or None,
        "source_doc": row.source_doc or None,
        "source_loc": row.source_loc or None,
        "evidence_text": row.evidence_text or None,
        "key_points": row.key_points or None,
        "expected_image": row.expected_image or None,
        "imported_from": {**file_info, "row": row.row_no},
    }
    if match_meta:
        source_meta["match"] = match_meta

    return {
        "question": row.question,
        "gold_answer": row.gold_answer,
        "gold_chunk_ids": gold_ids,
        "gold_document_ids": document_ids,
        "gold_chunk_texts": [chunk.get("chunk_text") or "" for chunk in chunks],
        "question_type": question_type,
        "expected_behavior": behavior,
        "tags": [tag],
        "self_valid_rank": None,  # 3단계(사전 검색 순위)에서 채운다
        "source_meta": source_meta,
        "_status": status,
        "_type_label": row.query_type or "(미지정)",
    }


def match_queryset_rows(
    rows: Sequence[QuerysetRow],
    *,
    qdrant_name: str,
    threshold: float,
    threshold_fallback: float,
    max_pairs: Optional[int] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]], int]:
    """행 목록 → (행 순서대로의 매칭 결과, 청크 색인, 청크 수).

    매칭 결과는 ``{"matched": dict|None, "weak": bool}``. '근거 없음' 유형은 matched=None.
    """
    batch_repo = EvalBatchRepository()
    documents = batch_repo.collection_documents(qdrant_name)
    chunks = batch_repo.active_chunks(documents)
    # 동기 처리 한계(설계 5.1). 넘으면 백그라운드 방식으로 확장한다(2단계)
    if max_pairs is not None and len(rows) * len(chunks) > max_pairs:
        raise ImportTooLargeError(len(rows) * len(chunks), max_pairs)
    chunk_index = {chunk["chunk_id"]: chunk for chunk in chunks}

    strong: List[Dict[str, Any]] = []
    weak: List[Dict[str, Any]] = []
    plan: List[Dict[str, Any]] = []
    for row in rows:
        if is_no_evidence(row.query_type):
            plan.append({"group": None, "index": None, "weak": False})
            continue
        evidence_text, use_fallback = _evidence_input(row)
        payload = {
            "query_key": row.query_key,
            "evidence_seq": 1,
            "source_doc": row.source_doc or None,
            "source_loc": row.source_loc or None,
            "evidence_text": evidence_text,
            "chunk_ids": list(row.chunk_ids),
        }
        # 청크ID를 직접 준 행은 임계값과 무관하게 확정된다(match_all의 confirmed 경로)
        if use_fallback and not row.chunk_ids:
            weak.append(payload)
            plan.append({"group": "weak", "index": len(weak) - 1, "weak": True})
        else:
            strong.append(payload)
            plan.append({"group": "strong", "index": len(strong) - 1, "weak": False})

    strong_matched = match_all(strong, documents, chunks, threshold) if strong else []
    weak_matched = match_all(weak, documents, chunks, threshold_fallback) if weak else []

    results: List[Dict[str, Any]] = []
    for entry in plan:
        if entry["group"] is None:
            results.append({"matched": None, "weak": False})
        elif entry["group"] == "strong":
            results.append({"matched": strong_matched[entry["index"]], "weak": False})
        else:
            results.append({"matched": weak_matched[entry["index"]], "weak": True})
    return results, chunk_index, len(chunks)


def summarize(items: Sequence[Dict[str, Any]], matched: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    counts: Dict[str, int] = {}
    types: Dict[str, int] = {}
    for item in items:
        counts[item["_status"]] = counts.get(item["_status"], 0) + 1
        types[item["_type_label"]] = types.get(item["_type_label"], 0) + 1
    document_not_found = sum(
        1
        for entry in matched
        if entry["matched"] and (entry["matched"].get("matched_json") or {}).get("doc_match") == "none"
    )
    return {
        "total": len(items),
        "matched": counts.get("auto", 0),
        "matched_weak": counts.get("auto_weak", 0),
        "confirmed": counts.get("confirmed", 0),
        "unmatched": counts.get("unmatched", 0),
        "no_evidence": counts.get("no_evidence", 0),
        "document_not_found": document_not_found,
        "types": types,
    }


def file_digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def import_queryset(
    *,
    name: str,
    collection: Dict[str, Any],
    parsed: QuerysetFileResult,
    filename: str,
    sha256: str,
    threshold: float,
    threshold_fallback: float,
    created_by: Optional[str],
    max_pairs: Optional[int] = None,
) -> Dict[str, Any]:
    """질의셋 파일(검증 통과분) → 평가 데이터셋. 돌려주는 값이 업로드 응답의 요약이다."""
    file_info = {"filename": filename, "sha256": sha256}
    matched, chunk_index, chunk_count = match_queryset_rows(
        parsed.rows,
        qdrant_name=collection["qdrant_name"],
        threshold=threshold,
        threshold_fallback=threshold_fallback,
        max_pairs=max_pairs,
    )
    items = [
        _build_item(row, entry["matched"], chunk_index, weak=entry["weak"], file_info=file_info)
        for row, entry in zip(parsed.rows, matched)
    ]
    summary = summarize(items, matched)

    gen_config = {
        "source": "import",  # 자동 생성(LLM) 데이터셋과 구분하는 표시
        "import": {
            **file_info,
            "rows": len(items),
            "chunks": chunk_count,
            "threshold": threshold,
            "threshold_fallback": threshold_fallback,
            "columns": parsed.columns,
            "summary": summary,
            "imported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
    }
    dataset_id = EvalRepository().create_imported_dataset(
        name=name,
        collection_id=int(collection["collection_id"]),
        gen_config=gen_config,
        created_by=created_by,
        items=[{k: v for k, v in item.items() if not k.startswith("_")} for item in items],
    )
    logger.info(
        "[eval-import] 데이터셋 생성 dataset=%s rows=%s auto=%s weak=%s unmatched=%s",
        dataset_id, summary["total"], summary["matched"], summary["matched_weak"], summary["unmatched"],
    )
    return {"dataset_id": dataset_id, "name": name, "columns": parsed.columns, "file": file_info, **summary}
