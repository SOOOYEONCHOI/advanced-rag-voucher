# 2026.12.04(sooyeon.choi) 추가 - 질의셋 자동 채움
"""질의문만 적은 질의셋을 받아 근거 청크와 정답 답변 초안을 채운다.

흐름 (행 1건)
1. '근거 없음(문서 범위 밖)' 유형 → 검색하지 않는다. 기대 동작 not_enough_info로 둔다
2. 청크ID를 직접 적었으면 그 청크를 근거로 확정한다(검색하지 않는다)
3. 그 밖에는 질의문으로 운영과 같은 하이브리드 검색(``EvalRetriever.search_rrf``)을 돌려
   상위 ``eval_import_auto_fill_gold_count``건을 근거로 넣는다
4. 정답 답변 칸이 비어 있으면 그 근거만으로 LLM에게 정답 초안을 받는다(설정으로 끌 수 있다)

중요
- 근거를 검색으로 정했으므로 그 자체가 검색 품질의 증거가 될 수 없다. ``self_valid_rank``는 채우지 않고
  검색 순위·점수는 ``source_meta_json.match.hits``에만 남긴다(검수 화면 참고용).
- 모든 항목은 review_status 기본값(pending)으로 들어간다. 사람이 검수·승인해야 골드셋을 확정할 수 있다.
- gold_chunk_ids는 **Qdrant 포인트 ID**다(검색 결과 chunk_id와 같은 값). importer.py와 같은 규칙.
"""

import asyncio
import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.core.config import get_settings
from app.evaluation.dataset.importer import (
    CANDIDATE_TEXT_CHARS,
    MAX_SAVED_CANDIDATES,
    is_no_evidence,
    map_query_type,
)
from app.evaluation.dataset.prompts import (
    GOLD_ANSWER_SYSTEM_PROMPT,
    build_gold_answer_prompt,
)
from app.evaluation.dataset.queryset_reader import QuerysetRow
from app.repositories.evaluation_repository import EvalRepository
from app.utils.log.log import LoggingLogger

logger = LoggingLogger().getLogger(__name__)

# '근거 없음' 유형의 정답 답변을 비워 두면 채점 기준이 없으므로 기본 문구를 넣는다
NO_EVIDENCE_ANSWER = "작업표준 문서에서 찾을 수 없습니다."
# 2026.12.04(sooyeon.choi) 수정 - 검색 호출은 한 번에 하나씩만 한다.
#   Qdrant BM25 sparse 인코딩(qdrant_client 로컬 추론)이 동시 호출에 안전하지 않아
#   병렬로 돌리면 "dictionary changed size during iteration",
#   "Conversion between sparse and regular vectors failed"로 검색이 실패한다.
#   (retrieval_adapter의 _KIWI_EVAL_LOCK과 같은 이유. 동시 실행은 LLM 정답 생성에만 쓴다)
_SEARCH_LOCK = asyncio.Lock()
_JSON_PATTERN = re.compile(r"\{.*\}", re.DOTALL)
MIN_ANSWER_CHARS = 5        # 이보다 짧으면 정답 초안으로 보지 않는다
ANSWER_MAX_TOKENS = 768
ANSWER_CHUNK_CHARS = 1800   # 프롬프트에 넣는 근거 1건의 길이 상한
PROGRESS_STEP = 1           # 한 건마다 진행률 갱신(행이 수백 건이라 부담 없음)


def _hit_meta(chunk_id: str, score: Any, payload: Dict[str, Any], rank: int) -> Dict[str, Any]:
    return {
        "rank": rank,
        "chunk_id": chunk_id,
        "score": round(float(score), 6) if score is not None else None,
        "original_filename": payload.get("original_filename"),
        "section_title": payload.get("section_title"),
        "text": (payload.get("text") or "")[:CANDIDATE_TEXT_CHARS],
    }


async def _search_evidence(
    retriever: Any,
    question: str,
    qdrant_name: str,
    *,
    top_k: int,
    gold_count: int,
) -> Tuple[List[Tuple[str, Dict[str, Any]]], List[Dict[str, Any]]]:
    """질의문으로 검색해 (근거로 쓸 [(chunk_id, payload)], 검색 상위 기록)을 돌려준다."""
    async with _SEARCH_LOCK:
        hits = await retriever.search_rrf(question, top_k, qdrant_name)
    usable = [
        (chunk_id, score, payload)
        for chunk_id, score, payload in hits
        if (payload.get("text") or "").strip()
    ]
    records = [
        _hit_meta(chunk_id, score, payload, rank)
        for rank, (chunk_id, score, payload) in enumerate(usable[:MAX_SAVED_CANDIDATES], start=1)
    ]
    gold = [(chunk_id, payload) for chunk_id, _, payload in usable[:gold_count]]
    return gold, records


def _parse_answer_json(content: str) -> Optional[str]:
    """LLM 응답에서 answer만 꺼낸다. 생성 불가·파싱 실패는 None.

    자동 생성 경로(generator._parse_qa_json)와 같은 형식이지만, 그 모듈을 import하면
    검색기·청크 저장소까지 끌고 오므로 여기서는 answer만 따로 읽는다.
    """
    match = _JSON_PATTERN.search(content or "")
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    answer = (data.get("answer") or "").strip() if isinstance(data, dict) else ""
    return answer if len(answer) >= MIN_ANSWER_CHARS else None


async def _llm_answer(
    llm: Any,
    question: str,
    chunks: Sequence[Dict[str, Any]],
    *,
    backend: str,
) -> Optional[str]:
    """질문 + 근거 본문 → 정답 답변 초안. 실패하면 None(검수에서 사람이 쓴다)."""
    texts = [(chunk.get("text") or "")[:ANSWER_CHUNK_CHARS] for chunk in chunks]
    texts = [text for text in texts if text.strip()]
    if not texts:
        return None
    prompt = build_gold_answer_prompt(
        question,
        texts,
        section_titles=[chunk.get("section_title") or "" for chunk in chunks],
    )
    messages = [
        {"role": "system", "content": GOLD_ANSWER_SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ]
    for attempt in range(2):
        try:
            content = await llm.chat(
                messages,
                temperature=0.2 if attempt == 0 else 0.0,
                max_tokens=ANSWER_MAX_TOKENS,
                backend=backend,
            )
        except Exception as exc:
            logger.warning("[eval-import] 정답 초안 생성 호출 실패: %s", exc)
            return None
        answer = _parse_answer_json(content)
        if answer:
            return answer
    logger.warning("[eval-import] 정답 초안 응답을 읽지 못했습니다(질문 %s자)", len(question))
    return None


def _build_item(
    row: QuerysetRow,
    *,
    status: str,
    chunks: Sequence[Dict[str, Any]],
    chunk_ids: Sequence[str],
    answer: str,
    answer_source: str,
    hits: Sequence[Dict[str, Any]],
    file_info: Dict[str, Any],
    search_meta: Dict[str, Any],
) -> Dict[str, Any]:
    question_type, behavior, tag = map_query_type(row.query_type)
    document_ids: List[str] = []
    for chunk in chunks:
        document_id = chunk.get("document_id")
        if document_id and document_id not in document_ids:
            document_ids.append(document_id)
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
        "match": {
            "status": status,
            "method": "search" if status == "auto_search" else status,
            "answer_source": answer_source,
            "hits": list(hits),
            **search_meta,
        },
    }
    return {
        "question": row.question,
        "gold_answer": answer,
        "gold_chunk_ids": list(chunk_ids),
        "gold_document_ids": document_ids,
        "gold_chunk_texts": [chunk.get("text") or "" for chunk in chunks],
        "question_type": question_type,
        "expected_behavior": behavior,
        "tags": [tag],
        # 근거를 검색으로 정했으므로 검색 순위는 품질 근거가 못 된다(위 주석 참고)
        "self_valid_rank": None,
        "source_meta": source_meta,
        "_status": status,
        "_answer_source": answer_source,
        "_type_label": row.query_type or "(미지정)",
    }


async def _fill_row(
    row: QuerysetRow,
    *,
    retriever: Any,
    llm: Any,
    qdrant_name: str,
    direct_chunks: Dict[str, Dict[str, Any]],
    top_k: int,
    gold_count: int,
    make_answer: bool,
    llm_backend: str,
    file_info: Dict[str, Any],
) -> Dict[str, Any]:
    search_meta = {"top_k": top_k, "gold_count": gold_count}

    # 1) 근거 없음(문서 범위 밖) — 검색하지 않는다
    if is_no_evidence(row.query_type):
        return _build_item(
            row,
            status="no_evidence",
            chunks=[],
            chunk_ids=[],
            answer=row.gold_answer or NO_EVIDENCE_ANSWER,
            answer_source="file" if row.gold_answer else "default",
            hits=[],
            file_info=file_info,
            search_meta={},
        )

    # 2) 청크ID를 직접 적은 행 — 그대로 확정
    if row.chunk_ids:
        chunks = [direct_chunks[cid] for cid in row.chunk_ids if cid in direct_chunks]
        answer, answer_source = row.gold_answer, "file"
        if not answer and make_answer and chunks:
            generated = await _llm_answer(llm, row.question, chunks, backend=llm_backend)
            answer, answer_source = (generated or ""), ("llm" if generated else "none")
        return _build_item(
            row,
            status="confirmed",
            chunks=chunks,
            chunk_ids=[chunk["chunk_id"] for chunk in chunks],
            answer=answer,
            answer_source=answer_source,
            hits=[],
            file_info=file_info,
            search_meta={},
        )

    # 3) 질의문으로 검색해 근거를 찾는다
    gold, hits = await _search_evidence(
        retriever, row.question, qdrant_name, top_k=top_k, gold_count=gold_count
    )
    chunks = [{**payload, "chunk_id": chunk_id} for chunk_id, payload in gold]
    answer, answer_source = row.gold_answer, "file"
    if not answer:
        if make_answer and chunks:
            generated = await _llm_answer(llm, row.question, chunks, backend=llm_backend)
            answer, answer_source = (generated or ""), ("llm" if generated else "none")
        else:
            answer, answer_source = "", "none"
    return _build_item(
        row,
        status="auto_search" if chunks else "unmatched",
        chunks=chunks,
        chunk_ids=[chunk["chunk_id"] for chunk in chunks],
        answer=answer,
        answer_source=answer_source,
        hits=hits,
        file_info=file_info,
        search_meta=search_meta,
    )


def summarize(items: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """등록 결과 요약. 키 이름은 근거 표기 방식(importer.summarize)과 맞춰 화면 패널을 공유한다."""
    status_counts: Dict[str, int] = {}
    answer_counts: Dict[str, int] = {}
    types: Dict[str, int] = {}
    for item in items:
        status_counts[item["_status"]] = status_counts.get(item["_status"], 0) + 1
        answer_counts[item["_answer_source"]] = answer_counts.get(item["_answer_source"], 0) + 1
        types[item["_type_label"]] = types.get(item["_type_label"], 0) + 1
    return {
        "mode": "auto_fill",
        "total": len(items),
        "matched": status_counts.get("auto_search", 0),   # 검색으로 근거를 채운 건수
        "matched_weak": 0,
        "confirmed": status_counts.get("confirmed", 0),
        "unmatched": status_counts.get("unmatched", 0),
        "no_evidence": status_counts.get("no_evidence", 0),
        "document_not_found": 0,
        "answer_llm": answer_counts.get("llm", 0),
        "answer_file": answer_counts.get("file", 0),
        "answer_missing": answer_counts.get("none", 0),
        "types": types,
    }


def create_dataset_shell(
    *,
    name: str,
    collection: Dict[str, Any],
    parsed: Any,
    filename: str,
    sha256: str,
    created_by: Optional[str],
) -> int:
    """자동 채움용 빈 데이터셋(status='generating')을 만든다. 항목은 백그라운드에서 채운다."""
    settings = get_settings()
    gen_config = {
        "source": "import",  # 자동 생성(LLM) 데이터셋과 구분하는 표시
        "import": {
            "filename": filename,
            "sha256": sha256,
            "mode": "auto_fill",  # 근거 표기 매칭 방식과 구분
            "rows": len(parsed.rows),
            "top_k": settings.eval_import_auto_fill_top_k,
            "gold_count": settings.eval_import_auto_fill_gold_count,
            "answer_llm": settings.eval_import_auto_fill_answer,
            "columns": parsed.columns,
            "imported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
    }
    return EvalRepository().create_imported_dataset(
        name=name,
        collection_id=int(collection["collection_id"]),
        gen_config=gen_config,
        created_by=created_by,
        items=[],
        status="generating",
        progress_total=len(parsed.rows),
    )


async def run_auto_fill(
    dataset_id: int,
    rows: Sequence[QuerysetRow],
    *,
    qdrant_name: str,
    file_info: Dict[str, Any],
    llm_backend: str = "vllm",
    retriever: Any = None,
    llm: Any = None,
) -> Dict[str, Any]:
    """데이터셋(status='generating')에 자동 채움 결과를 넣고 'review'로 바꾼다.

    retriever·llm은 테스트에서 주입한다(기본값은 운영 검색기·LLM).
    """
    settings = get_settings()
    repo = EvalRepository()
    top_k = settings.eval_import_auto_fill_top_k
    gold_count = min(settings.eval_import_auto_fill_gold_count, top_k)
    make_answer = settings.eval_import_auto_fill_answer
    concurrency = max(1, settings.eval_import_auto_fill_concurrency)

    # 지연 import — 평가 패키지 부분 배포에서도 라우터가 뜨도록(이 패키지의 다른 모듈과 같은 방식)
    from app.repositories.eval_batch_repository import EvalBatchRepository

    if retriever is None:
        from app.evaluation.adapters.retrieval_adapter import EvalRetriever

        retriever = EvalRetriever()
    if llm is None:
        from app.evaluation.adapters.llm_adapter import EvalLLM

        llm = EvalLLM()

    direct_ids = sorted({chunk_id for row in rows for chunk_id in row.chunk_ids})
    direct_chunks: Dict[str, Dict[str, Any]] = {}
    if direct_ids:
        for chunk_id, chunk in EvalBatchRepository().chunks_by_ids(direct_ids).items():
            # DB 조회 결과의 본문 키(chunk_text)를 검색 결과와 같은 키(text)로 맞춘다
            direct_chunks[chunk_id] = {
                **chunk,
                "chunk_id": chunk_id,
                "text": chunk.get("chunk_text") or "",
            }

    items: List[Dict[str, Any]] = []
    done = 0
    total = len(rows)
    # 행 순서를 유지하려고 concurrency 크기 묶음으로 처리하고, 묶음 안에서만 동시에 돌린다
    for start in range(0, total, concurrency):
        batch = rows[start : start + concurrency]
        results = await asyncio.gather(
            *[
                _fill_row(
                    row,
                    retriever=retriever,
                    llm=llm,
                    qdrant_name=qdrant_name,
                    direct_chunks=direct_chunks,
                    top_k=top_k,
                    gold_count=gold_count,
                    make_answer=make_answer,
                    llm_backend=llm_backend,
                    file_info=file_info,
                )
                for row in batch
            ],
            return_exceptions=True,
        )
        for row, result in zip(batch, results):
            if isinstance(result, BaseException):
                logger.error(
                    "[eval-import] 자동 채움 실패 dataset=%s row=%s: %s",
                    dataset_id, row.row_no, result,
                )
                result = _build_item(
                    row,
                    status="unmatched",
                    chunks=[],
                    chunk_ids=[],
                    answer=row.gold_answer,
                    answer_source="file" if row.gold_answer else "none",
                    hits=[],
                    file_info=file_info,
                    search_meta={"error": str(result)[:200]},
                )
            items.append(result)
            repo.insert_qa_item(
                dataset_id=dataset_id,
                question=result["question"],
                gold_answer=result["gold_answer"],
                gold_chunk_ids=result["gold_chunk_ids"],
                gold_document_ids=result["gold_document_ids"],
                gold_chunk_texts=result["gold_chunk_texts"],
                question_type=result["question_type"],
                self_valid_rank=result["self_valid_rank"],
                source_meta=result["source_meta"],
                expected_behavior=result["expected_behavior"],
                tags=result["tags"],
            )
            done += 1
        repo.update_dataset_progress(dataset_id, done, total)

    summary = summarize(items)
    summary["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    repo.update_dataset_import_summary(dataset_id, summary)
    repo.update_dataset_status(dataset_id, "review")
    logger.info(
        "[eval-import] 자동 채움 완료 dataset=%s rows=%s 검색근거=%s 확정=%s 못찾음=%s 정답LLM=%s",
        dataset_id, summary["total"], summary["matched"], summary["confirmed"],
        summary["unmatched"], summary["answer_llm"],
    )
    return summary


async def _run_auto_fill_task(dataset_id: int, rows: Sequence[QuerysetRow], **kwargs: Any) -> None:
    try:
        await run_auto_fill(dataset_id, rows, **kwargs)
    except Exception as exc:
        logger.error("[eval-import] 자동 채움 오류 dataset=%s: %s", dataset_id, exc)
        EvalRepository().update_dataset_status(dataset_id, "failed", str(exc)[:500])


def start_auto_fill(
    dataset_id: int,
    rows: Sequence[QuerysetRow],
    *,
    qdrant_name: str,
    file_info: Dict[str, Any],
    llm_backend: str = "vllm",
) -> None:
    """이벤트 루프에 자동 채움 태스크를 등록한다(라우터에서 호출). 생성 경로와 같은 방식."""
    asyncio.create_task(
        _run_auto_fill_task(
            dataset_id,
            rows,
            qdrant_name=qdrant_name,
            file_info=file_info,
            llm_backend=llm_backend,
        )
    )
