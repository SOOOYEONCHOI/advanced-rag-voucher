# -*- coding: utf-8 -*-
"""흐름도 보강 적용 전/후 답변 비교 — 질문 실행 + 엑셀 기록 (2026.12.01(sooyeon.choi) 추가 - R3-4, D-24).

양식 `docs/design/흐름도보강_답변비교_양식_v0.1.xlsx`의 [답변비교] 탭을 읽어 질문마다 운영과 같은 RAG 그래프를
실행하고 **[전] 또는 [후] 칸**(답변 생성일시·답변·문맥 흐름청크 수·메모)을 채운다. 판정은 사람이 드롭다운으로 고른다.

- 운영 챗봇과 같은 경로: `app.evaluation.adapters.rag_pipeline_adapter.EvalRagPipeline`(그래프 in-process).
  질의 기록(tb_query_logs)을 남기지 않아 통계를 오염시키지 않는다.
- 설정은 바꾸지 않는다. **적용 전/후 전환은 사람이 `.env`를 고치고 백엔드를 다시 띄운 뒤 이 스크립트를 다시 돌린다**
  (`FLOWCHART_GEOM_ENABLED`는 재등록까지 필요하다).
- [시험조건] 탭의 해당 열에 실행 일시와 현재 설정값을 함께 적는다(`--no-conditions`로 끔).
- 이미 값이 있는 칸은 덮어쓰지 않는다(`--overwrite`로 덮어씀).
- 화면·엑셀에 남기는 청크 정보는 키(`시트:종류:블록`)뿐이다. 청크 문구는 남기지 않는다(절대 규칙 3).

사용법 (adrag_backend 폴더에서, dev 백엔드와 같은 .env로)
    python scripts/compare_flow_answers.py --collection <대화주제> --phase before --dry-run
    python scripts/compare_flow_answers.py --collection <대화주제> --phase before
    #   .env에서 FLOWCHART_GEOM_ENABLED=true (+ 재등록), FLOW_CHUNK_FILTER_ENABLED=true 로 바꾼 뒤
    python scripts/compare_flow_answers.py --collection <대화주제> --phase after
    python scripts/compare_flow_answers.py --collection <대화주제> --phase after --only F02,R14
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

DEFAULT_XLSX = BACKEND_ROOT.parent / "docs" / "design" / "흐름도보강_답변비교_양식_v0.2.xlsx"
SHEET = "답변비교"
CONDITION_SHEET = "시험조건"
EXAMPLE_IDS = {"예시", "example"}
FLOW_CONTENT_TYPES = ("flow_overview", "flow_branch")
PHASE_PREFIX = {"before": "[전]", "after": "[후]"}
# --kinds → [답변비교] '구분' 값의 앞머리 (흐름 질문 / 교차 질문 / 무관 질문(회귀))
KIND_PREFIX = {"all": "", "flow": "흐름", "cross": "교차", "regression": "무관"}
CONDITION_COLUMN = {"before": 3, "after": 4}        # C열 = 적용 전, D열 = 적용 후
DATE_FMT = "yyyy-mm-dd hh:mm"

# [시험조건] 탭에 자동으로 적는 설정(표의 항목 이름 → settings 속성)
CONDITION_KEYS = (
    ("FLOWCHART_GEOM_ENABLED", "flowchart_geom_enabled"),
    ("FLOWCHART_APPEND_STAGE_FLOW", "flowchart_append_stage_flow"),
    ("FLOWCHART_IMAGE_ENABLED", "flowchart_image_enabled"),
    ("EXCEL_VLM_ENABLED", "excel_vlm_enabled"),
    ("FLOW_CHUNK_FILTER_ENABLED", "flow_chunk_filter_enabled"),
    ("FLOW_CHUNK_FILTER_MODE", "flow_chunk_filter_mode"),
    ("FLOW_CHUNK_FILTER_KEYWORDS", "flow_chunk_filter_keywords"),
)


def column_map(sheet) -> dict[str, int]:
    """머리글 이름 → 열 번호(1-based). 열 순서가 바뀌어도 이름으로 찾는다."""
    return {
        str(cell.value).strip(): cell.column
        for cell in sheet[1] if cell.value not in (None, "")
    }


def need(columns: dict[str, int], name: str) -> int:
    if name not in columns:
        raise SystemExit(f"[답변비교] 탭에 '{name}' 열이 없습니다. 양식을 확인하세요.")
    return columns[name]


def flow_chunk_keys(context_chunks: Iterable[dict]) -> list[str]:
    """문맥 청크 중 흐름 청크(flow_overview·flow_branch)의 키 목록(청크 문구 아님)."""
    keys = []
    for chunk in context_chunks or []:
        meta = (chunk or {}).get("metadata") or {}
        kind = meta.get("content_type") or meta.get("chunk_type") or meta.get("block_type")
        if str(kind or "").lower() in FLOW_CONTENT_TYPES:
            keys.append(str(meta.get("source_key") or meta.get("chunk_key") or kind))
    return keys


def auto_memo(result: dict[str, Any]) -> str:
    """메모 칸에 남길 자동 기록 — 숫자와 청크 키만."""
    context_chunks = result.get("context_chunks") or []
    keys = flow_chunk_keys(context_chunks)
    parts = [f"자동: 문맥 {len(context_chunks)}개(흐름 {len(keys)})"]
    latency = result.get("latency_ms")
    if isinstance(latency, (int, float)):
        parts.append(f"응답 {latency / 1000:.1f}s")
    if keys:
        parts.append("흐름 청크 " + ", ".join(keys))
    outcome = result.get("outcome_code")
    if outcome and outcome != "success":
        parts.append(f"결과코드 {outcome}")
    return " · ".join(parts)


def make_runner(collection: str, rerank_top_k: int) -> Callable[[str], dict[str, Any]]:
    """질문 하나를 운영과 같은 RAG 그래프로 실행한다(무거운 의존성은 여기서만 가져온다)."""
    from app.evaluation.adapters.rag_pipeline_adapter import EvalRagPipeline

    pipeline = EvalRagPipeline()

    def run(question: str) -> dict[str, Any]:
        return asyncio.run(pipeline.run(question, collection_name=collection, rerank_top_k=rerank_top_k))

    return run


def targets(sheet, columns: dict[str, int], only: Optional[set[str]], kinds: str) -> list[tuple[int, str, str, str]]:
    """(행 번호, 질문ID, 구분, 질문) 목록. 예시 행과 빈 행은 뺀다."""
    id_col, kind_col, q_col = need(columns, "질문ID"), need(columns, "구분"), need(columns, "질문")
    wanted = KIND_PREFIX.get(kinds)
    rows = []
    for row in range(2, sheet.max_row + 1):
        qid = str(sheet.cell(row, id_col).value or "").strip()
        question = str(sheet.cell(row, q_col).value or "").strip()
        kind = str(sheet.cell(row, kind_col).value or "").strip()
        if not question or qid.lower() in EXAMPLE_IDS:
            continue
        if only and qid not in only:
            continue
        if wanted and not kind.startswith(wanted):
            continue
        rows.append((row, qid, kind, question))
    return rows


def fill_conditions(workbook, phase: str, started: datetime, collection: str) -> int:
    """[시험조건] 탭의 해당 열에 실행 일시와 현재 설정값을 적는다. 적은 칸 수를 돌려준다."""
    if CONDITION_SHEET not in workbook.sheetnames:
        return 0
    from app.core.config import get_settings

    settings = get_settings()
    sheet = workbook[CONDITION_SHEET]
    column = CONDITION_COLUMN[phase]
    values = {name: str(getattr(settings, attr, "")) for name, attr in CONDITION_KEYS}
    values["실행 일시"] = started.strftime("%Y-%m-%d %H:%M")
    values["대화 주제(컬렉션)"] = collection
    written = 0
    for row in range(1, sheet.max_row + 1):
        name = str(sheet.cell(row, 2).value or "").strip()
        if name in values:
            sheet.cell(row, column).value = values[name]
            written += 1
    return written


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="흐름도 보강 적용 전/후 답변 비교 기록")
    parser.add_argument("--collection", required=True, help="대화 주제(컬렉션) 이름")
    parser.add_argument("--phase", choices=("before", "after"), required=True, help="before=[전] 칸, after=[후] 칸")
    parser.add_argument("--xlsx", default=str(DEFAULT_XLSX), help=f"기록할 엑셀 (기본: {DEFAULT_XLSX.name})")
    parser.add_argument("--out", default="", help="다른 파일로 저장(기본: 원본에 덮어 저장)")
    parser.add_argument("--kinds", choices=("all", "flow", "cross", "regression"), default="all",
                        help="질문 묶음(flow=흐름, cross=교차, regression=무관)")
    parser.add_argument("--only", default="", help="질문ID 목록(쉼표). 예: F02,X07,R06")
    parser.add_argument("--rerank-top-k", type=int, default=5, help="citation_limit(기본 5)")
    parser.add_argument("--overwrite", action="store_true", help="이미 적힌 칸도 덮어쓴다")
    parser.add_argument("--no-conditions", action="store_true", help="[시험조건] 탭을 건드리지 않는다")
    parser.add_argument("--dry-run", action="store_true", help="질문 목록만 보여 주고 끝낸다(호출·저장 없음)")
    args = parser.parse_args(argv)

    from openpyxl import load_workbook

    path = Path(args.xlsx)
    if not path.is_file():
        raise SystemExit(f"엑셀을 찾을 수 없습니다: {path}")
    workbook = load_workbook(path)          # 수식 유지(data_only=False)
    if SHEET not in workbook.sheetnames:
        raise SystemExit(f"'{SHEET}' 탭이 없습니다: {path}")
    sheet = workbook[SHEET]
    columns = column_map(sheet)
    prefix = PHASE_PREFIX[args.phase]
    date_col = need(columns, f"{prefix} 답변 생성일시")
    answer_col = need(columns, f"{prefix} 답변(붙여넣기)")
    count_col = need(columns, f"{prefix} 문맥 흐름청크 수")
    memo_col = need(columns, f"{prefix} 메모")

    only = {q.strip() for q in args.only.split(",") if q.strip()}
    rows = targets(sheet, columns, only, args.kinds)
    if not rows:
        raise SystemExit("실행할 질문이 없습니다(--only·--kinds 확인).")

    print(f"대상 {len(rows)}개 · {prefix} 칸 · 컬렉션={args.collection} · 파일={path.name}")
    for row, qid, kind, question in rows:
        print(f"  {qid:>4} [{kind}] {question}")
    if args.dry_run:
        print("--dry-run: 호출하지 않고 끝냅니다.")
        return 0

    started = datetime.now()
    run = make_runner(args.collection, args.rerank_top_k)
    done = skipped = failed = 0
    for row, qid, kind, question in rows:
        if not args.overwrite and sheet.cell(row, answer_col).value not in (None, ""):
            print(f"  {qid}: 이미 기록됨 — 건너뜀(--overwrite로 덮어쓰기)")
            skipped += 1
            continue
        asked = datetime.now()
        try:
            result = run(question)
        except Exception as exc:                     # 한 질문이 실패해도 나머지는 계속
            sheet.cell(row, date_col).value = asked
            sheet.cell(row, date_col).number_format = DATE_FMT
            sheet.cell(row, memo_col).value = f"자동: 실행 실패({type(exc).__name__})"
            print(f"  {qid}: 실패 {type(exc).__name__}")
            failed += 1
            continue
        keys = flow_chunk_keys(result.get("context_chunks"))
        sheet.cell(row, date_col).value = asked
        sheet.cell(row, date_col).number_format = DATE_FMT
        sheet.cell(row, answer_col).value = result.get("answer") or ""
        sheet.cell(row, count_col).value = len(keys)
        sheet.cell(row, memo_col).value = auto_memo(result)
        print(f"  {qid}: 기록(문맥 흐름청크 {len(keys)}개)")
        done += 1

    conditions = 0 if args.no_conditions else fill_conditions(workbook, args.phase, started, args.collection)
    out = Path(args.out) if args.out else path
    workbook.save(out)
    print(f"저장: {out} · 기록 {done} · 건너뜀 {skipped} · 실패 {failed} · 시험조건 {conditions}칸")
    print("판정(드롭다운)은 사람이 채웁니다. 요약 탭은 엑셀에서 열면 계산됩니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
