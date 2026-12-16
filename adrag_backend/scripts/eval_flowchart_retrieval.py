"""흐름도 청크 검색 비교 — 흐름도 보강 끄기/켜기 dense Top-k (2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강, R3-4, 설계 v0.2 §12.4).

샘플 엑셀을 excel_ingest로 두 번 처리(FLOWCHART_GEOM 끄기/켜기)하고, 문서 전체 청크를 설정의 임베딩 서버(EMBEDDING_*)로
임베딩한 뒤 흐름 질문마다 코사인 순위를 비교한다. DB·Qdrant·파일 저장소는 쓰지 않는다(메모리 안에서만 계산).
화면·보고서에는 순위와 청크 키(시트 번호:종류:블록)만 낸다(청크 문구 없음, 절대 규칙 3).
Kiwi BM25 하이브리드는 넣지 않았다(dense만).

2026.11.26(sooyeon.choi) 추가 - 영향 확인(``REGRESSION``): 흐름도와 무관한 질문(dev 질문 기록·기존 평가 질의)의 Top-k가 켜기 전후로
얼마나 바뀌는지(빠진 청크 수, 새로 들어온 흐름 청크 수)를 함께 낸다.

사용법 (adrag_backend 폴더에서)
    python scripts/eval_flowchart_retrieval.py [--sample <파일.xlsx>] [--top-k 5] [--model "NEOCON C2"]
"""
from __future__ import annotations

import argparse
import asyncio
import math
import os
import re
import sys
import warnings
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.clients.embedding_client import EmbeddingClient  # noqa: E402
from app.ingest.excel_chunks import excel_chunks_to_documents  # noqa: E402
from app.ingest.excel_runner import ExcelIngestOptions, run_excel_ingest  # noqa: E402

# (질의, 기대 청크 설명, 기대 source_key 패턴) — 흐름도 시트 번호 02, 판단 노드는 도형 ID
QUERIES = [
    ("중간 검수 NG면 어떻게 돼?", "중간 검수 단계/판단", [r"^02:flow_stage:6$", r"^02:flow_branch:216$"]),
    ("출하 검사에서 NG 나면 어디로 가?", "출하 검사 판단", [r"^02:flow_branch:191$", r"^02:flow_stage:7$"]),
    ("출하 검사 통과하면 다음 공정은?", "출하 검사 판단/해체 포장", [r"^02:flow_branch:191$", r"^02:flow_stage:8$"]),
    ("수입 검사 불합격이면 어떻게 처리해?", "수입 검사 판단 3개", [r"^02:flow_branch:(259|260|261)$", r"^02:flow_stage:1$"]),
    ("Turn On I/O Check 다음에 뭐 해?", "Turn On/성능 Test 단계", [r"^02:flow_stage:(4|5)$"]),
    ("해체 포장 끝나면 다음 작업은?", "해체 & 포장 단계", [r"^02:flow_stage:8$"]),
    ("Set up 준비 단계에서 확인할 것", "Set up 단계", [r"^02:flow_stage:11$"]),
    ("제조 공정 전체 순서 알려줘", "공정 흐름 전체", [r"^02:flow_overview:0", r"^02:summary:0$"]),
]


# 흐름도와 무관한 질문 — 켜기 전후 Top-k가 그대로여야 한다
REGRESSION = [
    "FAN Module 조립 순서를 알려줘",
    "Main Frame 조립 시 주의사항은?",
    "출하 검사 항목을 알려줘",
    "볼트 체결 시 주의사항은?",
    "FAN 모듈 내부 케이블 포설할 때 체크포인트는?",
    "FAN 모듈 REACT FAN 조립 체크포인트 알려줘",
    "도면 스캔본으로 성적서 제출해도 돼?",
    "시료가 5개 넘으면 어떻게 작성해?",
    "재생 FAN 품번?",
    "제습 Rotor 모듈 조립 전체 순서",
    "Rotor 수입검사 항목은?",
    "8계통 Check Sheet 점검 항목",
    "Belt Tension 기준은?",
    "전장 BOX 사전 검수 항목",
    "중간 검수 성적서 작성 방법",
    "수량 파악 및 자재 이동 작업 순서",
]


def _cos(a, b) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot / ((math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))) or 1.0)


def _rank(order: list[str], patterns: list[str]) -> int | None:
    for i, key in enumerate(order, 1):
        if any(re.search(p, key) for p in patterns):
            return i
    return None


async def _run(sample: Path, model: str | None, top_k: int) -> None:
    settings = get_settings()
    client = EmbeddingClient(settings)
    query_vectors = await client.embed_queries([q for q, _, _ in QUERIES])
    regression_vectors = await client.embed_queries(REGRESSION)
    results, tops = {}, {}
    for label, geom in (("끔", False), ("켬", True)):
        output = run_excel_ingest(str(sample), sample.name, f"eval-{label}", "", model=model,
                                  options=ExcelIngestOptions(flowchart_geom=geom))
        docs = excel_chunks_to_documents(output.result.chunks, max_chunk_size=settings.max_chunk_size or 0)
        vectors = await client.embed_texts([d.page_content for d in docs])
        keys = [f"{d.metadata['source_key']}" + (f"#{d.metadata['part_no']}" if d.metadata["part_no"] else "") for d in docs]
        rows = []
        for (query, _, patterns), qv in zip(QUERIES, query_vectors):
            order = [keys[i] for i in sorted(range(len(keys)), key=lambda i: -_cos(qv, vectors[i]))]
            rows.append((_rank(order, patterns), order[:top_k]))
        results[label] = (len(docs), rows)
        tops[label] = [[keys[i] for i in sorted(range(len(keys)), key=lambda i: -_cos(qv, vectors[i]))][:top_k]
                       for qv in regression_vectors]
    print(f"| # | 질의 | 기대 | 끔 순위 | 켬 순위 | 켬 Top-{top_k} |\n|---|---|---|---:|---:|---|")
    for i, (query, expected, _) in enumerate(QUERIES):
        off, on = results["끔"][1][i], results["켬"][1][i]
        fmt = lambda r: str(r) if r and r <= top_k else (f"({r})" if r else "✗")  # noqa: E731
        print(f"| {i + 1} | {query} | {expected} | {fmt(off[0])} | {fmt(on[0])} | {'<br>'.join(on[1])} |")
    for label in ("끔", "켬"):
        hits = sum(1 for r, _ in results[label][1] if r and r <= top_k)
        print(f"- {label}: 적재 청크 {results[label][0]}개, Top-{top_k} 적중 {hits}/{len(QUERIES)}")
    print(f"\n## 영향 확인(흐름도와 무관한 질문 {len(REGRESSION)}개, Top-{top_k})\n")
    print("| # | 질의 | 빠진 청크 | 새로 들어온 청크 |\n|---|---|---|---|")
    changed = 0
    for i, query in enumerate(REGRESSION):
        off, on = tops["끔"][i], tops["켬"][i]
        gone, new = [k for k in off if k not in on], [k for k in on if k not in off]
        changed += bool(gone)
        print(f"| {i + 1} | {query} | {'<br>'.join(gone) or '-'} | {'<br>'.join(new) or '-'} |")
    print(f"- Top-{top_k}가 바뀐 질문: {changed}/{len(REGRESSION)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--sample")
    parser.add_argument("--model", default="NEOCON C2")
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()
    sample = Path(args.sample or os.environ.get("NEOCON_SAMPLE_XLSX") or BACKEND_ROOT.parent / "NEOCON_SAMPLE_XLSX.xlsx")
    if not sample.is_file():
        print(f"샘플 파일 없음: {sample}")
        return 2
    warnings.filterwarnings("ignore")
    asyncio.run(_run(sample, args.model or None, args.top_k))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
