"""L2 VLM 필요 여부 판정 (2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강, R3-4).

2026.11.26(sooyeon.choi) 수정 - 3단계 결정(A안, 보고서 flowchart-vlm-3.md §6-1): **좌표로 못 찾은 선이 남았을 때만**
VLM을 부른다. 선이 없는 판단 노드·고립 노드·미부착 라벨만 남은 경우는 그림에 근거가 없어 VLM이 추측만 하므로 부르지 않는다
(근거 문자열에는 남은 건수를 모두 적어 확인용 md·로그에서 볼 수 있게 한다).
"""
from __future__ import annotations

from typing import Any

from app.ingest.excel_vlm.flowchart.geometry import DECISION_GEOMS


def remaining_items(graph: dict[str, Any]) -> dict[str, Any]:
    """VLM에 물어볼 남은 항목(노드 ID 기준)."""
    nodes = graph.get("nodes") or []
    edges = graph.get("edges") or []
    out_degree: dict[str, int] = {}
    for e in edges:
        out_degree[e["from"]] = out_degree.get(e["from"], 0) + 1
    decisions = [n["id"] for n in nodes if n.get("geom") in DECISION_GEOMS]
    labels = graph.get("edge_label_shapes") or []
    return {
        "unresolved_connectors": [u.get("connector") for u in graph.get("unresolved_connectors") or []],
        "isolated_nodes": list(graph.get("isolated_nodes") or []),
        "decisions_missing_branch": [d for d in decisions if out_degree.get(d, 0) < 2],
        "labels_unattached": [lb["id"] for lb in labels if not lb.get("attached_to")],
    }


def needs_vlm(graph: dict[str, Any]) -> tuple[bool, str]:
    """(VLM 필요 여부, 근거 문자열)."""
    items = remaining_items(graph)
    parts = [
        f"미연결 {len(items['unresolved_connectors'])}",
        f"고립 {len(items['isolated_nodes'])}",
        f"분기 부족 판단 {len(items['decisions_missing_branch'])}",
        f"미부착 라벨 {len(items['labels_unattached'])}",
    ]
    if items["unresolved_connectors"]:
        return True, "·".join(parts)
    if any(items.values()):
        return False, "no_line_left:" + "·".join(parts)
    return False, "xml_complete"
