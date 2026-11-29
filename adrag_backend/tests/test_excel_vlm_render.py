"""흐름도 VLM 보강 2단계 — 노드 ID 사본·렌더링 도우미 단위 테스트 (2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강, R3-4).

LibreOffice 실제 렌더링은 dev 컨테이너에서 ``scripts/try_excel_vlm.py --render``로 확인한다(보고서 flowchart-vlm-2).
여기서는 합성 데이터로 사본·범위·PDF→PNG·나누기·워커 인자만 검증한다.
"""
from __future__ import annotations

import io
import subprocess
import zipfile
from pathlib import Path

import pytest
from lxml import etree
from PIL import Image, ImageDraw

from app.ingest.excel_vlm.flowchart.label_copy import assign_short_ids, label_drawing_xml, make_labeled_copy
from app.ingest.excel_vlm.flowchart.render_plan import render_range
from app.ingest.excel_vlm.render import pdf_to_png, split_image
from app.services import sheet_preview_service

XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"


def _drawing(*shapes: tuple[str, str]) -> bytes:
    body = "".join(
        f'<xdr:twoCellAnchor><xdr:sp><xdr:nvSpPr><xdr:cNvPr id="{sid}" name="s"/></xdr:nvSpPr>'
        f'<xdr:txBody><a:p><a:r><a:t>{text}</a:t></a:r><a:r><a:t>뒤</a:t></a:r></a:p></xdr:txBody></xdr:sp>'
        f'</xdr:twoCellAnchor>' for sid, text in shapes
    )
    return f'<xdr:wsDr xmlns:xdr="{XDR}" xmlns:a="{A}">{body}</xdr:wsDr>'.encode()


def _xlsx(path: Path, drawing: bytes) -> None:
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml",
                   f'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="{rel}">'
                   '<sheets><sheet name="흐름" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   f'<Relationship Id="rId1" Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", "<worksheet/>")
        z.writestr("xl/worksheets/_rels/sheet1.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   f'<Relationship Id="rId1" Type="{rel}/drawing" Target="../drawings/drawing1.xml"/></Relationships>')
        z.writestr("xl/drawings/drawing1.xml", drawing)
        z.writestr("docProps/extra.bin", b"\x00\x01")


def _graph():
    return {"nodes": [
        {"id": "30", "text": "C", "range": "D20", "stage_no": 2},
        {"id": "10", "text": "A", "range": "D8:E9", "stage_no": 1},
        {"id": "20", "text": "B", "range": "H8", "stage_no": 1},
        {"id": "40", "text": "D", "range": "F12:K14", "stage_no": None},
    ]}


def test_short_ids_follow_position_not_stage():
    # 행 → 열 순서. 공정단계는 보강 단계마다 바뀌므로 쓰지 않는다
    assert assign_short_ids(_graph()) == {"10": "N01", "20": "N02", "40": "N03", "30": "N04"}


def test_label_drawing_xml_prefixes_first_run_only():
    raw, count = label_drawing_xml(_drawing(("10", "가"), ("99", "나")), {"10": "N01"})
    texts = etree.fromstring(raw).xpath("//a:t/text()", namespaces={"a": A})
    assert count == 1
    assert texts == ["[N01] 가", "뒤", "나", "뒤"]


def test_make_labeled_copy_keeps_other_parts(tmp_path):
    src, dst = tmp_path / "src.xlsx", tmp_path / "out" / "dst.xlsx"
    _xlsx(src, _drawing(("10", "가")))
    assert make_labeled_copy(str(src), str(dst), "흐름", {"10": "N01"}) == 1
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(dst) as b:
        assert a.namelist() == b.namelist()
        assert a.read("docProps/extra.bin") == b.read("docProps/extra.bin")
        assert "[N01] 가".encode() in b.read("xl/drawings/drawing1.xml")
        assert b"[N01]" not in a.read("xl/drawings/drawing1.xml")  # 원본은 그대로
    assert make_labeled_copy(str(src), str(tmp_path / "x.xlsx"), "없는시트", {"10": "N01"}) == 0


def test_render_range_includes_stage_columns_and_header():
    section = {"steps": [{"no": 1, "rows": [8, 11]}, {"no": 2, "rows": [12, 22]}]}
    assert render_range(section, _graph()) == "A7:K22"
    assert render_range({"steps": []}, {"nodes": []}) is None


def test_pdf_to_png_trims_white_margin(tmp_path):
    page = Image.new("RGB", (600, 800), "white")
    ImageDraw.Draw(page).rectangle([100, 200, 300, 400], outline="black", width=4)
    buffer = io.BytesIO()
    page.save(buffer, format="PDF", resolution=72)
    png, width, height = pdf_to_png(buffer.getvalue(), dpi=72)
    assert Image.open(io.BytesIO(png)).size == (width, height)
    assert 200 <= width <= 230 and 200 <= height <= 230


def _png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_split_image_cuts_at_blank_row_with_overlap():
    # 높이 1000, 상자들 사이 빈 줄이 470~490 → 반으로 나눌 때 그 근처에서 자른다
    image = Image.new("RGB", (300, 1000), "white")
    draw = ImageDraw.Draw(image)
    for top in (20, 260, 500, 740):
        draw.rectangle([20, top, 280, top + 220], fill="black")
    draw.rectangle([0, 480, 299, 482], fill="white")
    tiles = split_image(_png(image), max_px=600, overlap=0.05)
    assert len(tiles) == 2
    (a1, a2), (b1, b2) = tiles[0][0], tiles[1][0]
    cut = a2 - 50
    assert 480 <= cut <= 500 and b1 == cut - 50 and a1 == 0 and b2 == 1000


def test_split_image_single_when_small():
    tiles = split_image(_png(Image.new("RGB", (200, 300), "white")), max_px=2048)
    assert len(tiles) == 1 and tiles[0][0] == (0, 300)


@pytest.mark.parametrize("highlight, expected", [(True, False), (False, True)])
def test_sheet_preview_passes_no_highlight(monkeypatch, tmp_path, highlight, expected):
    seen = {}

    class FakeProcess:
        returncode = 0

        def __init__(self, command, **kwargs):
            seen["command"] = command
            Path(command[command.index("--output") + 1]).write_bytes(b"%PDF-1.4")

        def communicate(self, timeout=None):
            return "", ""

    monkeypatch.setattr(subprocess, "Popen", FakeProcess)
    worker = tmp_path / "worker.py"
    worker.write_text("")
    source = tmp_path / "a.xlsx"
    source.write_bytes(b"x")
    sheet_preview_service._render_sheet_preview(
        source, "시트", "A1:B2", work_root=tmp_path, worker_path=worker,
        python_executable="python", soffice_executable="python", timeout_seconds=5, highlight=highlight,
    )
    assert ("--no-highlight" in seen["command"]) is expected
