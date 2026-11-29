"""L4 흐름도 VLM 프롬프트·답 형식 (2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강, R3-4).

설계 v0.2 §8.3·§8.4. VLM에게 흐름도를 새로 그리게 하지 않는다. XML·좌표로 확정한 연결을 주고
**빠진 연결**, 판단 노드의 분기, 노드↔공정단계만 묻는다. 노드 ID·단계 번호는 JSON 스키마의 enum으로 묶어
목록 밖 값이 나오지 않게 한다(서버가 구조화 출력을 지원할 때). 단계는 위치가 아니라 이름·문구의 뜻으로 맞추게 한다
(샘플 4~8단계는 도형이 표 행과 어긋남, 2단계 보고서).
"""
from __future__ import annotations

import re
from typing import Any

from app.ingest.excel_vlm.client import image_part
from app.ingest.excel_vlm.flowchart.decide import remaining_items

PROMPT_VERSION = "0.3"

_KIND = {"flowChartDecision": "판단", "roundRect": "시작·종료", "flowChartPreparation": "준비"}

SYSTEM = (
    "당신은 제조 공정 흐름도 이미지를 읽어 연결 관계를 확인하는 분석기다. "
    "이미지의 상자에는 [N01] 같은 노드 ID가 찍혀 있다. 반드시 주어진 노드 ID와 공정단계 번호만 쓰고, "
    "새 노드나 문구를 만들지 않는다. 확실하지 않으면 추측하지 말고 unknown에 넣는다. 답은 JSON 하나만 출력한다."
)


def _text(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def build_user_text(graph: dict[str, Any], short_ids: dict[str, str], steps: list[dict[str, Any]], image_count: int) -> str:
    sid = lambda node_id: short_ids.get(node_id, node_id)
    nodes = sorted(graph.get("nodes") or [], key=lambda n: sid(n["id"]))
    node_lines = "\n".join(
        f"{sid(n['id'])} | {_KIND.get(n.get('geom'), '작업·문서')} | {_text(n.get('text'))} | 위치 단계 {n.get('stage_no') or '-'}"
        for n in nodes
    )
    stage_lines = "\n".join(f"{s['no']}. {_text(s.get('title'))}" for s in steps) or "(없음)"
    edge_lines = "\n".join(
        f"{sid(e['from'])} -> {sid(e['to'])}" + (f" [{e['label']}]" if e.get("label") else "")
        for e in graph.get("edges") or []
    ) or "(없음)"
    items = remaining_items(graph)
    asks = []
    if items["decisions_missing_branch"]:
        asks.append("- 나가는 연결이 2개 미만인 판단 노드: " + ", ".join(sid(x) for x in items["decisions_missing_branch"])
                    + " → 이미지에서 이 노드에서 나가는 화살표가 더 있는지 확인(없으면 unknown)")
    if items["isolated_nodes"]:
        asks.append("- 어떤 연결에도 없는 노드: " + ", ".join(sid(x) for x in items["isolated_nodes"])
                    + " → 이미지에 이 노드와 이어진 선이 있는지 확인(선이 없으면 unknown)")
    if items["unresolved_connectors"]:
        asks.append(f"- 끝을 찾지 못한 선 {len(items['unresolved_connectors'])}개 → 확정 연결에 없는 화살표가 보이면 추가")
    if items["labels_unattached"]:
        asks.append(f"- 어느 선에 붙는지 모르는 OK/NG 라벨 {len(items['labels_unattached'])}개 → 해당 연결의 label로 표시")
    asks.append("- edges에는 이미지에 실제로 그려진 화살표만 넣는다. 업무상 그럴듯해도 선이 보이지 않으면 넣지 말고 "
                "unknown에 노드 ID를 넣는다")
    asks.append("- 확정 연결 가운데 이미지와 다른 것이 있으면 conflicts에만 적는다(확정 연결을 edges에 다시 쓰지 않는다)")
    asks.append("- 모든 노드의 공정단계(node_stage): 기본은 '위치 단계'다. 도형이 표 행과 어긋나 그려진 곳이 있으므로, "
                "노드 문구가 다른 공정단계 이름과 분명히 같은 뜻일 때만 그 단계로 바꾼다. 애매하면 위치 단계를 그대로 쓴다")
    return (
        f"이미지 {image_count}장은 한 흐름도를 위에서 아래로 나눈 것이다(조각끼리 조금 겹친다).\n\n"
        f"[공정단계]\n{stage_lines}\n\n"
        f"[노드] ID | 종류 | 문구 | 위치 단계(도형 위치로 정한 참고값)\n{node_lines}\n\n"
        f"[확정 연결] (바꾸지 말 것)\n{edge_lines}\n\n"
        "[할 일]\n" + "\n".join(asks) + "\n\n"
        "[답 형식]\n"
        '{"edges": [{"from": "N..", "to": "N..", "label": "OK|NG|NONE", "confidence": "high|medium|low", "evidence": "짧은 근거"}],\n'
        ' "node_stage": [{"node": "N..", "stage_no": 1}],\n'
        ' "conflicts": [{"from": "N..", "to": "N..", "reason": "짧은 이유"}],\n'
        ' "unknown": ["N.."]}\n'
        "edges에는 확정 연결에 없는 새 연결만 넣는다. 없으면 빈 목록."
    )


def response_schema(short_ids: dict[str, str], steps: list[dict[str, Any]]) -> dict[str, Any]:
    ids = sorted(set(short_ids.values()))
    node = {"type": "string", "enum": ids}
    stage = {"type": "integer", "enum": [s["no"] for s in steps]} if steps else {"type": "integer"}
    return {
        "type": "object",
        "properties": {
            "edges": {"type": "array", "items": {"type": "object", "properties": {
                "from": node, "to": node, "label": {"type": "string", "enum": ["OK", "NG", "NONE"]},
                "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                "evidence": {"type": "string"}}, "required": ["from", "to", "label", "confidence"]}},
            "node_stage": {"type": "array", "items": {"type": "object", "properties": {"node": node, "stage_no": stage},
                                                      "required": ["node", "stage_no"]}},
            "conflicts": {"type": "array", "items": {"type": "object", "properties": {
                "from": node, "to": node, "reason": {"type": "string"}}, "required": ["from", "to"]}},
            "unknown": {"type": "array", "items": node},
        },
        "required": ["edges", "node_stage", "conflicts", "unknown"],
    }


def build_messages(graph: dict[str, Any], short_ids: dict[str, str], steps: list[dict[str, Any]],
                   images: list[bytes]) -> list[dict[str, Any]]:
    content: list[dict[str, Any]] = [{"type": "text", "text": build_user_text(graph, short_ids, steps, len(images))}]
    content.extend(image_part(png) for png in images)
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": content}]
