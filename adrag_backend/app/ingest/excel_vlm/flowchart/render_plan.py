"""흐름도 렌더링 범위·나누기 계획 (2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강, R3-4).

- 범위: A열 ~ 노드 오른쪽 끝 열, 표 머리글 행 ~ 마지막 공정단계(또는 노드) 행. 공정단계 번호·이름 열(흐름도 왼쪽)이
  보여야 VLM이 노드↔단계를 맞출 수 있다. 흐름도 오른쪽 작업 내용 열은 넣지 않는다(설계 v0.2 §7).
- 나누기는 전체 이미지를 잘라 한다(``app.ingest.excel_vlm.render.split_image``).
"""
from __future__ import annotations

import re
from typing import Any

from excel_ingest.ooxml import col_index, col_letter

_RANGE = re.compile(r"([A-Z]+)(\d+)(?::([A-Z]+)(\d+))?")


def _bounds(a1: str) -> tuple[int, int, int, int] | None:
    m = _RANGE.fullmatch(a1 or "")
    if not m:
        return None
    c1, r1 = col_index(m[1]), int(m[2])
    c2, r2 = (col_index(m[3]), int(m[4])) if m[3] else (c1, r1)
    return r1, c1, r2, c2


def render_bounds(section: dict[str, Any], graph: dict[str, Any]) -> tuple[int, int, int] | None:
    """(시작 행, 끝 행, 끝 열)."""
    boxes = [b for b in (_bounds(n.get("range")) for n in graph.get("nodes") or []) if b]
    if not boxes:
        return None
    steps = section.get("steps") or []
    top = min(b[0] for b in boxes)
    bottom = max(b[2] for b in boxes)
    if steps:
        top = min(top, steps[0]["rows"][0] - 1)   # 표 머리글 행
        bottom = max(bottom, steps[-1]["rows"][1])
    return max(top, 1), bottom, max(b[3] for b in boxes)


def render_range(section: dict[str, Any], graph: dict[str, Any]) -> str | None:
    bounds = render_bounds(section, graph)
    if bounds is None:
        return None
    top, bottom, right = bounds
    return f"A{top}:{col_letter(right)}{bottom}"


# 2026.11.26(sooyeon.choi) 추가 - 흐름도 그림(FLOWCHART_IMAGE_ENABLED): 답변 사진용 구역 나누기
_XDR = "{http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing}"


def _anchor_rows(anchor) -> tuple[int, int] | None:
    start = anchor.find(f"{_XDR}from")
    if start is None:
        return None
    end = anchor.find(f"{_XDR}to")
    r1 = int(start.findtext(f"{_XDR}row")) + 1
    r2 = int(end.findtext(f"{_XDR}row")) + 1 if end is not None else r1
    return r1, max(r1, r2)


def image_segments(drawing_root, graph: dict[str, Any]) -> list[dict[str, Any]]:
    """최상위 도형 묶음(앵커)의 행 범위가 겹치는 것끼리 합친 구역. 노드가 있는 구역만, 위에서 아래로.

    시트 미리보기는 범위 밖 행을 숨기므로, 그룹 도형을 가로지르지 않는 이 구역 경계로 잘라야 도형이 빠지지 않는다
    (샘플: 흐름도 그룹 3개 = 입고~작업 완료 / 출하~Set up / VOC). 열은 노드 왼쪽 끝~오른쪽 끝.
    반환: ``[{"rows": (시작, 끝), "range": "D9:L34", "node_ids": [...]}]``. 노드를 구역에 못 넣으면 빈 목록.
    """
    spans = sorted(r for r in (_anchor_rows(a) for a in drawing_root) if r)
    merged: list[list[int]] = []
    for r1, r2 in spans:
        if merged and r1 <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], r2)
        else:
            merged.append([r1, r2])
    boxes = {n["id"]: _bounds(n.get("range")) for n in graph.get("nodes") or []}
    if not merged or not boxes or any(b is None for b in boxes.values()):
        return []
    left = min(b[1] for b in boxes.values())
    right = max(b[3] for b in boxes.values())
    segments = []
    for r1, r2 in merged:
        ids = [sid for sid, b in boxes.items() if r1 <= b[0] <= r2]
        if ids:
            segments.append({"rows": (r1, r2), "range": f"{col_letter(left)}{r1}:{col_letter(right)}{r2}", "node_ids": ids})
    if sum(len(s["node_ids"]) for s in segments) != len(boxes):
        return []
    return segments
