"""docling-parser 원본 응답(JSON)으로 PDF 후처리 단계별 헤더·본문 손실을 측정한다(dev 도구).

2026.12.14(sooyeon.choi) 추가 - docs/design/PDF_후처리_헤더보존_수정계획_v1.0.md Task 7.

사용법 (adrag_backend 디렉터리에서):

    python scripts/check_pdf_postprocess.py <파서 원본 JSON> [--out <폴더>]

원본 JSON은 docling-parser /api/job/{id}/result 응답({"pages": [{"page_no", "markdown"}], "num_pages"}).
표준 출력에는 숫자와 header_path 이름만 쓴다. 원문(단계별 markdown·청크·누락 줄)은 --out 폴더에만 쓴다.
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.parsers.config import ChunkingConfig  # noqa: E402
from app.parsers.loaders.docling_loader import DoclingApiLoader  # noqa: E402
from app.parsers.metadata_extractor import normalize_header_path  # noqa: E402
from app.parsers.processor import DocumentChunkingProcessor  # noqa: E402
from app.parsers.utils.converter import markdown_to_langchain  # noqa: E402

_HEAD_RE = re.compile(r"^\s*(#{1,6})\s+(.*)$")
_ANNEX_IN_PATH = re.compile(r"^별표\s*(\d+)")


_ANNEX_PREFIX = re.compile(r"(?m)^\s*(?:\d+\.\s*)?(?:-\s*)?(?=[■※])")


def _norm(text: str) -> str:
    # 별표 제목 앞 번호·글머리표("8. ", "- ")는 승격 때 떼므로 비교에서 뺀다
    text = _ANNEX_PREFIX.sub("", html.unescape(text))
    return re.sub(r"\s+", "", text).replace("<", "").replace(">", "")


def _body_lines(text: str) -> list[str]:
    """비교 대상 본문 줄: 12자 이상, 헤더·표·주석 아님."""
    out = []
    for line in text.splitlines():
        s = line.strip()
        if len(s) < 12 or _HEAD_RE.match(s) or s.startswith(("|", "<!--")):
            continue
        out.append(s)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="PDF 후처리 단계별 손실 측정")
    ap.add_argument("raw_json", help="docling-parser 원본 응답 JSON")
    ap.add_argument("--out", help="원문 결과를 쓸 폴더(선택)")
    ap.add_argument("--top", type=int, default=15, help="header_path 상위 분포 개수")
    args = ap.parse_args()

    logging.disable(logging.INFO)
    raw = json.loads(Path(args.raw_json).read_text(encoding="utf-8"))
    pages = raw.get("pages", [])
    out_dir = Path(args.out) if args.out else None
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)

    # 0. 원본 헤더
    raw_heads = [
        (p.get("page_no"), m.group(2).strip())
        for p in pages
        for line in (p.get("markdown") or "").splitlines()
        if (m := _HEAD_RE.match(line))
    ]

    # 1. 로더 매핑 → 2. 페이지별 정제·승격
    loader = DoclingApiLoader(host="http://check.invalid")
    md_meta = loader._map_result(raw, "check.pdf", "pdf")
    docs = markdown_to_langchain(md_meta, source_path="check.pdf", extract_header_path=True)
    doc_heads = [m.group(2).strip() for d in docs for line in d.page_content.splitlines() if (m := _HEAD_RE.match(line))]

    docs_text = _norm("\n".join(d.page_content for d in docs))
    mapped_body = [(m["metadata"].get("page"), line) for m in md_meta for line in _body_lines(m["text"])]
    lost_in_docs = [(pg, line) for pg, line in mapped_body if _norm(line)[:40] not in docs_text]

    # 3. 유형 판정 + 청킹
    result = DocumentChunkingProcessor(ChunkingConfig()).process("check.pdf", md_meta=md_meta)
    chunks = result["chunks"]
    chunk_text = _norm("\n".join(c.page_content for c in chunks))
    lost_in_chunks = [(pg, line) for pg, line in mapped_body if _norm(line)[:40] not in chunk_text]

    paths = [normalize_header_path(c.metadata.get("header_path")) for c in chunks]
    meta_titles = {_norm(v) for p in paths for v in p}
    head_in_meta = sum(1 for _, t in raw_heads if _norm(t) and _norm(t) in meta_titles)
    head_in_chunk = sum(1 for _, t in raw_heads if _norm(t) and _norm(t) in chunk_text)

    print(f"pages={len(pages)} raw_headings={len(raw_heads)} normalized_headings={len(doc_heads)}")
    print(f"doc_type={result['doc_type']} chunks={len(chunks)}")
    print(f"body_lines={len(mapped_body)} lost_mapped_to_docs={len(lost_in_docs)} not_in_chunks={len(lost_in_chunks)}")
    print(f"raw_headings_in_chunk_text={head_in_chunk} raw_headings_in_header_path={head_in_meta}")
    print(f"chunks_with_header_path={sum(1 for p in paths if p)}")

    top = Counter(" > ".join(p[:2]) for p in paths if p).most_common(args.top)
    print(f"header_path top{args.top} (앞 2단계):")
    for name, n in top:
        print(f"  {n:4d}  {name}")
    first = Counter(p[0] for p in paths if p)
    supplements = sum(n for k, n in first.items() if k.startswith("부칙"))
    annex_nums = {int(m.group(1)) for p in paths if p and (m := _ANNEX_IN_PATH.match(p[0]))}
    print(f"supplement_chunks={supplements} supplement_blocks={sum(1 for k in first if k.startswith('부칙'))}")
    print(f"annex_numbers={len(annex_nums)} {sorted(annex_nums)}")

    if out_dir:
        (out_dir / "2_docs.md").write_text(
            "\n\n---\n\n".join(f"<!-- page {d.metadata.get('page')} -->\n{d.page_content}" for d in docs),
            encoding="utf-8",
        )
        with open(out_dir / "3_chunks.md", "w", encoding="utf-8") as f:
            for i, (c, p) in enumerate(zip(chunks, paths)):
                f.write(f"## chunk {i} p{c.metadata.get('page_start')} header_path={p} "
                        f"section_title={c.metadata.get('section_title')!r}\n\n{c.page_content}\n\n")
        (out_dir / "lost_mapped_to_docs.tsv").write_text(
            "".join(f"{pg}\t{line}\n" for pg, line in lost_in_docs), encoding="utf-8")
        (out_dir / "not_in_chunks.tsv").write_text(
            "".join(f"{pg}\t{line}\n" for pg, line in lost_in_chunks), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
