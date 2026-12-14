"""일반 엑셀(SOP가 아닌 통합 문서) 표 처리 (2026.12.10 일반 엑셀 자동 분기, F-3-01 / R2-1).

설계: docs/design/엑셀_일반엑셀_분기_설계_v1.0.md

- excel_ingest(추출 규칙)는 수정하지 않는다(절대 규칙 5). parse_workbook 결과의 시트 유형으로 문서를 판정하고,
  general 문서는 ``table_section`` 청크만 이 모듈이 다시 만든다(안내 도형·체크박스·사진 청크는 그대로).
- 청크 dict 모양·content_type·meta.rows는 excel_ingest의 table_section과 같다
  → 사진 연결(excel_images)·긴 청크 분할(excel_chunks)·출처 표시가 수정 없이 동작한다.
"""
from __future__ import annotations

import logging
import re
import warnings
from typing import Any, Optional

import openpyxl
from openpyxl.utils import get_column_letter

from excel_ingest.parser import ParseResult
from excel_ingest.sheet import fmt_value

logger = logging.getLogger(__name__)

PROFILE_SOP = "sop"
PROFILE_GENERAL = "general"
# 하나라도 있으면 SOP 문서로 보고 기존 처리를 그대로 쓴다
SOP_SHEET_TYPES = frozenset({"sop", "flowchart", "register"})

TITLE_MAX_CHARS = 50        # 글자 칸 1개짜리 블록을 다음 표의 제목으로 볼 최대 길이
LABEL_MAX_CHARS = 30        # 머리글 칸으로 볼 최대 길이
HEADER_LABEL_RATIO = 0.8    # 머리글 행: 비어 있지 않은 칸 중 글자 칸 비율
LARGE_SHEET_ROWS = 5000     # 이보다 긴 시트는 경고만 남긴다(행 수 상한은 두지 않음)

_NUMERIC_LIKE = re.compile(r"[\d.\s,%/:+\-]+")   # 숫자·날짜·시각·백분율처럼 보이는 값
_PCT_FORMAT = re.compile(r"0(?:\.(0+))?%")
_THOUSANDS_FORMAT = re.compile(r"#,##0(?:\.(0+))?")
_EMPTY_VALUES = frozenset({"-", "–", "—"})
_LINE_BREAKS = re.compile(r"\s*\n\s*")


def _one_line(v: str) -> str:
    """셀 안 줄바꿈을 공백으로(행 1개 = 청크 본문 1줄)."""
    return _LINE_BREAKS.sub(" ", v).strip()


# ---------------- 문서 판정 ----------------
def detect_profile(ir: dict) -> tuple[str, str]:
    """시트 유형으로 문서 프로필을 정한다. 반환: (sop|general, 판정 근거)."""
    types = [s.get("section_type") for s in ir.get("sections", [])]
    hit = sorted({t for t in types if t in SOP_SHEET_TYPES})
    if hit:
        return PROFILE_SOP, "SOP 시트 유형 있음: " + ", ".join(hit)
    return PROFILE_GENERAL, "SOP·흐름도·관리대장 시트 없음"


# ---------------- 셀 값 ----------------
def fmt_cell(value: Any, number_format: Optional[str]) -> Optional[str]:
    """excel_ingest fmt_value에 백분율·천 단위 표시만 덧붙인다."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        nf = number_format or ""
        pct = _PCT_FORMAT.search(nf)
        if pct:
            decimals = len(pct.group(1) or "")
            return f"{value * 100:.{decimals}f}%"
        thousands = _THOUSANDS_FORMAT.search(nf)
        if thousands:
            decimals = len(thousands.group(1) or "")
            if not decimals and float(value).is_integer():
                return f"{int(value):,}"
            return f"{value:,.{decimals}f}"
    return fmt_value(value)


class _Sheet:
    """병합 셀을 채운 시트 값. values[(행, 열)] = 표시 값, merge_id[(행, 열)] = 병합 번호."""

    def __init__(self, ws):
        self.values: dict[tuple[int, int], str] = {}
        self.merge_id: dict[tuple[int, int], int] = {}
        for row in ws.iter_rows():
            for cell in row:
                if cell.value is None:
                    continue
                text = fmt_cell(cell.value, cell.number_format)
                if text:
                    self.values[(cell.row, cell.column)] = text
        # 병합 범위의 모든 칸에 좌상단 값을 채운다(세로 병합 → 아래 행마다 반복, 가로 병합 → 2단 머리글)
        for no, mr in enumerate(ws.merged_cells.ranges):
            anchor = self.values.get((mr.min_row, mr.min_col))
            for r in range(mr.min_row, mr.max_row + 1):
                for c in range(mr.min_col, mr.max_col + 1):
                    self.merge_id[(r, c)] = no
                    if anchor:
                        self.values[(r, c)] = anchor

    def get(self, r: int, c: int) -> Optional[str]:
        return self.values.get((r, c))

    def same_merge(self, r: int, c1: int, c2: int) -> bool:
        m1 = self.merge_id.get((r, c1))
        return m1 is not None and m1 == self.merge_id.get((r, c2))

    def row_items(self, r: int, c1: int, c2: int) -> list[tuple[int, str]]:
        """가로 병합은 한 번만 넣은 (열, 값) 목록."""
        items = []
        for c in range(c1, c2 + 1):
            v = self.get(r, c)
            if v is None or (c > c1 and self.same_merge(r, c - 1, c)):
                continue
            items.append((c, v))
        return items

    def has_horizontal_merge(self, r: int, c1: int, c2: int) -> bool:
        return any(self.same_merge(r, c, c + 1) for c in range(c1, c2))


def _is_label(v: str) -> bool:
    return len(v) <= LABEL_MAX_CHARS and not _NUMERIC_LIKE.fullmatch(v)


def _is_header_row(sheet: "_Sheet", r: int, c1: int, c2: int) -> bool:
    """비어 있지 않은 칸 2개 이상 + 80% 이상이 글자 칸. 가로 병합 칸(예: 연도 "2026")은 숫자여도 글자 칸으로 센다."""
    items = sheet.row_items(r, c1, c2)
    labels = sum(_is_label(v) or (c < c2 and sheet.same_merge(r, c, c + 1)) for c, v in items)
    return len(items) >= 2 and labels >= len(items) * HEADER_LABEL_RATIO


# ---------------- 표 나누기·머리글 ----------------
def _split_blocks(sheet: _Sheet) -> list[tuple[int, int, int, int]]:
    """빈 행 1개 이상을 경계로 나눈 블록 (r1, r2, c1, c2)."""
    rows: dict[int, list[int]] = {}
    for (r, c) in sheet.values:
        rows.setdefault(r, []).append(c)
    blocks, current = [], []
    for r in sorted(rows):
        if current and r - current[-1] > 1:
            blocks.append(current)
            current = []
        current.append(r)
    if current:
        blocks.append(current)
    out = []
    for block in blocks:
        cols = [c for r in block for c in rows[r]]
        out.append((block[0], block[-1], min(cols), max(cols)))
    return out


def _header_names(sheet: _Sheet, rows: list[int], c1: int, c2: int) -> dict[int, str]:
    """머리글 행(1~2개)으로 열 이름을 만든다. 2단이면 "상위 / 하위", 같은 값(세로 병합)이면 하나만."""
    names: dict[int, str] = {}
    for c in range(c1, c2 + 1):
        parts: list[str] = []
        for r in rows:
            v = _one_line(sheet.get(r, c) or "")
            if v and v not in parts:
                parts.append(v)
        if parts:
            names[c] = " / ".join(parts)
    seen: dict[str, int] = {}
    for c in sorted(names):
        n = names[c]
        seen[n] = seen.get(n, 0) + 1
        if seen[n] > 1:
            names[c] = f"{n}({seen[n]})"
    return names


def _detect_header(sheet: _Sheet, r1: int, r2: int, c1: int, c2: int) -> list[int]:
    """머리글 행 번호 목록(없으면 빈 목록)."""
    if r2 <= r1 or not _is_header_row(sheet, r1, c1, c2):
        return []
    if r1 + 1 < r2 and sheet.has_horizontal_merge(r1, c1, c2) and _is_header_row(sheet, r1 + 1, c1, c2):
        return [r1, r1 + 1]
    return [r1]


def _row_text(sheet: _Sheet, r: int, c1: int, c2: int, names: dict[int, str], key_value: bool) -> str:
    items = [(c, _one_line(v)) for c, v in sheet.row_items(r, c1, c2) if v.strip() not in _EMPTY_VALUES]
    if not items:
        return ""
    if names:
        return "; ".join(f"{names.get(c) or get_column_letter(c) + '열'}: {v}" for c, v in items)
    if key_value and len(items) == 2 and _is_label(items[0][1]):
        return f"{items[0][1]}: {items[1][1]}"
    return " | ".join(v for _, v in items)


# ---------------- 청크 ----------------
def _sheet_chunks(sheet: _Sheet, s_ir: dict, doc_key: str, model: str, chunk_chars: int) -> tuple[list[dict], int]:
    path = f"[{model} > {s_ir['name']}".replace("[ > ", "[")
    base_meta = {"section_type": s_ir.get("section_type"), "revision": None, "excel_profile": PROFILE_GENERAL}
    chunks: list[dict] = []
    table_no = 0

    def add(block_no: int, part: int, title: str, header_line: str, lines: list[tuple[int, str]], first_row: int):
        hdr = f"\n(열: {header_line})" if header_line else ""
        body = "\n".join(t for _, t in lines)
        chunks.append({
            "chunk_id": f"{doc_key}:{s_ir['index']:02d}:table_section:{block_no}.{part}",
            "sheet": s_ir["name"], "content_type": "table_section",
            "text": f"{path} > {title}]{hdr}\n{body}".strip(),
            "meta": {**base_meta, "rows": [first_row, lines[-1][0]]},
        })

    blocks = _split_blocks(sheet)
    pending_title: Optional[tuple[int, str]] = None   # (행, 제목)
    for bi, (r1, r2, c1, c2) in enumerate(blocks):
        first_items = sheet.row_items(r1, c1, c2)
        is_last = bi == len(blocks) - 1
        if r1 == r2 and len(first_items) == 1 and len(first_items[0][1]) <= TITLE_MAX_CHARS and not is_last:
            pending_title = (r1, _one_line(first_items[0][1]))
            continue
        # 빈 행 없이 표 바로 위에 붙은 제목 행(글자 칸 1개)
        if r1 < r2 and len(first_items) == 1 and len(first_items[0][1]) <= TITLE_MAX_CHARS:
            pending_title = (r1, _one_line(first_items[0][1]))
            r1 += 1
            first_items = sheet.row_items(r1, c1, c2)
        # 값이 있는 열이 2개뿐인 블록은 머리글 여부를 가리기 어려워 항상 "라벨: 값" 줄로 쓴다(양식·정보 표)
        key_value = len({c for r in range(r1, r2 + 1) for c, _ in sheet.row_items(r, c1, c2)}) == 2
        header_rows = [] if key_value else _detect_header(sheet, r1, r2, c1, c2)
        names = _header_names(sheet, header_rows, c1, c2) if header_rows else {}
        lines = [(r, t) for r in range(r1 + len(header_rows), r2 + 1)
                 if (t := _row_text(sheet, r, c1, c2, names, key_value))]
        if not lines:   # 머리글만 있는 블록은 머리글을 한 줄로 남긴다
            lines = [(r1, " | ".join(v for _, v in first_items))]
            names = {}
        table_no += 1
        title_row, title = pending_title if pending_title else (r1, f"표 {table_no}")
        pending_title = None
        header_line = " | ".join(names[c] for c in sorted(names))
        part, buf, size, start = 0, [], 0, min(title_row, r1)
        for r, t in lines:
            if buf and size + len(t) + 1 > chunk_chars:
                add(bi, part, title, header_line, buf, start)
                part, buf, size, start = part + 1, [], 0, r
            buf.append((r, t))
            size += len(t) + 1
        if buf:
            add(bi, part, title, header_line, buf, start)
    return chunks, table_no


def rebuild_table_chunks(
    source_path: str,
    result: ParseResult,
    *,
    model: Optional[str] = None,
    chunk_chars: int = 800,
) -> dict[str, int]:
    """general 문서의 table_section 청크를 일반 표 청크로 바꾼다. 반환: 집계(표 수·청크 수)."""
    doc = result.ir.get("doc", {})
    doc_key = doc.get("doc_key") or ""
    model = model if model is not None else (doc.get("model") or "")
    warnings.filterwarnings("ignore", module="openpyxl")
    wb = openpyxl.load_workbook(source_path, data_only=True)
    try:
        new_chunks: list[dict] = []
        table_count = 0
        for s_ir in result.ir.get("sections", []):
            name = s_ir.get("name")
            if s_ir.get("section_type") == "register" or name not in wb.sheetnames:
                continue
            ws = wb[name]
            if not hasattr(ws, "merged_cells"):   # 차트 시트
                continue
            if (ws.max_row or 0) > LARGE_SHEET_ROWS:
                result.warnings.append(f"[일반 엑셀] {name}: {ws.max_row}행 — 큰 시트라 청크가 많습니다")
            chunks, tables = _sheet_chunks(_Sheet(ws), s_ir, doc_key, model or "", max(1, chunk_chars))
            new_chunks.extend(chunks)
            table_count += tables
    finally:
        wb.close()

    order = {s.get("name"): i for i, s in enumerate(result.ir.get("sections", []))}
    kept = [c for c in result.chunks if c.get("content_type") != "table_section"]
    replaced = len(result.chunks) - len(kept)
    # 시트 순서 → 시트 안에서는 표 청크 먼저(excel_ingest build_chunks의 순서와 같음), 안정 정렬
    merged = sorted(
        [(c, 0) for c in new_chunks] + [(c, 1) for c in kept],
        key=lambda item: (order.get(item[0].get("sheet"), len(order)), item[1]),
    )
    result.chunks = [c for c, _ in merged]
    return {"table_count": table_count, "table_chunk_count": len(new_chunks), "replaced_chunk_count": replaced}
