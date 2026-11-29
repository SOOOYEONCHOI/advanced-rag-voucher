"""L1 좌표 보강 — 도형 실제 좌표로 XML이 못 붙인 연결을 채운다 (2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강, R3-4).

excel_ingest ``_flow_graph``는 연결선의 ``stCxn``·``endCxn``(XML 연결 정보)만 쓰므로, 끝이 도형에 붙지 않은 선(모선·분기선)과
OK/NG 라벨이 빠진다. 여기서는 drawing XML을 다시 읽어 EMU 좌표를 계산하고 다음 순서로 보강한다(설계 v0.2 §5).

1. 연결선 경로: ``xfrm``(위치·크기·flipH·flipV·rot) + 그룹 좌표 변환 + 꺾은선 모양(bentConnector2·3)
2. 끝점 → 노드: 허용 오차(``tol_emu``) 안의 가장 가까운 노드에 붙인다(출처 ``geom``)
3. 모선 병합: 끝점이 다른 선 위에 있으면 한 묶음(합집합 찾기). 화살표 없는 쪽 노드 → 화살표 쪽 노드로 연결
4. OK/NG 라벨: 판단 노드에서 나가는 연결 중 라벨 중심과 가장 가까운 선에 붙인다
5. 공정단계: 노드 세로 범위와 가장 많이 겹치는 공정단계 행으로 다시 정한다(원래 값은 ``stage_no_xml``)

입력 ``flow_graph``는 바꾸지 않고 보강한 사본을 돌려준다. excel_ingest는 가져다 쓰기만 한다(절대 규칙 5).
"""
from __future__ import annotations

import copy
import math
import time
import zipfile
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

from lxml import etree

from excel_ingest.ooxml import NS, GridGeometry, _iter_anchors

EMU_PER_PT = 12700
DECISION_GEOMS = frozenset({"flowChartDecision"})
NO_ARROW = (None, "none")


@dataclass
class Box:
    x: float
    y: float
    w: float
    h: float

    def center(self) -> tuple[float, float]:
        return self.x + self.w / 2, self.y + self.h / 2

    def distance(self, px: float, py: float) -> float:
        """점과 사각형 사이 거리(안쪽이면 0)."""
        dx = max(self.x - px, 0.0, px - (self.x + self.w))
        dy = max(self.y - py, 0.0, py - (self.y + self.h))
        return math.hypot(dx, dy)


@dataclass
class Line:
    shape_id: str
    points: list[tuple[float, float]]     # 시작점 → 끝점 경로(EMU)
    start_id: Optional[str]
    end_id: Optional[str]
    head: Optional[str]                   # 시작점 화살표
    tail: Optional[str]                   # 끝점 화살표

    @property
    def start(self) -> tuple[float, float]:
        return self.points[0]

    @property
    def end(self) -> tuple[float, float]:
        return self.points[-1]

    def distance(self, px: float, py: float) -> float:
        return min(_segment_distance(px, py, a, b) for a, b in zip(self.points, self.points[1:]))


@dataclass
class DrawingGeometry:
    shapes: dict[str, Box] = field(default_factory=dict)     # 도형 ID → 사각형(회전 반영)
    lines: list[Line] = field(default_factory=list)
    unsupported_group_transforms: int = 0                    # 회전·뒤집힌 그룹(근사 처리) 수
    anchor_corrected: int = 0                                # xfrm이 앵커와 어긋나 앵커로 보정한 단독 요소 수
    shape_block: dict[str, int] = field(default_factory=dict)  # 도형 ID → 최상위 앵커(도형 묶음) 순번


# ---------------------------------------------------------------- 좌표 계산
def _segment_distance(px: float, py: float, a: tuple[float, float], b: tuple[float, float]) -> float:
    (ax, ay), (bx, by) = a, b
    vx, vy = bx - ax, by - ay
    length2 = vx * vx + vy * vy
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / length2))
    return math.hypot(px - (ax + t * vx), py - (ay + t * vy))


def _xfrm_of(element) -> Optional[dict[str, Any]]:
    pr = element.find("xdr:spPr", NS)
    if pr is None:
        pr = element.find("xdr:grpSpPr", NS)
    x = pr.find("a:xfrm", NS) if pr is not None else None
    if x is None:
        return None
    off, ext = x.find("a:off", NS), x.find("a:ext", NS)
    if off is None or ext is None:
        return None
    choff, chext = x.find("a:chOff", NS), x.find("a:chExt", NS)
    return {
        "x": float(off.get("x", 0)), "y": float(off.get("y", 0)),
        "cx": float(ext.get("cx", 0)), "cy": float(ext.get("cy", 0)),
        "chx": float(choff.get("x", 0)) if choff is not None else None,
        "chy": float(choff.get("y", 0)) if choff is not None else None,
        "chcx": float(chext.get("cx", 0)) if chext is not None else None,
        "chcy": float(chext.get("cy", 0)) if chext is not None else None,
        "rot": int(x.get("rot", 0)) / 60000.0,
        "flipH": x.get("flipH") in ("1", "true"),
        "flipV": x.get("flipV") in ("1", "true"),
    }


def _adj(element, name: str, default: float) -> float:
    for gd in element.iterfind(".//a:prstGeom/a:avLst/a:gd", NS):
        if gd.get("name") == name and (gd.get("fmla") or "").startswith("val "):
            try:
                return float(gd.get("fmla")[4:])
            except ValueError:
                return default
    return default


def _local_path(element, w: float, h: float) -> list[tuple[float, float]]:
    """연결선 모양별 상자 안 경로(뒤집기·회전 전)."""
    geom = element.find(".//a:prstGeom", NS)
    prst = geom.get("prst") if geom is not None else "line"
    if prst == "bentConnector2":
        return [(0, 0), (w, 0), (w, h)]
    if prst == "bentConnector3":
        x1 = w * _adj(element, "adj1", 50000) / 100000
        return [(0, 0), (x1, 0), (x1, h), (w, h)]
    return [(0, 0), (w, h)]  # 직선·그 밖(곡선·bentConnector4·5)은 끝점만 정확


def _place(points: Iterable[tuple[float, float]], x: float, y: float, w: float, h: float,
           rot: float, flip_h: bool, flip_v: bool) -> list[tuple[float, float]]:
    """상자 안 좌표 → 시트 절대 좌표. DrawingML 순서: 뒤집기 → 중심 기준 회전(시계 방향) → 이동."""
    rad = math.radians(rot)
    cos, sin = math.cos(rad), math.sin(rad)
    cx, cy = w / 2, h / 2
    out = []
    for px, py in points:
        if flip_h:
            px = w - px
        if flip_v:
            py = h - py
        dx, dy = px - cx, py - cy
        out.append((x + cx + dx * cos - dy * sin, y + cy + dx * sin + dy * cos))
    return out


def _children(element):
    """그룹 자식(AlternateContent 안쪽 포함)."""
    for ch in element:
        if etree.QName(ch).localname == "AlternateContent":
            choice = ch.find("mc:Choice", NS)
            if choice is None:
                choice = ch.find("mc:Fallback", NS)
            if choice is not None:
                yield from choice
        else:
            yield ch


def _walk(element, tf: tuple[float, float, float, float], out: DrawingGeometry, block: int = 0) -> None:
    sx0, sy0, dx0, dy0 = tf
    tag = etree.QName(element).localname
    if tag == "grpSp":
        gx = _xfrm_of(element)
        if gx and gx["chcx"] and gx["chcy"]:
            if gx["rot"] or gx["flipH"] or gx["flipV"]:
                out.unsupported_group_transforms += 1
            ax, ay = gx["x"] * sx0 + dx0, gx["y"] * sy0 + dy0
            sx, sy = gx["cx"] * sx0 / gx["chcx"], gx["cy"] * sy0 / gx["chcy"]
            tf = (sx, sy, ax - gx["chx"] * sx, ay - gx["chy"] * sy)
        for ch in _children(element):
            _walk(ch, tf, out, block)
        return
    if tag not in ("sp", "cxnSp"):
        return
    nv = element.find(".//xdr:cNvPr", NS)
    x = _xfrm_of(element)
    if nv is None or x is None:
        return
    ax, ay = x["x"] * sx0 + dx0, x["y"] * sy0 + dy0
    w, h = x["cx"] * sx0, x["cy"] * sy0
    if tag == "sp":
        if round(x["rot"]) % 180 == 90:   # 90·270도 회전은 가로세로가 바뀐다
            cx, cy = ax + w / 2, ay + h / 2
            ax, ay, w, h = cx - h / 2, cy - w / 2, h, w
        out.shapes[nv.get("id")] = Box(ax, ay, w, h)
        out.shape_block[nv.get("id")] = block
        return
    st, en = element.find(".//a:stCxn", NS), element.find(".//a:endCxn", NS)
    ln = element.find(".//a:ln", NS)
    head = ln.find("a:headEnd", NS) if ln is not None else None
    tail = ln.find("a:tailEnd", NS) if ln is not None else None
    points = _place(_local_path(element, w, h), ax, ay, w, h, x["rot"], x["flipH"], x["flipV"])
    out.lines.append(Line(
        nv.get("id"), points,
        st.get("id") if st is not None else None, en.get("id") if en is not None else None,
        head.get("type") if head is not None else None, tail.get("type") if tail is not None else None,
    ))


def _col_left_emu(grid: GridGeometry, col0: int) -> float:
    """0부터 세는 열 번호의 왼쪽 끝(GridGeometry와 같은 근사 환산)."""
    return sum((grid.col_w.get(c, grid.def_w) * 7 + 5) * 9525 for c in range(1, col0 + 1))


def _anchor_box(anchor, grid: GridGeometry) -> Optional[Box]:
    """twoCellAnchor의 from/to → EMU 사각형. 행은 pt 단위라 정확하고, 열은 근사값이다."""
    if etree.QName(anchor).localname != "twoCellAnchor":
        return None
    fr, to = anchor.find("xdr:from", NS), anchor.find("xdr:to", NS)
    if fr is None or to is None:
        return None
    try:
        v = lambda e, t: int(e.findtext(f"xdr:{t}", namespaces=NS))
        x1 = _col_left_emu(grid, v(fr, "col")) + v(fr, "colOff")
        y1 = row_top_emu(grid, v(fr, "row") + 1) + v(fr, "rowOff")
        x2 = _col_left_emu(grid, v(to, "col")) + v(to, "colOff")
        y2 = row_top_emu(grid, v(to, "row") + 1) + v(to, "rowOff")
    except (TypeError, ValueError):
        return None
    return Box(x1, y1, max(x2 - x1, 0.0), max(y2 - y1, 0.0))


def _median(values: list[float], default: float) -> float:
    if not values:
        return default
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def drawing_geometry(drawing_root, grid: Optional[GridGeometry] = None) -> DrawingGeometry:
    """도형·연결선 절대 좌표(xfrm 좌표계).

    엑셀은 앵커(셀 위치)로 그리고 xfrm은 저장 시점 값이라, 그룹 밖 단독 요소는 xfrm이 예전 위치로 남는 경우가 있다
    (샘플: 단독 도형 1개가 약 2.7행 어긋남). ``grid``가 있으면 그룹들의 앵커↔xfrm 관계로 환산 비율을 구하고,
    단독 요소의 xfrm이 앵커와 반 행 이상 어긋나면 앵커 위치로 옮긴다(회전 요소는 제외).
    """
    out = DrawingGeometry()
    anchors = [(a, [ch for ch in _children(a) if etree.QName(ch).localname in ("sp", "cxnSp", "grpSp")])
               for a in _iter_anchors(drawing_root)]
    calib = None
    if grid is not None:
        pairs = []
        for anchor, elements in anchors:
            box = _anchor_box(anchor, grid)
            x = _xfrm_of(elements[0]) if len(elements) == 1 and etree.QName(elements[0]).localname == "grpSp" else None
            if box and x and box.w and x["cx"]:
                pairs.append((box, x))
        scale = _median([x["cx"] / b.w for b, x in pairs], 1.0)
        calib = (scale,
                 _median([x["x"] - scale * b.x for b, x in pairs], 0.0),
                 _median([x["y"] - b.y for b, x in pairs], 0.0),
                 grid.def_ht * EMU_PER_PT / 2)
    for block, (anchor, elements) in enumerate(anchors):
        for el in elements:
            tf = (1.0, 1.0, 0.0, 0.0)
            if calib and len(elements) == 1 and etree.QName(el).localname != "grpSp":
                tf = _anchor_correction(el, _anchor_box(anchor, grid), calib, out)
            _walk(el, tf, out, block)
    return out


def _anchor_correction(element, box: Optional[Box], calib, out: DrawingGeometry) -> tuple[float, float, float, float]:
    identity = (1.0, 1.0, 0.0, 0.0)
    x = _xfrm_of(element)
    if box is None or x is None or x["rot"] or not x["cx"] or not x["cy"]:
        return identity
    scale, dx, dy, limit = calib
    tx, ty, tw, th = scale * box.x + dx, box.y + dy, scale * box.w, box.h
    if abs(x["y"] - ty) <= limit and abs(x["y"] + x["cy"] - (ty + th)) <= limit:
        return identity
    out.anchor_corrected += 1
    sx, sy = tw / x["cx"], th / x["cy"]
    return sx, sy, tx - x["x"] * sx, ty - x["y"] * sy


def load_sheet_xml(path: str, sheet_name: str) -> Optional[tuple[Any, Any]]:
    """(drawing XML 루트, 시트 XML 루트). 시트나 drawing이 없으면 None."""
    from excel_ingest.ooxml import Workbook

    wb = Workbook(path)
    try:
        sheet = next((s for s in wb.sheets() if s["name"] == sheet_name), None)
        if sheet is None:
            return None
        drawings = [t for (typ, t, _) in wb.rels(sheet["xml"]).values() if typ == "drawing"]
        if not drawings:
            return None
        return etree.fromstring(wb.z.read(drawings[0])), etree.fromstring(wb.z.read(sheet["xml"]))
    except (KeyError, zipfile.BadZipFile, etree.XMLSyntaxError):
        return None
    finally:
        wb.z.close()


def row_top_emu(geo: GridGeometry, row: int) -> float:
    return sum(geo.row_ht.get(r, geo.def_ht) for r in range(1, row)) * EMU_PER_PT


def default_tolerance(geo: GridGeometry, row_fraction: float) -> float:
    return geo.def_ht * EMU_PER_PT * row_fraction


# ---------------------------------------------------------------- 보강
class _UnionFind:
    def __init__(self, items: Iterable[str]) -> None:
        self.parent = {i: i for i in items}

    def find(self, i: str) -> str:
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def union(self, a: str, b: str) -> None:
        self.parent[self.find(a)] = self.find(b)


def _nearest_node(point, boxes: dict[str, Box], tol: float, exclude: Optional[str]) -> Optional[str]:
    best, best_d = None, tol
    for sid, box in boxes.items():
        if sid == exclude:
            continue
        d = box.distance(*point)
        if d <= best_d:
            best, best_d = sid, d
    return best


def _directed(line: Line, a: Optional[str], b: Optional[str]) -> tuple[Optional[str], Optional[str], bool]:
    """(출발, 도착, 방향 추정 여부). excel_ingest와 같게 시작점에만 화살표가 있으면 뒤집는다."""
    if line.head not in NO_ARROW and line.tail in NO_ARROW:
        return b, a, False
    return a, b, line.tail in NO_ARROW


def reinforce_flow_graph(
    flow_graph: dict[str, Any],
    drawing_root,
    sheet_root,
    *,
    steps: Optional[list[dict[str, Any]]] = None,
    tol_row_fraction: float = 0.5,
    tol_emu: Optional[float] = None,
) -> dict[str, Any]:
    """보강한 흐름 그래프 사본. 추가 항목: ``edges[].source='geom'``·``via``·``label``, ``nodes[].stage_no_xml``,
    ``edge_label_shapes[].attached_to``, ``geom``(건수·허용 오차·소요 시간)."""
    started = time.perf_counter()
    graph = copy.deepcopy(flow_graph)
    grid = GridGeometry(sheet_root)
    tol = tol_emu if tol_emu is not None else default_tolerance(grid, tol_row_fraction)
    geo = drawing_geometry(drawing_root, grid)

    node_ids = [n["id"] for n in graph.get("nodes") or []]
    boxes = {sid: geo.shapes[sid] for sid in node_ids if sid in geo.shapes}
    geoms = {n["id"]: n.get("geom") for n in graph.get("nodes") or []}
    lines = {ln.shape_id: ln for ln in geo.lines}
    before_unresolved = len(graph.get("unresolved_connectors") or [])

    # 1) 끝점 → 노드
    ends: dict[str, tuple[Optional[str], Optional[str]]] = {}
    snapped = 0
    for ln in geo.lines:
        a = ln.start_id if ln.start_id in boxes else None
        b = ln.end_id if ln.end_id in boxes else None
        if a is None:
            a = _nearest_node(ln.start, boxes, tol, exclude=b)
            snapped += a is not None
        if b is None:
            b = _nearest_node(ln.end, boxes, tol, exclude=a)
            snapped += b is not None
        ends[ln.shape_id] = (a, b)

    edges: list[dict[str, Any]] = list(graph.get("edges") or [])
    pair_index = {(e["from"], e["to"]): e for e in edges}
    resolved_lines: set[str] = set()
    direction_assumed = 0

    def add_edge(src: str, dst: str, via: list[str]) -> None:
        if src == dst:
            return
        existing = pair_index.get((src, dst))
        if existing is not None:
            existing.setdefault("via", [])
            existing["via"] = sorted(set(existing["via"]) | set(via))
            return
        edge = {"from": src, "to": dst, "source": "geom", "verified": False, "via": sorted(via)}
        edges.append(edge)
        pair_index[(src, dst)] = edge

    # 2) 양 끝이 정해진 선
    for ln in geo.lines:
        a, b = ends[ln.shape_id]
        if a and b:
            src, dst, assumed = _directed(ln, a, b)
            direction_assumed += assumed
            add_edge(src, dst, [ln.shape_id])
            resolved_lines.add(ln.shape_id)

    # 3) 모선 병합: 한쪽이라도 비어 있는 선의 빈 끝점이 다른 선 위에 있으면 묶는다
    uf = _UnionFind(lines)
    partial = [ln for ln in geo.lines if ln.shape_id not in resolved_lines]
    for ln in partial:
        a, b = ends[ln.shape_id]
        free_points = ([ln.start] if a is None else []) + ([ln.end] if b is None else [])
        for point in free_points:
            for other in geo.lines:
                if other.shape_id != ln.shape_id and other.distance(*point) <= tol:
                    uf.union(ln.shape_id, other.shape_id)
    groups: dict[str, list[Line]] = {}
    for ln in geo.lines:
        groups.setdefault(uf.find(ln.shape_id), []).append(ln)
    bus_groups = 0
    for members in groups.values():
        if len(members) < 2 or all(m.shape_id in resolved_lines for m in members):
            continue
        sources, targets = set(), set()
        for m in members:
            src, dst, assumed = _directed(m, *ends[m.shape_id])
            if m.shape_id not in resolved_lines:
                direction_assumed += assumed
            if src:
                sources.add(src)
            if dst:
                targets.add(dst)
        if not sources or not targets:
            continue
        via = [m.shape_id for m in members]
        for src in sorted(sources):
            for dst in sorted(targets):
                add_edge(src, dst, via)
        resolved_lines.update(via)
        bus_groups += 1

    # 4) OK/NG 라벨 → 판단 노드에 닿는 연결(나가는 선 + "NG면 위로 되돌아감"처럼 들어오는 선)
    labels = graph.get("edge_label_shapes") or []
    candidates = [e for e in edges if e.get("via") and
                  (geoms.get(e["from"]) in DECISION_GEOMS or geoms.get(e["to"]) in DECISION_GEOMS)]
    pairs = []
    for label in labels:
        box = geo.shapes.get(label["id"])
        if box is None:
            continue
        limit = max(box.w, box.h) + tol
        cx, cy = box.center()
        for edge in candidates:
            d = min(lines[v].distance(cx, cy) for v in edge["via"] if v in lines)
            if d <= limit:
                pairs.append((d, label["id"], id(edge), edge))
    taken_labels, taken_edges = set(), set()
    for d, label_id, edge_key, edge in sorted(pairs, key=lambda p: p[0]):
        if label_id in taken_labels or edge_key in taken_edges or edge.get("label"):
            continue
        label = next(lb for lb in labels if lb["id"] == label_id)
        edge["label"] = label["text"].strip().upper()
        label["attached_to"] = {"from": edge["from"], "to": edge["to"]}
        taken_labels.add(label_id)
        taken_edges.add(edge_key)

    # 도형 묶음(최상위 앵커) — VLM 단계 매핑을 묶음이 걸친 행 범위 안으로 제한할 때 쓴다(merge)
    for node in graph.get("nodes") or []:
        if node["id"] in geo.shape_block:
            node["block"] = geo.shape_block[node["id"]]

    # 5) 공정단계 재매핑(도형 세로 범위와 가장 많이 겹치는 단계)
    stage_changed = 0
    if steps:
        bands = [(st["no"], st.get("title"), row_top_emu(grid, st["rows"][0]), row_top_emu(grid, st["rows"][1] + 1))
                 for st in steps]
        for node in graph.get("nodes") or []:
            box = boxes.get(node["id"])
            if box is None:
                continue
            best = max(bands, key=lambda b: min(box.y + box.h, b[3]) - max(box.y, b[2]))
            if min(box.y + box.h, best[3]) - max(box.y, best[2]) <= 0:
                continue
            if best[0] != node.get("stage_no"):
                node["stage_no_xml"] = node.get("stage_no")
                node["stage_no"], node["stage"] = best[0], best[1]
                node["stage_source"] = "geom"
                stage_changed += 1

    graph["edges"] = edges
    graph["unresolved_connectors"] = [
        u for u in graph.get("unresolved_connectors") or [] if u.get("connector") not in resolved_lines
    ]
    connected = {e["from"] for e in edges} | {e["to"] for e in edges}
    graph["isolated_nodes"] = [sid for sid in node_ids if sid not in connected]
    graph["geom"] = {
        "tol_emu": round(tol),
        "unresolved_before": before_unresolved,
        "unresolved_after": len(graph["unresolved_connectors"]),
        "endpoints_snapped": snapped,
        "bus_groups": bus_groups,
        "edges_added": sum(1 for e in edges if e.get("source") == "geom"),
        "labels_attached": len(taken_labels),
        "labels_total": len(labels),
        "stage_changed": stage_changed,
        "direction_assumed": direction_assumed,
        "nodes_without_geometry": len(node_ids) - len(boxes),
        "unsupported_group_transforms": geo.unsupported_group_transforms,
        "anchor_corrected": geo.anchor_corrected,
        "geom_ms": round((time.perf_counter() - started) * 1000),
    }
    return graph


def reinforce_sections(result, source_path: str, **kwargs) -> dict[str, dict[str, Any]]:
    """``ParseResult``의 흐름도 시트마다 보강 그래프를 만든다(IR은 바꾸지 않음). 시트명 → 보강 그래프."""
    out: dict[str, dict[str, Any]] = {}
    for section in result.ir.get("sections", []):
        graph = section.get("flow_graph")
        if section.get("section_type") != "flowchart" or not graph:
            continue
        loaded = load_sheet_xml(source_path, section["name"])
        if loaded is None:
            continue
        drawing_root, sheet_root = loaded
        out[section["name"]] = reinforce_flow_graph(graph, drawing_root, sheet_root, steps=section.get("steps"), **kwargs)
    return out


__all__ = [
    "Box", "Line", "DrawingGeometry", "drawing_geometry", "load_sheet_xml", "reinforce_flow_graph",
    "reinforce_sections", "default_tolerance", "row_top_emu",
]
