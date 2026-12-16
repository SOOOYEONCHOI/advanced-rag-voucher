"""일반 엑셀 자동 분기(D-29) off/auto 비교 — 검색 순위 + 답변 포함 여부 (2026.12.11).

같은 통합 문서를 EXCEL_GENERAL_MODE off / auto로 각각 청크로 만들고(적재·DB 기록 없음),
실제 임베딩 서버로 dense + Kiwi BM25(메모리 계산) RRF 순위를 매긴 뒤, 상위 청크로 vLLM 답변을 만들어
기대 값이 답변에 들어 있는지 본다.

질의셋은 원본 내용을 담으므로 저장소 밖에 둔다(CLAUDE.md 절대 규칙 3). 형식(JSON 목록):
    {"q": 질의, "sheet": 정답 시트, "contains": [정답 청크에 있어야 할 글자], "answer": [답변에 있어야 할 글자], "kind": 분류}
정답 청크 = 같은 시트 + contains가 모두 들어 있는 청크.

사용법 (adrag_backend 폴더에서)
    python scripts/eval_excel_general.py --sample ../Excel_sample.xlsx --queries <질의셋.json> --report <결과.md>
    python scripts/eval_excel_general.py ... --no-answer      # 검색만
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import math
import re
import sys
import time
from collections import Counter
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

RRF_K = 60
ANSWER_PROMPT = (
    "아래 문서 내용만 근거로 질문에 한국어로 짧게 답하세요. 문서에 없으면 '문서에 없음'이라고 답하세요.\n\n"
    "{context}\n\n질문: {question}"
)


def _parse_args():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sample", required=True)
    parser.add_argument("--queries", required=True)
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--chunk-chars", type=int, default=800)
    parser.add_argument("--max-chunk-size", type=int, help="MAX_CHUNK_SIZE 덮어쓰기(0=분할 안 함). 기본: 설정값")
    parser.add_argument("--modes", default="off,auto", help="비교할 모드(쉼표 구분)")
    parser.add_argument("--no-answer", action="store_true", help="답변 생성(vLLM)을 건너뛴다")
    parser.add_argument("--report", help="결과 마크다운 저장 경로(질의 원문이 들어가므로 저장소 밖에)")
    return parser.parse_args()


def _norm(text: str) -> str:
    return re.sub(r"[\s']", "", text or "").lower()


def _build_chunks(sample: str, mode: str, chunk_chars: int, max_chunk_size: int) -> list[dict]:
    from app.ingest.excel_chunks import split_text
    from app.ingest.excel_runner import ExcelIngestOptions, run_excel_ingest

    output = run_excel_ingest(sample, Path(sample).name, f"eval-{mode}", "",
                              options=ExcelIngestOptions(general_mode=mode, general_chunk_chars=chunk_chars))
    chunks = []
    for chunk in output.result.chunks:
        if chunk["content_type"] == "image" or not chunk["text"].strip():
            continue
        for part in split_text(chunk["text"], max_chunk_size) if max_chunk_size else [chunk["text"]]:
            chunks.append({"sheet": chunk["sheet"], "kind": chunk["content_type"], "text": part})
    return chunks


class _Bm25:
    def __init__(self, docs: list[list[str]], k1: float = 1.2, b: float = 0.75):
        self.docs, self.k1, self.b = [Counter(d) for d in docs], k1, b
        self.lens = [len(d) for d in docs]
        self.avg = sum(self.lens) / max(1, len(docs))
        df = Counter(t for d in docs for t in set(d))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: list[str]) -> list[float]:
        out = []
        for tf, ln in zip(self.docs, self.lens):
            s = 0.0
            for t in query:
                if t in tf:
                    s += self.idf[t] * tf[t] * (self.k1 + 1) / (tf[t] + self.k1 * (1 - self.b + self.b * ln / self.avg))
            out.append(s)
        return out


def _ranking(scores: list[float]) -> list[int]:
    return sorted(range(len(scores)), key=lambda i: -scores[i])


def _rrf(*rankings: list[int]) -> list[int]:
    fused: dict[int, float] = {}
    for ranking in rankings:
        for rank, idx in enumerate(ranking, start=1):
            fused[idx] = fused.get(idx, 0.0) + 1.0 / (RRF_K + rank)
    return sorted(fused, key=lambda i: -fused[i])


def _is_gold(chunk: dict, item: dict) -> bool:
    return chunk["sheet"] == item["sheet"] and all(_norm(c) in _norm(chunk["text"]) for c in item["contains"])


async def _answer(settings, question: str, context: str) -> str:
    import httpx

    headers = {"Authorization": f"Bearer {settings.vllm_api_key}"} if settings.vllm_api_key else {}
    payload = {
        "model": settings.vllm_model_name,
        "messages": [{"role": "user", "content": ANSWER_PROMPT.format(context=context, question=question)}],
        "temperature": 0.0, "max_tokens": 300,
    }
    async with httpx.AsyncClient(timeout=settings.vllm_timeout) as client:
        resp = await client.post(f"{settings.vllm_api_url.rstrip('/')}/v1/chat/completions", json=payload, headers=headers)
        resp.raise_for_status()
        text = resp.json()["choices"][0]["message"]["content"] or ""
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()


async def _evaluate(mode: str, chunks: list[dict], queries: list[dict], args, settings, embedder) -> dict:
    import numpy as np

    from app.utils.kiwi_tokenizer import tokenize_corpus, tokenize_query

    vectors = np.array(await embedder.embed_texts([c["text"] for c in chunks]), dtype=float)
    bm25 = _Bm25([tokenize_corpus(c["text"]) for c in chunks])
    rows = []
    for item in queries:
        qv = np.array(await embedder.embed_query(item["q"]), dtype=float)
        dense = _ranking(list(vectors @ qv))
        kiwi = _ranking(bm25.scores(tokenize_query(item["q"])))
        hybrid = _rrf(dense, kiwi)
        gold = [i for i, c in enumerate(chunks) if _is_gold(c, item)]
        rank = next((r for r, i in enumerate(hybrid, start=1) if i in gold), None)
        top = hybrid[:args.top_k]
        context = "\n\n".join(f"[{n}] {chunks[i]['text']}" for n, i in enumerate(top, start=1))
        answer, ok = "", None
        if not args.no_answer:
            answer = await _answer(settings, item["q"], context)
            ok = all(_norm(a) in _norm(answer) for a in item["answer"])
        rows.append({"q": item["q"], "kind": item.get("kind", ""), "rank": rank, "gold_count": len(gold),
                     "context_chars": len(context), "answer": answer, "ok": ok,
                     "top_sheets": [chunks[i]["sheet"] for i in top]})
    n = len(rows)
    in_k = [r for r in rows if r["rank"] and r["rank"] <= args.top_k]
    return {
        "mode": mode, "rows": rows, "chunks": len(chunks),
        "avg_chunk_chars": round(sum(len(c["text"]) for c in chunks) / max(1, len(chunks))),
        "hit1": sum(1 for r in rows if r["rank"] == 1), "hitk": len(in_k),
        "mrr": round(sum(1 / r["rank"] for r in in_k) / n, 3),
        "sheet_top1": sum(1 for r, q in zip(rows, queries) if r["top_sheets"] and r["top_sheets"][0] == q["sheet"]),
        "avg_context": round(sum(r["context_chars"] for r in rows) / n),
        "answer_ok": None if args.no_answer else sum(1 for r in rows if r["ok"]),
        "n": n,
    }


def _report(results: list[dict], args, elapsed: float) -> str:
    k = args.top_k
    lines = [
        f"# 일반 엑셀 off/auto 비교 ({time.strftime('%Y-%m-%d %H:%M')})",
        "",
        f"- 샘플 `{Path(args.sample).name}`, 질의 {results[0]['n']}개, dense + Kiwi BM25 RRF Top-{k}, "
        f"일반 청크 한도 {args.chunk_chars}자, MAX_CHUNK_SIZE {args.max_chunk_size if args.max_chunk_size is not None else '설정값'}, 소요 {elapsed:.0f}초",
        "",
        "| 모드 | 청크 수 | 평균 청크(자) | 정답 Top-1 | 정답 Top-%d | MRR | 1위 시트 일치 | 평균 문맥(자) | 답변 정답 |" % k,
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        ans = "-" if r["answer_ok"] is None else f"{r['answer_ok']}/{r['n']}"
        lines.append(f"| {r['mode']} | {r['chunks']} | {r['avg_chunk_chars']} | {r['hit1']}/{r['n']} | {r['hitk']}/{r['n']} | "
                     f"{r['mrr']} | {r['sheet_top1']}/{r['n']} | {r['avg_context']} | {ans} |")
    lines += ["", "| # | 분류 | 질의 | " + " | ".join(f"{r['mode']} 순위 / 답변" for r in results) + " |",
              "|---|---|---|" + "---|" * len(results)]
    for i, rows in enumerate(zip(*(r["rows"] for r in results)), start=1):
        cells = []
        for row in rows:
            mark = "" if row["ok"] is None else (" ✓" if row["ok"] else " ✗")
            cells.append(f"{row['rank'] or '✗'}{mark} — {row['answer'][:80].replace('|', '/').replace(chr(10), ' ')}")
        lines.append(f"| {i} | {rows[0]['kind']} | {rows[0]['q']} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


async def main() -> int:
    args = _parse_args()
    logging.disable(logging.WARNING)
    from app.clients.embedding_client import EmbeddingClient
    from app.core.config import get_settings

    settings = get_settings()
    embedder = EmbeddingClient(settings)
    queries = json.loads(Path(args.queries).read_text(encoding="utf-8"))
    started = time.perf_counter()
    results = []
    max_chunk_size = args.max_chunk_size if args.max_chunk_size is not None else (getattr(settings, "max_chunk_size", 0) or 0)
    for mode in args.modes.split(","):
        chunks = _build_chunks(args.sample, mode, args.chunk_chars, max_chunk_size)
        results.append(await _evaluate(mode, chunks, queries, args, settings, embedder))
    report = _report(results, args, time.perf_counter() - started)
    print(report)
    if args.report:
        Path(args.report).write_text(report, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
