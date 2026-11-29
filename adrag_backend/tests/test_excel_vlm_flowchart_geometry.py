"""흐름도 L1 좌표 보강·판정·확인용 md 단위 테스트 (2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강, R3-4).

원본 문서 내용은 쓰지 않고 합성 drawing XML로 검증한다(절대 규칙 3).
좌표 단위는 EMU. 기본 행 높이 15pt = 190500 EMU → 기본 허용 오차(0.5행) = 95250 EMU.
"""
from __future__ import annotations

import copy
import math

import pytest
from lxml import etree

from app.ingest.excel_vlm.flowchart.decide import needs_vlm, remaining_items
from app.ingest.excel_vlm.flowchart.geometry import _place, drawing_geometry, reinforce_flow_graph
from app.ingest.excel_vlm.flowchart.mermaid import to_markdown, to_mermaid

ROW = 190500
XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def _xfrm(x, y, w, h, *, rot=0, flip_h=False, flip_v=False):
    attrs = (f' rot="{rot * 60000}"' if rot else "") + (' flipH="1"' if flip_h else "") + (' flipV="1"' if flip_v else "")
    return f'<a:xfrm{attrs}><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm>'


def sp(sid, x, y, w, h, text="", prst="rect"):
    body = f'<xdr:txBody><a:p><a:r><a:t>{text}</a:t></a:r></a:p></xdr:txBody>' if text else ""
    return (f'<xdr:sp><xdr:nvSpPr><xdr:cNvPr id="{sid}" name="s{sid}"/><xdr:cNvSpPr/></xdr:nvSpPr>'
            f'<xdr:spPr>{_xfrm(x, y, w, h)}<a:prstGeom prst="{prst}"/></xdr:spPr>{body}</xdr:sp>')


def cxn(sid, x, y, w, h, *, st=None, en=None, prst="straightConnector1", tail="triangle", head=None, **kw):
    links = (f'<a:stCxn id="{st}" idx="0"/>' if st else "") + (f'<a:endCxn id="{en}" idx="0"/>' if en else "")
    ends = (f'<a:headEnd type="{head}"/>' if head else "") + (f'<a:tailEnd type="{tail}"/>' if tail else "")
    return (f'<xdr:cxnSp><xdr:nvCxnSpPr><xdr:cNvPr id="{sid}" name="c{sid}"/><xdr:cNvCxnSpPr>{links}</xdr:cNvCxnSpPr>'
            f'</xdr:nvCxnSpPr><xdr:spPr>{_xfrm(x, y, w, h, **kw)}<a:prstGeom prst="{prst}"/><a:ln>{ends}</a:ln>'
            f'</xdr:spPr></xdr:cxnSp>')


def drawing(*elements, grouped=True):
    """grouped=True면 항등 변환 그룹 하나에 넣는다(앵커 보정 대상이 아님)."""
    anchor = ('<xdr:twoCellAnchor><xdr:from><xdr:col>0</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>0</xdr:row>'
              '<xdr:rowOff>0</xdr:rowOff></xdr:from><xdr:to><xdr:col>9</xdr:col><xdr:colOff>0</xdr:colOff>'
              '<xdr:row>40</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>{}<xdr:clientData/></xdr:twoCellAnchor>')
    group = ('<xdr:grpSp><xdr:nvGrpSpPr><xdr:cNvPr id="900" name="g"/><xdr:cNvGrpSpPr/></xdr:nvGrpSpPr><xdr:grpSpPr>'
             '<a:xfrm><a:off x="0" y="0"/><a:ext cx="9000000" cy="9000000"/><a:chOff x="0" y="0"/>'
             '<a:chExt cx="9000000" cy="9000000"/></a:xfrm></xdr:grpSpPr>{}</xdr:grpSp>')
    body = anchor.format(group.format("".join(elements))) if grouped else "".join(anchor.format(e) for e in elements)
    return etree.fromstring(f'<xdr:wsDr xmlns:xdr="{XDR}" xmlns:a="{A}">{body}</xdr:wsDr>'.encode())


def sheet():
    return etree.fromstring(f'<worksheet xmlns="{S}"><sheetFormatPr defaultRowHeight="15"/><sheetData/></worksheet>'.encode())


def node(sid, text, geom="rect", stage_no=None):
    return {"id": sid, "text": text, "geom": geom, "range": "A1", "stage_no": stage_no, "stage": None}


def graph(nodes, edges=(), unresolved=(), labels=()):
    return {
        "nodes": list(nodes), "edges": [{"from": a, "to": b, "source": "xml", "verified": False} for a, b in edges],
        "unresolved_connectors": [{"connector": c, "from": None, "to": None, "range": "A1"} for c in unresolved],
        "isolated_nodes": [], "edge_label_shapes": [{"id": i, "text": t, "range": "A1"} for i, t in labels],
        "source_hash": "h", "vlm_status": "pending(required)", "review_status": "needs_review",
    }


# ------------------------------------------------------------------ 좌표 계산
def test_place_applies_flip_then_rotation():
    # 뒤집기: flipV면 시작점이 왼쪽 아래
    assert _place([(0, 0), (100, 200)], 0, 0, 100, 200, 0, False, True) == [(0, 200), (100, 0)]
    # 회전: 가로 선(0,0)→(200,0)을 중심(100,0) 기준 시계 방향 90도 → 세로 선(100,-100)→(100,100)
    (x1, y1), (x2, y2) = _place([(0, 0), (200, 0)], 0, 0, 200, 0, 90, False, False)
    assert (round(x1), round(y1), round(x2), round(y2)) == (100, -100, 100, 100)


def test_bent_connector_path_and_group_scale():
    root = drawing(cxn("10", 0, 0, 1000, 400, prst="bentConnector3"))
    line = drawing_geometry(root).lines[0]
    assert line.points == [(0, 0), (500, 0), (500, 400), (1000, 400)]


def test_single_element_moved_to_anchor_when_xfrm_is_stale():
    # 단독 도형의 앵커는 10~12행인데 xfrm은 0행 위치(예전 값) → 앵커 위치로 옮긴다
    xml = (f'<xdr:wsDr xmlns:xdr="{XDR}" xmlns:a="{A}"><xdr:twoCellAnchor><xdr:from><xdr:col>0</xdr:col>'
           '<xdr:colOff>0</xdr:colOff><xdr:row>10</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from><xdr:to>'
           '<xdr:col>1</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>12</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>'
           f'{sp("5", 0, 0, 600000, 2 * ROW, "A")}<xdr:clientData/></xdr:twoCellAnchor></xdr:wsDr>')
    from excel_ingest.ooxml import GridGeometry

    geo = drawing_geometry(etree.fromstring(xml.encode()), GridGeometry(sheet()))
    assert geo.anchor_corrected == 1
    assert geo.shapes["5"].y == pytest.approx(10 * ROW)
    assert geo.shapes["5"].h == pytest.approx(2 * ROW)


# ------------------------------------------------------------------ 보강
def test_free_endpoint_snaps_to_nearest_node():
    root = drawing(
        sp("1", 0, 0, 1_000_000, ROW, "A"), sp("2", 0, 3 * ROW, 1_000_000, ROW, "B"),
        cxn("10", 500_000, ROW, 0, int(1.7 * ROW), st="1"),   # 끝점이 B 위쪽 0.3행 앞에서 멈춤
    )
    src = graph([node("1", "A"), node("2", "B")], unresolved=["10"])
    before = copy.deepcopy(src)
    out = reinforce_flow_graph(src, root, sheet())
    assert src == before  # 입력은 바꾸지 않는다
    assert {"from": "1", "to": "2", "source": "geom", "verified": False, "via": ["10"]} in out["edges"]
    assert out["unresolved_connectors"] == []
    assert out["geom"]["unresolved_before"] == 1 and out["geom"]["unresolved_after"] == 0
    assert out["isolated_nodes"] == []


def test_tolerance_limits_snapping():
    root = drawing(
        sp("1", 0, 0, 1_000_000, ROW, "A"), sp("2", 0, 5 * ROW, 1_000_000, ROW, "B"),
        cxn("10", 500_000, ROW, 0, 2 * ROW, st="1"),           # B까지 2행 남음
    )
    out = reinforce_flow_graph(graph([node("1", "A"), node("2", "B")], unresolved=["10"]), root, sheet())
    assert [e for e in out["edges"] if e["source"] == "geom"] == []
    assert [u["connector"] for u in out["unresolved_connectors"]] == ["10"]


def test_bus_lines_merge_into_edges():
    # A·B에서 내려온 선이 가로 모선에 닿고, 모선 가운데에서 C로 화살표
    root = drawing(
        sp("1", 0, 0, 1_000_000, ROW, "A"), sp("2", 2_000_000, 0, 1_000_000, ROW, "B"),
        sp("3", 1_000_000, 6 * ROW, 1_000_000, ROW, "C"),
        cxn("10", 500_000, ROW, 0, 2 * ROW, st="1", tail=None),
        cxn("11", 2_500_000, ROW, 0, 2 * ROW, st="2", tail=None),
        cxn("12", 500_000, 3 * ROW, 2_000_000, 0, tail=None),   # 모선(양 끝 미연결)
        cxn("13", 1_500_000, 3 * ROW, 0, 3 * ROW, en="3"),
    )
    src = graph([node("1", "A"), node("2", "B"), node("3", "C")], unresolved=["10", "11", "12", "13"])
    out = reinforce_flow_graph(src, root, sheet())
    pairs = {(e["from"], e["to"]) for e in out["edges"]}
    assert {("1", "3"), ("2", "3")} <= pairs
    assert out["geom"]["bus_groups"] == 1
    assert out["unresolved_connectors"] == []


def test_ok_ng_labels_attach_to_decision_edges():
    # 판단 D → 아래 E(OK 라벨 왼쪽), E → D 되돌아가는 선(NG 라벨 오른쪽)
    root = drawing(
        sp("1", 0, 0, 2_000_000, 2 * ROW, "D", prst="flowChartDecision"),
        sp("2", 0, 4 * ROW, 2_000_000, ROW, "E"),
        cxn("10", 500_000, 2 * ROW, 0, 2 * ROW, st="1", en="2"),
        cxn("11", 1_500_000, 2 * ROW, 0, 2 * ROW, st="2", en="1", flip_v=True),
        sp("20", 100_000, int(2.5 * ROW), 300_000, ROW, "OK"),
        sp("21", 1_600_000, int(2.5 * ROW), 300_000, ROW, "NG"),
    )
    src = graph([node("1", "D", "flowChartDecision"), node("2", "E")], edges=[("1", "2"), ("2", "1")],
                labels=[("20", "OK"), ("21", "NG")])
    out = reinforce_flow_graph(src, root, sheet())
    labels = {(e["from"], e["to"]): e.get("label") for e in out["edges"]}
    assert labels == {("1", "2"): "OK", ("2", "1"): "NG"}
    assert out["geom"]["labels_attached"] == 2
    assert all(lb.get("attached_to") for lb in out["edge_label_shapes"])


def test_stage_remapped_by_vertical_overlap():
    # 노드가 5~7행(1부터)에 걸침. XML 행 기준은 1단계였지만 실제로는 2단계(5~8행)와 가장 많이 겹친다
    root = drawing(sp("1", 0, 4 * ROW, 1_000_000, 3 * ROW, "A"))
    steps = [{"no": 1, "title": "가", "rows": [1, 4]}, {"no": 2, "title": "나", "rows": [5, 8]}]
    out = reinforce_flow_graph(graph([node("1", "A", stage_no=1)]), root, sheet(), steps=steps)
    n = out["nodes"][0]
    assert (n["stage_no"], n["stage"], n["stage_no_xml"], n["stage_source"]) == (2, "나", 1, "geom")


def test_head_only_arrow_reverses_direction():
    root = drawing(
        sp("1", 0, 0, 1_000_000, ROW, "A"), sp("2", 0, 3 * ROW, 1_000_000, ROW, "B"),
        cxn("10", 500_000, ROW, 0, int(1.8 * ROW), st="1", head="triangle", tail=None),
    )
    out = reinforce_flow_graph(graph([node("1", "A"), node("2", "B")], unresolved=["10"]), root, sheet())
    assert ("2", "1") in {(e["from"], e["to"]) for e in out["edges"]}


# ------------------------------------------------------------------ 판정·md
def test_needs_vlm_only_when_lines_remain():
    # 2026.11.26(sooyeon.choi) 수정 - A안: 선이 남지 않으면 분기 부족 판단 노드만으로는 VLM을 부르지 않는다
    g = graph([node("1", "D", "flowChartDecision"), node("2", "E")], edges=[("1", "2")])
    g["edges"][0]["label"] = "OK"
    need, reason = needs_vlm(g)
    assert not need and reason.startswith("no_line_left:") and "분기 부족 판단 1" in reason
    assert remaining_items(g)["decisions_missing_branch"] == ["1"]
    g["unresolved_connectors"] = [{"connector": "9"}]
    need, reason = needs_vlm(g)
    assert need and "미연결 1" in reason


def test_complete_graph_skips_vlm():
    g = graph([node("1", "D", "flowChartDecision"), node("2", "E"), node("3", "F")], edges=[("1", "2"), ("1", "3")],
              labels=[("20", "OK"), ("21", "NG")])
    for lb in g["edge_label_shapes"]:
        lb["attached_to"] = {"from": "1", "to": "2"}
    assert needs_vlm(g) == (False, "xml_complete")


def test_mermaid_styles_by_source_and_stage_groups():
    g = graph([node("1", 'A "q"', "roundRect", 1), node("2", "B", "flowChartDecision", 2), node("3", "C")],
              edges=[("1", "2")])
    g["edges"].append({"from": "2", "to": "3", "source": "geom", "label": "NG"})
    g["edges"].append({"from": "3", "to": "1", "source": "vlm"})
    text = to_mermaid(g)
    assert "n1 --> n2" in text and "n2 ==>|NG| n3" in text and "n3 -.-> n1" in text
    assert 'subgraph s1' in text and '(["1: A \'q\'"])' in text and 'n2{"2: B"}' in text
    assert "```mermaid" in to_markdown("시트", g)


def test_distance_helpers_sane():
    root = drawing(cxn("10", 0, 0, 1000, 0))
    line = drawing_geometry(root).lines[0]
    assert line.distance(500, 300) == pytest.approx(300)
    assert math.isclose(line.distance(-300, -400), 500)
