"""공정단계 이름 매칭 — 노드 문구에 단계 이름이 들어 있으면 그 단계로 (2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강, R3-4).

3단계 실험에서 위치 기준 매핑(XML·좌표)은 도형이 표 행과 어긋난 구간(샘플 4~8단계)에서 틀렸고, VLM이 맞힌 단계는
대부분 노드 문구에 단계 이름이 그대로 들어 있는 경우였다. 이것은 VLM 없이 결정적으로 정할 수 있다.
- 비교: 공백·기호를 뺀 소문자. 단계 이름(공정단계 셀 전체, 줄바꿈 포함)이 ``min_len``자 이상이고 노드 문구에 들어 있으면
  후보. 가장 긴 이름을 고른다. 셀 첫 줄만 쓰면 "Set up / 준비"가 "Set up"이 되어 "Set up 완료"까지 끌려온다.
- 제한: 노드가 속한 도형 묶음(``block``)이 걸친 행과 겹치는 단계만(짧은 공통어 "완료" 등이 다른 묶음으로 끌고 가는 것 방지).
입력 그래프는 바꾸지 않고 사본을 돌려준다.
"""
from __future__ import annotations

import copy
import re
from typing import Any

_A1_ROWS = re.compile(r"[A-Z]+(\d+)(?::[A-Z]+(\d+))?")


def normalize(text: str) -> str:
    return re.sub(r"[\W_]+", "", (text or "").lower())


def block_stages(nodes: list[dict[str, Any]], steps: list[dict[str, Any]]) -> dict[int, set[int]]:
    """도형 묶음 → 그 묶음 노드들이 걸친 행과 겹치는 공정단계 번호."""
    spans: dict[int, list[int]] = {}
    for node in nodes:
        m = _A1_ROWS.fullmatch(node.get("range") or "")
        if node.get("block") is None or not m:
            continue
        r1, r2 = int(m[1]), int(m[2] or m[1])
        span = spans.setdefault(node["block"], [r1, r2])
        span[0], span[1] = min(span[0], r1), max(span[1], r2)
    return {block: {s["no"] for s in steps if s["rows"][0] <= hi and lo <= s["rows"][1]}
            for block, (lo, hi) in spans.items()}


def match_stages_by_name(graph: dict[str, Any], steps: list[dict[str, Any]], *, min_len: int = 3) -> tuple[dict[str, Any], int]:
    """(사본, 바꾼 노드 수). 바꾼 노드: ``stage_no``·``stage``, ``stage_no_xml``(처음 값), ``stage_source="name"``."""
    out = copy.deepcopy(graph)
    titles = [(s["no"], s.get("title") or "", normalize((s.get("fields") or {}).get("공정단계") or s.get("title") or ""))
              for s in steps]
    titles = [t for t in titles if len(t[2]) >= min_len]
    nodes = out.get("nodes") or []
    allowed = block_stages(nodes, steps)
    changed = 0
    for node in nodes:
        text = normalize(node.get("text"))
        hits = [t for t in titles if t[2] in text]
        limit = allowed.get(node.get("block"))
        if limit:
            hits = [t for t in hits if t[0] in limit]
        if not hits:
            continue
        no, title, _ = max(hits, key=lambda t: len(t[2]))
        if no != node.get("stage_no"):
            node.setdefault("stage_no_xml", node.get("stage_no"))
            node["stage_no"], node["stage"], node["stage_source"] = no, title, "name"
            changed += 1
    return out, changed
