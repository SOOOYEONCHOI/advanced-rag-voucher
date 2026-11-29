"""흐름도 확인용 md(mermaid) (2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강, R3-4·D-08).

excel_ingest의 md는 고치지 않고 같은 폴더에 ``flow_<시트>.md``를 따로 쓴다(설계 v0.2 §9.3).
선 모양: XML 확정 = 실선(``-->``), 좌표 보강 = 굵은 선(``==>``), VLM = 점선(``-.->``). 공정단계별로 묶는다.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.ingest.excel_vlm.flowchart.decide import needs_vlm, remaining_items

_ARROWS = {"xml": "-->", "geom": "==>", "vlm": "-.->"}


def _label(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text.replace('"', "'").replace("[", "(").replace("]", ")")[:60]


def _node(node: dict[str, Any]) -> str:
    nid, text = f"n{node['id']}", f"{node['id']}: {_label(node.get('text', ''))}"
    geom = node.get("geom")
    if geom == "flowChartDecision":
        return f'{nid}{{"{text}"}}'
    if geom == "roundRect":
        return f'{nid}(["{text}"])'
    return f'{nid}["{text}"]'


def to_mermaid(graph: dict[str, Any]) -> str:
    lines = ["flowchart TD"]
    by_stage: dict[Any, list[dict[str, Any]]] = {}
    for node in graph.get("nodes") or []:
        by_stage.setdefault(node.get("stage_no"), []).append(node)
    for stage_no in sorted(by_stage, key=lambda s: (s is None, s or 0)):
        members = by_stage[stage_no]
        if stage_no is None:
            lines.extend(f"  {_node(n)}" for n in members)
            continue
        title = _label(members[0].get("stage") or "")
        lines.append(f'  subgraph s{stage_no}["{stage_no}. {title}"]')
        lines.extend(f"    {_node(n)}" for n in members)
        lines.append("  end")
    for edge in graph.get("edges") or []:
        arrow = _ARROWS.get(edge.get("source"), "-->")
        label = f"|{edge['label']}|" if edge.get("label") else ""
        lines.append(f"  n{edge['from']} {arrow}{label} n{edge['to']}")
    return "\n".join(lines)


def to_markdown(sheet_name: str, graph: dict[str, Any]) -> str:
    geom = graph.get("geom") or {}
    need, reason = needs_vlm(graph)
    items = remaining_items(graph)
    counts = {
        "노드": len(graph.get("nodes") or []),
        "연결(XML)": sum(1 for e in graph.get("edges") or [] if e.get("source") == "xml"),
        "연결(좌표)": sum(1 for e in graph.get("edges") or [] if e.get("source") == "geom"),
        "연결(VLM)": sum(1 for e in graph.get("edges") or [] if e.get("source") == "vlm"),
        "미해결 선(보강 전→후)": f"{geom.get('unresolved_before', '-')} → {len(items['unresolved_connectors'])}",
        "연결 없는 노드": len(items["isolated_nodes"]),
        "분기 부족 판단 노드": len(items["decisions_missing_branch"]),
        "OK/NG 라벨 부착": f"{geom.get('labels_attached', 0)} / {geom.get('labels_total', 0)}",
        "공정단계 재매핑": geom.get("stage_changed", 0),
        "방향 추정 선(화살표 없음)": geom.get("direction_assumed", 0),
        "VLM 필요": f"{'예' if need else '아니오'} ({reason})",
        "좌표 보강 시간(ms)": geom.get("geom_ms", "-"),
    }
    table = "\n".join(f"| {k} | {v} |" for k, v in counts.items())
    unresolved = "\n".join(
        f"- 선 {u.get('connector')} (위치 {u.get('range')}, 시작 {u.get('from') or '-'} / 끝 {u.get('to') or '-'})"
        for u in graph.get("unresolved_connectors") or []
    ) or "- 없음"
    return (
        f"# 흐름도 확인 — {sheet_name}\n\n"
        "> 실선 = XML 확정, 굵은 선 = 좌표 보강, 점선 = VLM. 노드 이름 앞 숫자는 도형 ID.\n"
        "> 검수 전 결과다(D-08: 1차 검수는 이 md로 한다).\n\n"
        f"| 항목 | 값 |\n|---|---|\n{table}\n\n"
        f"```mermaid\n{to_mermaid(graph)}\n```\n\n"
        f"## 남은 미해결 선\n{unresolved}\n"
    )


def write_markdown(out_dir: str | Path, sheet_name: str, graph: dict[str, Any]) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|\s]+', "_", sheet_name).strip("_") or "sheet"
    path = out / f"flow_{safe}.md"
    path.write_text(to_markdown(sheet_name, graph), encoding="utf-8")
    return path
