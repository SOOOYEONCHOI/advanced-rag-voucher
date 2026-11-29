"""L3 노드 ID 표시 임시 사본 (2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강, R3-4).

VLM이 그림 속 상자를 노드 ID로 짚게 하려고, 임시 사본의 도형 글자 앞에 ``[N01]`` 같은 짧은 ID를 붙인다(설계 v0.2 §7).
원본은 건드리지 않는다. 사본은 호출한 쪽의 임시 폴더에 만들고 끝나면 지운다.
- 짧은 ID 순서: 도형 세로 위치(행) → 가로 위치(열) → 도형 ID. 공정단계는 보강 단계마다 바뀔 수 있어 쓰지 않는다.
  같은 파일이면 항상 같은 ID가 나온다.
- 글꼴·크기는 그대로 두고 첫 글자 조각(``a:t``) 앞에만 붙인다.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Any

from lxml import etree

from excel_ingest.ooxml import NS, Workbook, col_index

_A1 = re.compile(r"([A-Z]+)(\d+)")


def _sort_key(node: dict[str, Any]) -> tuple:
    m = _A1.match(node.get("range") or "")
    row, col = (int(m[2]), col_index(m[1])) if m else (0, 0)
    return (row, col, int(node["id"]) if str(node["id"]).isdigit() else 0)


def assign_short_ids(graph: dict[str, Any]) -> dict[str, str]:
    """도형 ID → 짧은 ID(N01…)."""
    nodes = sorted(graph.get("nodes") or [], key=_sort_key)
    width = max(2, len(str(len(nodes))))
    return {n["id"]: f"N{i:0{width}d}" for i, n in enumerate(nodes, 1)}


def _drawing_part(wb: Workbook, sheet_name: str) -> str | None:
    sheet = next((s for s in wb.sheets() if s["name"] == sheet_name), None)
    if sheet is None:
        return None
    parts = [t for (typ, t, _) in wb.rels(sheet["xml"]).values() if typ == "drawing"]
    return parts[0] if parts else None


def label_drawing_xml(raw: bytes, short_ids: dict[str, str]) -> tuple[bytes, int]:
    """drawing XML의 도형 글자 앞에 ``[N..] ``를 붙인다. (바뀐 XML, 붙인 개수)."""
    root = etree.fromstring(raw)
    labeled = 0
    for sp in root.iter("{%s}sp" % NS["xdr"]):
        nv = sp.find(".//xdr:cNvPr", NS)
        short = short_ids.get(nv.get("id")) if nv is not None else None
        first = sp.find("xdr:txBody//a:t", NS)
        if short is None or first is None:
            continue
        first.text = f"[{short}] {first.text or ''}"
        labeled += 1
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True), labeled


def make_labeled_copy(source_path: str, dest_path: str, sheet_name: str, short_ids: dict[str, str]) -> int:
    """노드 ID를 붙인 사본을 만든다. 붙인 개수를 돌려준다(시트·drawing이 없으면 0, 사본은 원본과 같음)."""
    wb = Workbook(source_path)
    try:
        part = _drawing_part(wb, sheet_name)
    finally:
        wb.z.close()
    labeled = 0
    Path(dest_path).parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(source_path) as src, zipfile.ZipFile(dest_path, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            if part and info.filename == part:
                data, labeled = label_drawing_xml(data, short_ids)
            dst.writestr(info, data)
    return labeled
