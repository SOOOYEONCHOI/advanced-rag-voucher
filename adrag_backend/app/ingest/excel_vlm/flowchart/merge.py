"""L5 VLM 답 검증·병합 (2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강, R3-4).

설계 v0.2 §9.1.
- 형식: JSON 파싱 실패 → ``VlmParseError``(``failed:parse``).
- ID: 목록 밖 ID·자기 자신·이미 있는 연결은 버리고 이유별로 센다.
- 앞 단계(XML·좌표) 연결은 덮어쓰지 않는다. 반대되는 답은 ``vlm_conflicts``에만 남긴다.
- 그래프 규칙: 판단 노드가 아닌 곳에서 시작하는 순환을 만들거나, 같은 판단 노드에 같은 라벨이 겹치면 ``confidence=low``.
- 선 근거: 좌표 보강 뒤 끝을 못 찾은 선이 하나도 없으면, VLM이 더한 연결은 그려진 선이 없는 추론이다
  → ``confidence=low``, ``rule=no_line_evidence`` (3단계 실험: 남은 항목의 정답이 "선 없음"인데 그럴듯한 선을 지어냄).
- 공정단계: VLM 값을 ``stage_no``로 쓰고 이전 값은 ``stage_no_xml``(없을 때만)에 둔다. ``stage_source="vlm"``.
  노드가 속한 도형 묶음(``block``)의 노드들이 걸친 행과 겹치는 단계만 받는다(묶음 밖 단계로 넘어가는 답은 버림).
입력 그래프는 바꾸지 않고 사본을 돌려준다.
"""
from __future__ import annotations

import copy
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from app.ingest.excel_vlm.flowchart.geometry import DECISION_GEOMS
from app.ingest.excel_vlm.flowchart.stage_match import block_stages


class VlmParseError(ValueError):
    """VLM 답을 JSON으로 읽지 못함."""


@dataclass
class MergeStats:
    added: int = 0
    dropped: Counter = field(default_factory=Counter)
    conflicts: int = 0
    stage_changed: int = 0
    low_confidence: int = 0
    unknown: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {"added": self.added, "dropped": dict(self.dropped), "conflicts": self.conflicts,
                "stage_changed": self.stage_changed, "low_confidence": self.low_confidence, "unknown": self.unknown}


def parse_json(text: str) -> dict[str, Any]:
    body = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    start, end = body.find("{"), body.rfind("}")
    if start < 0 or end <= start:
        raise VlmParseError("VLM 답에서 JSON을 찾지 못했습니다.")
    try:
        data = json.loads(body[start:end + 1])
    except json.JSONDecodeError as exc:
        raise VlmParseError("VLM 답이 올바른 JSON이 아닙니다.") from exc
    if not isinstance(data, dict):
        raise VlmParseError("VLM 답이 JSON 객체가 아닙니다.")
    return data


def _reachable(edges: list[dict[str, Any]], start: str, goal: str) -> bool:
    nxt: dict[str, list[str]] = {}
    for e in edges:
        nxt.setdefault(e["from"], []).append(e["to"])
    seen, stack = {start}, [start]
    while stack:
        cur = stack.pop()
        if cur == goal:
            return True
        for n in nxt.get(cur, []):
            if n not in seen:
                seen.add(n)
                stack.append(n)
    return False


def merge_vlm(graph: dict[str, Any], answer: dict[str, Any], short_ids: dict[str, str],
              steps: list[dict[str, Any]] | None = None) -> tuple[dict[str, Any], MergeStats]:
    out = copy.deepcopy(graph)
    stats = MergeStats()
    steps = steps or []
    stage_titles = {s["no"]: s.get("title") for s in steps}
    no_line_left = not (graph.get("unresolved_connectors") or [])
    back = {v: k for k, v in short_ids.items()}
    geoms = {n["id"]: n.get("geom") for n in out.get("nodes") or []}
    edges: list[dict[str, Any]] = out.setdefault("edges", [])
    pairs = {(e["from"], e["to"]) for e in edges}

    for item in answer.get("edges") or []:
        if not isinstance(item, dict):
            stats.dropped["format"] += 1
            continue
        src, dst = back.get(str(item.get("from"))), back.get(str(item.get("to")))
        if src is None or dst is None:
            stats.dropped["unknown_id"] += 1
            continue
        if src == dst:
            stats.dropped["self_loop"] += 1
            continue
        if (src, dst) in pairs:
            stats.dropped["duplicate"] += 1
            continue
        if (dst, src) in pairs and geoms.get(src) not in DECISION_GEOMS and geoms.get(dst) not in DECISION_GEOMS:
            stats.dropped["reverses_confirmed"] += 1   # 확정 연결을 뒤집는 답은 받지 않는다
            continue
        label = str(item.get("label") or "").upper()
        confidence = item.get("confidence") if item.get("confidence") in ("high", "medium", "low") else "low"
        edge = {"from": src, "to": dst, "source": "vlm", "verified": False, "confidence": confidence,
                "evidence": str(item.get("evidence") or "")[:200]}
        if label in ("OK", "NG"):
            edge["label"] = label
        # 그래프 규칙
        if geoms.get(src) not in DECISION_GEOMS and _reachable(edges, dst, src):
            edge["confidence"] = "low"
            edge["rule"] = "cycle_not_from_decision"
        if label in ("OK", "NG") and any(e["from"] == src and e.get("label") == label for e in edges):
            edge["confidence"] = "low"
            edge["rule"] = "duplicate_label"
        if no_line_left:
            edge["confidence"] = "low"
            edge["rule"] = "no_line_evidence"
        stats.low_confidence += edge["confidence"] == "low"
        edges.append(edge)
        pairs.add((src, dst))
        stats.added += 1

    conflicts = []
    for item in answer.get("conflicts") or []:
        if isinstance(item, dict) and back.get(str(item.get("from"))) and back.get(str(item.get("to"))):
            conflicts.append({"from": back[str(item["from"])], "to": back[str(item["to"])],
                              "reason": str(item.get("reason") or "")[:200]})
    out["vlm_conflicts"] = conflicts
    stats.conflicts = len(conflicts)

    nodes = {n["id"]: n for n in out.get("nodes") or []}
    allowed = block_stages(list(nodes.values()), steps)
    for item in answer.get("node_stage") or []:
        if not isinstance(item, dict):
            continue
        node = nodes.get(back.get(str(item.get("node")), ""))
        stage = item.get("stage_no")
        if node is None or not isinstance(stage, int) or (stage_titles and stage not in stage_titles):
            stats.dropped["bad_stage"] += 1
            continue
        if node.get("block") in allowed and allowed[node["block"]] and stage not in allowed[node["block"]]:
            stats.dropped["stage_outside_block"] += 1
            continue
        if stage != node.get("stage_no"):
            node.setdefault("stage_no_xml", node.get("stage_no"))
            node["stage_no"] = stage
            node["stage"] = stage_titles.get(stage, node.get("stage"))
            node["stage_source"] = "vlm"
            stats.stage_changed += 1

    out["vlm_unknown"] = [back[u] for u in answer.get("unknown") or [] if back.get(str(u))]
    stats.unknown = len(out["vlm_unknown"])
    connected = {e["from"] for e in edges} | {e["to"] for e in edges}
    out["isolated_nodes"] = [n for n in nodes if n not in connected]
    return out, stats
