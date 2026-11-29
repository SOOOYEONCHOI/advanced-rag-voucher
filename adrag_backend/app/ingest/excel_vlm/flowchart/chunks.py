"""L6 흐름도 청크 (2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강, R3-4, 설계 v0.2 §9.2).

보강한 흐름 그래프(XML + 좌표 + 이름 매칭)에서 **코드로** 청크 문장을 만든다. VLM 자유 문장은 넣지 않는다.
- ``flow_overview``: excel_ingest가 만든 것을 교체(결정 3). 공정단계별 작업 / 연결(OK·NG 표시) / 판단 지점 요약.
- ``flow_branch``: 판단 노드마다 1개 추가. "NG 나면 어디로?" 질문용. 청크 ID 블록은 도형 ID(버전이 바뀌어도 같은 키).
- ``flow_stage``: 기존 공정단계 청크 끝에 흐름도 작업·이전/다음 작업·분기 줄을 붙인다(``append_stage_flow``).
- 위치(``shape_range``, A1 범위): 답변 출처의 [원본 시트에서 보기]가 흐름도 영역을 연다. 행 범위("5:12") 형식이 아니라
  같은 행의 사진을 끌어오는 답변 사진 보충 규칙(``app.graphs.images``)에는 걸리지 않는다.
  2026.11.26(sooyeon.choi) 수정 - 모든 흐름 청크가 **흐름도 열만의 전체 범위**(노드 왼쪽 끝 열~오른쪽 끝 열 × 머리글 행~마지막 단계 행)를
  쓴다. 시트 미리보기는 범위 밖 행·열을 숨기는데, 판단·단계 부분 범위로 열면 걸쳐 있는 그룹 도형이 빠져 빈 그림이 된다(dev 확인).
  공정단계 번호·이름 열(A~C)은 빼서 흐름도가 화면 폭을 다 쓴다.
2026.11.26(sooyeon.choi) 수정 - dev 답변 확인 후(보고서 flowchart-vlm-6.md):
  ① 판단 노드에서 나가는 선 2개 중 하나만 OK/NG 표시가 있고 그 판단의 다른 표시 선이 없으면, 나머지 선에 반대 라벨을 "(추정)"으로 붙인다
     (표시 없는 선을 모델이 NG 경로로 섞어 답함). ② 공정단계 청크는 단계 경계 기준 "이전/다음 작업" 대신 그 단계 노드의 실제 연결을 쓴다
     (단계 매핑이 틀린 노드 때문에 "해체 & 포장 다음 = 출하 검사"로 답함). ③ "관리자 검수 전" 안내 문구는 청크에서 빼고
     메타데이터 ``review_status``로만 둔다(답변에 그대로 나옴).
새 청크는 목록 **끝에** 붙인다(사진 연결 ``link_excel_images``가 청크 순번을 쓰므로 기존 순번을 바꾸지 않는다).
입력 청크 목록은 바꾸지 않고 새 목록을 돌려준다.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Optional

from excel_ingest.ooxml import col_index, col_letter

from app.ingest.excel_vlm.flowchart.geometry import DECISION_GEOMS
from app.ingest.excel_vlm.flowchart.label_copy import assign_short_ids
from app.ingest.excel_vlm.flowchart.render_plan import render_bounds

_RANGE = re.compile(r"([A-Z]+)(\d+)(?::([A-Z]+)(\d+))?")
_OPPOSITE = {"OK": "NG", "NG": "OK"}


def _one_line(text: Optional[str]) -> str:
    return " ".join((text or "").split())


def _span(ranges: list[str]) -> Optional[str]:
    """여러 A1 범위를 감싸는 범위."""
    boxes = []
    for a1 in ranges:
        m = _RANGE.fullmatch(a1 or "")
        if m:
            c1, r1 = col_index(m[1]), int(m[2])
            c2, r2 = (col_index(m[3]), int(m[4])) if m[3] else (c1, r1)
            boxes.append((r1, c1, r2, c2))
    if not boxes:
        return None
    return (f"{col_letter(min(b[1] for b in boxes))}{min(b[0] for b in boxes)}:"
            f"{col_letter(max(b[3] for b in boxes))}{max(b[2] for b in boxes)}")


class _Flow:
    """그래프 조회 도우미(노드 위치 순서·이름·연결)."""

    def __init__(self, graph: dict[str, Any]):
        self.nodes = {n["id"]: n for n in graph.get("nodes") or []}
        order = assign_short_ids(graph)
        self.rank = {sid: order[sid] for sid in self.nodes}
        self.edges = sorted(graph.get("edges") or [], key=lambda e: (self.rank.get(e["from"], ""), self.rank.get(e["to"], "")))
        # 추정 라벨(그래프는 바꾸지 않음): (from, to) → "OK"/"NG"
        self.inferred: dict[tuple[str, str], str] = {}
        for sid in self.nodes:
            if not self.is_decision(sid):
                continue
            outgoing = [e for e in self.edges if e["from"] == sid]
            labels = {e["label"] for e in outgoing if e.get("label")}
            labels |= {e["label"] for e in self.edges
                       if e["to"] == sid and e.get("label") and not self.is_decision(e["from"])}
            unlabeled = [e for e in outgoing if not e.get("label")]
            if len(outgoing) == 2 and len(unlabeled) == 1 and len(labels) == 1 and labels <= set(_OPPOSITE):
                self.inferred[(unlabeled[0]["from"], unlabeled[0]["to"])] = _OPPOSITE[next(iter(labels))]

    def name(self, sid: str) -> str:
        return _one_line(self.nodes.get(sid, {}).get("text")) or sid

    def ordered(self, ids) -> list[str]:
        return sorted(set(ids), key=lambda s: self.rank.get(s, ""))

    def is_decision(self, sid: str) -> bool:
        return self.nodes.get(sid, {}).get("geom") in DECISION_GEOMS

    @staticmethod
    def note(edge: dict[str, Any]) -> str:
        return " (확인 필요)" if edge.get("confidence") == "low" else ""

    def label_of(self, edge: dict[str, Any]) -> str:
        if edge.get("label"):
            return edge["label"]
        inferred = self.inferred.get((edge["from"], edge["to"]))
        return f"{inferred}(추정)" if inferred else ""

    def edge_line(self, edge: dict[str, Any]) -> str:
        label = f" ({self.label_of(edge)})" if self.label_of(edge) else ""
        return f"{self.name(edge['from'])} → {self.name(edge['to'])}{label}{self.note(edge)}"

    def branch_lines(self, sid: str) -> list[str]:
        """판단 노드의 분기: 나가는 연결(라벨 → 다음 작업), 라벨이 붙은 들어오는 연결(되돌아오는 선).
        다른 판단 노드에서 들어오는 라벨 연결은 그 판단의 분기이므로 넣지 않는다."""
        lines = []
        for e in self.edges:
            if e["from"] == sid:
                if self.label_of(e):
                    lines.append(f"{self.label_of(e)} → {self.name(e['to'])}{self.note(e)}")
                else:
                    lines.append(f"→ {self.name(e['to'])} (OK/NG 표시 없음){self.note(e)}")
        for e in self.edges:
            if e["to"] == sid and e.get("label") and not self.is_decision(e["from"]):
                lines.append(f"{e['label']} 표시 선(판단으로 되돌아옴): {self.name(e['from'])} → {self.name(sid)}{self.note(e)}")
        return lines

    def branch_summary(self, sid: str) -> str:
        return f"{self.name(sid)}: " + " / ".join(self.branch_lines(sid) or ["분기선을 찾지 못함"])


def _stage_title(steps: list[dict[str, Any]], no: Any) -> str:
    step = next((s for s in steps if s.get("no") == no), None)
    return f"{no}. {_one_line(step.get('title'))}" if step else ""


def build_flow_chunks(
    chunks: list[dict[str, Any]],
    section: dict[str, Any],
    graph: dict[str, Any],
    *,
    doc_key: str,
    model: Optional[str] = None,
    append_stage_flow: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """(새 청크 목록, 건수). ``section``은 excel_ingest IR 시트, ``graph``는 보강 그래프."""
    out = copy.deepcopy(chunks)
    flow = _Flow(graph)
    steps = section.get("steps") or []
    sheet = section["name"]
    path = f"[{model or ''} > {sheet}".replace("[ > ", "[")
    rev = section.get("revision")
    base_meta = {"section_type": section.get("section_type"), "revision": rev.get("revision_no") if rev else None}
    prefix = f"{doc_key}:{section['index']:02d}"
    bounds = render_bounds(section, graph)
    whole = _span([n.get("range") for n in flow.nodes.values()])
    if whole and bounds:   # 열은 노드 범위, 행은 머리글 행~마지막 단계 행
        left, right = whole.split(":")
        whole = f"{left.rstrip('0123456789')}{bounds[0]}:{right.rstrip('0123456789')}{bounds[1]}"
    decisions = flow.ordered(sid for sid in flow.nodes if flow.is_decision(sid))
    stats = {"overview_replaced": 0, "branches": 0, "stage_lines": 0}

    # flow_overview 교체
    by_stage: dict[Any, list[str]] = {}
    for sid in flow.ordered(flow.nodes):
        by_stage.setdefault(flow.nodes[sid].get("stage_no"), []).append(flow.name(sid))
    lines = [f"{path} > 공정 흐름]", "공정단계별 작업(흐름도 도형):"]
    lines += [f"{_stage_title(steps, s['no'])}: {', '.join(by_stage[s['no']])}" for s in steps if by_stage.get(s["no"])]
    if by_stage.get(None):
        lines.append(f"공정단계 미확인: {', '.join(by_stage[None])}")
    lines.append("연결(→ 다음 작업, 괄호는 판단 결과):")
    lines += [flow.edge_line(e) for e in flow.edges]
    if decisions:
        lines.append("판단 지점:")
        lines += [f"- {flow.branch_summary(d)}" for d in decisions]
    overview = {"chunk_id": f"{prefix}:flow_overview:0", "sheet": sheet, "content_type": "flow_overview",
                "text": "\n".join(lines),
                "meta": {**base_meta, "vlm_status": graph.get("vlm_status"), "review_status": graph.get("review_status"),
                         "shape_range": whole, "flow_source": "geom"}}
    index = next((i for i, c in enumerate(out) if c.get("sheet") == sheet and c.get("content_type") == "flow_overview"), None)
    if index is None:
        out.append(overview)
    else:
        out[index] = overview
        stats["overview_replaced"] = 1

    # flow_stage 줄 추가
    if append_stage_flow:
        for chunk in out:
            if chunk.get("sheet") != sheet or chunk.get("content_type") != "flow_stage":
                continue
            meta = chunk.setdefault("meta", {})
            no = meta.get("step_no")
            members = [sid for sid in flow.ordered(flow.nodes) if flow.nodes[sid].get("stage_no") == no]
            if not members:
                continue
            inside = set(members)
            extra = [f"흐름도 작업: {', '.join(flow.name(s) for s in members)}"]
            extra += [f"연결: {flow.edge_line(e)}" for e in flow.edges if e["from"] in inside or e["to"] in inside]
            extra += [f"분기: {flow.branch_summary(d)}" for d in members if flow.is_decision(d)]
            chunk["text"] = (chunk.get("text") or "").rstrip() + "\n" + "\n".join(extra)
            if whole and not meta.get("shape_range"):
                meta["shape_range"] = whole
            stats["stage_lines"] += 1

    # flow_branch 추가(판단 노드마다)
    for d in decisions:
        node = flow.nodes[d]
        incoming = flow.ordered(e["from"] for e in flow.edges if e["to"] == d and not e.get("label"))
        body = [f"{path} > 공정 흐름 > 판단: {flow.name(d)}]"]
        stage = _stage_title(steps, node.get("stage_no"))
        if stage:
            body.append(f"공정단계: {stage}")
        body.append(f"판단: {flow.name(d)}")
        if incoming:
            body.append(f"이전 작업: {', '.join(flow.name(s) for s in incoming)}")
        body += flow.branch_lines(d) or ["※ 그림에서 분기선을 찾지 못함"]
        out.append({
            "chunk_id": f"{prefix}:flow_branch:{d}", "sheet": sheet, "content_type": "flow_branch",
            "text": "\n".join(body),
            "meta": {**base_meta, "step_no": node.get("stage_no"), "vlm_status": graph.get("vlm_status"),
                     "review_status": graph.get("review_status"),
                     "shape_range": whole,
                     "flow_source": "geom"},
        })
        stats["branches"] += 1
    return out, stats
