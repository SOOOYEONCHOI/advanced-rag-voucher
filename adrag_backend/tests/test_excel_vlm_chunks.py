"""흐름도 4단계 — 흐름 청크(L6)·적재 진입점 단위 테스트 (2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강, R3-4, D-24 A안).

원본 문서 내용은 쓰지 않고 합성 그래프로 검증한다. 샘플 파일 테스트는 건수만 본다(없으면 건너뜀).
"""
from __future__ import annotations

import os
import warnings
from pathlib import Path
from types import SimpleNamespace

import openpyxl
import pytest

from app.ingest import excel_runner
from app.ingest.excel_runner import ExcelIngestOptions
from app.ingest.excel_vlm import pipeline as flow_pipeline
from app.ingest.excel_vlm.flowchart.chunks import build_flow_chunks
from app.ingest.records import flow_graph_rows

SAMPLE = Path(os.environ.get("NEOCON_SAMPLE_XLSX") or Path(__file__).resolve().parents[2] / "NEOCON_SAMPLE_XLSX.xlsx")

STEPS = [
    {"no": 1, "title": "준비", "rows": [8, 10], "fields": {}},
    {"no": 2, "title": "검사", "rows": [11, 14], "fields": {}},
]
SECTION = {"name": "흐름", "index": 2, "section_type": "flowchart", "steps": STEPS, "revision": None}


def node(sid, text, rng, stage, geom="rect"):
    return {"id": sid, "text": text, "geom": geom, "range": rng, "stage_no": stage}


def edge(a, b, label=None, source="xml", **kw):
    return {"from": a, "to": b, "source": source, "label": label, **kw}


def graph():
    return {
        "nodes": [node("1", "시작\n작업", "D8", 1), node("2", "조립", "D9", 1),
                  node("3", "검사 판단", "D11", 2, "flowChartDecision"), node("4", "재작업", "H11", 2),
                  node("5", "포장", "D13", 2), node("6", "재검 판단", "H13", 2, "flowChartDecision")],
        "edges": [edge("1", "2"), edge("2", "3", source="geom"), edge("3", "5", "OK", "geom"),
                  edge("4", "3", "NG", "geom"), edge("3", "6", "NG", "geom"),
                  edge("6", "5", None, "vlm", confidence="low")],
        "unresolved_connectors": [], "vlm_status": "skipped:not_needed", "review_status": "needs_review",
    }


def chunks():
    return [
        {"chunk_id": "d:02:summary:0", "sheet": "흐름", "content_type": "summary", "text": "개요", "meta": {}},
        {"chunk_id": "d:02:flow_stage:1", "sheet": "흐름", "content_type": "flow_stage", "text": "[단계 1]\n본문\n",
         "meta": {"step_no": 1}},
        {"chunk_id": "d:02:flow_stage:2", "sheet": "흐름", "content_type": "flow_stage", "text": "[단계 2]\n본문",
         "meta": {"step_no": 2}},
        {"chunk_id": "d:02:flow_overview:0", "sheet": "흐름", "content_type": "flow_overview", "text": "XML판", "meta": {}},
        {"chunk_id": "d:03:step:1", "sheet": "다른", "content_type": "step", "text": "다른 시트", "meta": {"step_no": 1}},
    ]


def test_overview_replaced_in_place_and_branches_appended():
    src = chunks()
    out, stats = build_flow_chunks(src, SECTION, graph(), doc_key="d", model="M")
    assert stats == {"overview_replaced": 1, "branches": 2, "stage_lines": 2}
    assert [c["chunk_id"] for c in out] == [c["chunk_id"] for c in src] + ["d:02:flow_branch:3", "d:02:flow_branch:6"]
    assert src[3]["text"] == "XML판" and src[1]["text"] == "[단계 1]\n본문\n"      # 입력은 그대로
    assert out[0] == src[0] and out[4] == src[4]                                   # 다른 청크는 그대로

    overview = out[3]
    text = overview["text"].split("\n")
    assert text[0] == "[M > 흐름 > 공정 흐름]"
    assert "1. 준비: 시작 작업, 조립" in text and "2. 검사: 검사 판단, 재작업, 포장, 재검 판단" in text
    assert "검사 판단 → 포장 (OK)" in text and "재검 판단 → 포장 (확인 필요)" in text
    assert not any("관리자 검수" in line for line in text)                       # 검수 상태는 메타데이터로만
    assert overview["meta"]["shape_range"] == "D7:H14" and overview["meta"]["vlm_status"] == "skipped:not_needed"
    assert overview["meta"]["review_status"] == "needs_review"


def test_branch_chunk_lists_labels_and_skips_other_decisions_label():
    out, _ = build_flow_chunks(chunks(), SECTION, graph(), doc_key="d")
    branch = {c["chunk_id"]: c for c in out}["d:02:flow_branch:3"]
    lines = branch["text"].split("\n")
    assert lines[0] == "[흐름 > 공정 흐름 > 판단: 검사 판단]"
    assert lines[1:4] == ["공정단계: 2. 검사", "판단: 검사 판단", "이전 작업: 조립"]
    assert "OK → 포장" in lines and "NG → 재검 판단" in lines
    assert "NG 표시 선(판단으로 되돌아옴): 재작업 → 검사 판단" in lines
    assert branch["meta"]["step_no"] == 2 and branch["meta"]["shape_range"] == "D7:H14"
    second = {c["chunk_id"]: c for c in out}["d:02:flow_branch:6"]["text"]
    assert "→ 포장 (OK/NG 표시 없음) (확인 필요)" in second
    assert "표시 선" not in second   # "검사 판단 → 재검 판단 (NG)"는 검사 판단의 분기


def test_opposite_label_inferred_only_when_one_side_marked():
    g = graph()
    g["edges"] = [edge("2", "3"), edge("3", "4", "NG", "geom"), edge("3", "5", None, "geom")]
    out, _ = build_flow_chunks(chunks(), SECTION, g, doc_key="d")
    branch = {c["chunk_id"]: c for c in out}["d:02:flow_branch:3"]["text"].splitlines()
    assert "NG → 재작업" in branch and "OK(추정) → 포장" in branch
    assert "검사 판단 → 포장 (OK(추정))" in out[3]["text"].splitlines()
    assert all(e.get("label") is None for e in g["edges"] if e["to"] == "5")   # 그래프는 그대로
    # 같은 판단에 되돌아오는 NG 표시 선이 따로 있으면(OK·NG 모두 있음) 추정하지 않는다
    g["edges"] = [edge("3", "4", "OK", "geom"), edge("3", "5", None, "geom"), edge("4", "3", "NG", "geom")]
    out, _ = build_flow_chunks(chunks(), SECTION, g, doc_key="d")
    assert "→ 포장 (OK/NG 표시 없음)" in {c["chunk_id"]: c for c in out}["d:02:flow_branch:3"]["text"]


def test_stage_lines_and_ranges():
    out, _ = build_flow_chunks(chunks(), SECTION, graph(), doc_key="d")
    stage1, stage2 = out[1], out[2]
    assert stage1["text"].endswith("본문\n흐름도 작업: 시작 작업, 조립\n연결: 시작 작업 → 조립\n연결: 조립 → 검사 판단")
    assert "연결: 조립 → 검사 판단" in stage2["text"] and "연결: 검사 판단 → 포장 (OK)" in stage2["text"] and "분기: 검사 판단: OK → 포장 / NG → 재검 판단" in stage2["text"]
    assert stage1["meta"]["shape_range"] == stage2["meta"]["shape_range"] == "D7:H14"   # 부분 범위는 그룹 도형이 빠짐
    off, stats = build_flow_chunks(chunks(), SECTION, graph(), doc_key="d", append_stage_flow=False)
    assert off[1] == chunks()[1] and stats["stage_lines"] == 0


def test_flow_graph_rows_uses_override():
    ir = {"sections": [{"name": "흐름", "flow_graph": {"nodes": [], "edges": [], "vlm_status": "pending(required)"}}]}
    rows = flow_graph_rows(ir, {"흐름": graph()})
    assert rows[0]["vlm_status"] == "skipped:not_needed" and len(rows[0]["edges"]) == 6
    assert flow_graph_rows(ir)[0]["vlm_status"] == "pending(required)"


def test_enrich_keeps_xml_result_when_sheet_fails(monkeypatch, caplog):
    def broken(*args, **kwargs):
        raise RuntimeError("bad drawing")

    monkeypatch.setattr(flow_pipeline, "load_sheet_xml", broken)
    original = chunks()
    result = SimpleNamespace(ir={"sections": [{**SECTION, "flow_graph": graph()}]}, chunks=original)
    enrichment = flow_pipeline.enrich_flowcharts(result, "x.xlsx", doc_key="d", filename="f.xlsx")
    assert result.chunks is original and enrichment.graphs == {}
    assert enrichment.summary["targets"][0]["status"] == "failed"
    assert "step=flowchart" in caplog.text and "bad drawing" not in caplog.messages[0]


def test_runner_default_off_and_on_without_flowchart(tmp_path):
    xlsx = tmp_path / "a.xlsx"
    wb = openpyxl.Workbook()
    wb.active["A1"] = "값"
    wb.save(xlsx)
    off = excel_runner.run_excel_ingest(str(xlsx), "a.xlsx", "job-1", "")
    assert "flowchart" not in off.summary() and off.flow_graphs == {}
    on = excel_runner.run_excel_ingest(str(xlsx), "a.xlsx", "job-2", "", options=ExcelIngestOptions(flowchart_geom=True))
    assert on.summary()["flowchart"]["targets"] == [] and on.result.chunks == off.result.chunks


@pytest.mark.skipif(not SAMPLE.is_file(), reason="NEOCON_SAMPLE_XLSX 샘플 파일 없음")
def test_sample_flowchart_enrichment_counts(tmp_path):
    warnings.filterwarnings("ignore")
    off = excel_runner.run_excel_ingest(str(SAMPLE), "s.xlsx", "j0", "")
    on = excel_runner.run_excel_ingest(str(SAMPLE), "s.xlsx", "j1", str(tmp_path / "md"), options=ExcelIngestOptions(flowchart_geom=True))
    target = on.summary()["flowchart"]["targets"][0]
    assert target["status"] == "done" and target["unresolved_after"] == 0 and target["vlm_status"] == "skipped:not_needed"
    assert target["overview_replaced"] == 1 and target["branches"] >= 1
    flow_sheet = target["sheet"]
    added = on.result.chunks[len(off.result.chunks):]
    assert added and all(c["content_type"] == "flow_branch" for c in added)
    assert all(a == b for a, b in zip(off.result.chunks, on.result.chunks) if a["sheet"] != flow_sheet)
    assert list(Path(on.md_dir).glob("flow_*.md"))


# ------------------------------------------------------------------ 흐름도 그림(FLOWCHART_IMAGE_ENABLED)
from lxml import etree  # noqa: E402

from app.ingest.excel_chunks import excel_chunks_to_documents  # noqa: E402
from app.ingest.excel_images import ExcelImagePlan, add_flow_images  # noqa: E402
from app.ingest.excel_vlm import render as render_module  # noqa: E402
from app.ingest.excel_vlm.flowchart.render_plan import image_segments  # noqa: E402

XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"


def _anchors(*spans):
    body = "".join(f'<xdr:twoCellAnchor><xdr:from><xdr:col>3</xdr:col><xdr:row>{a - 1}</xdr:row></xdr:from>'
                   f'<xdr:to><xdr:col>8</xdr:col><xdr:row>{b - 1}</xdr:row></xdr:to><xdr:grpSp/></xdr:twoCellAnchor>'
                   for a, b in spans)
    return etree.fromstring(f'<xdr:wsDr xmlns:xdr="{XDR}">{body}</xdr:wsDr>'.encode())


def test_image_segments_follow_top_level_groups():
    # 묶음 (8~10)과 (9~12)는 겹쳐서 합침, (13~14)는 따로 → 그룹을 가로지르지 않는 구역 2개
    segments = image_segments(_anchors((8, 10), (9, 12), (13, 14)), graph())
    assert [(s["rows"], s["range"], s["node_ids"]) for s in segments] == [
        ((8, 12), "D8:H12", ["1", "2", "3", "4"]), ((13, 14), "D13:H14", ["5", "6"])]
    assert image_segments(_anchors((8, 9)), graph()) == []   # 구역에 못 넣은 노드가 있으면 빈 목록


def _fake_render(calls):
    def render(xlsx, sheet, rng, **kw):
        calls.append((rng, kw["dpi"]))
        return SimpleNamespace(png=f"png:{rng}".encode(), width=100, height=50)
    return render


def test_add_images_keys_by_chunk_kind(monkeypatch):
    calls = []
    monkeypatch.setattr(render_module, "render_range_png", _fake_render(calls))
    out, _ = build_flow_chunks(chunks(), SECTION, graph(), doc_key="d")
    enrichment, target = flow_pipeline.FlowchartEnrichment(), {}
    opts = flow_pipeline.FlowchartImageOptions("w", "py", "soffice", 5, dpi=120)
    result = flow_pipeline._add_images(enrichment, target, out, "x.xlsx", SECTION, graph(),
                                       _anchors((8, 12), (13, 14)), opts, "f.xlsx")
    assert calls == [("D8:H12", 120), ("D13:H14", 120)]
    keys = {c["chunk_id"]: c["meta"].get("flow_image_keys") for c in result}
    assert keys["d:02:flow_overview:0"] == ["흐름#1", "흐름#2"]
    assert keys["d:02:flow_branch:3"] == ["흐름#1"] and keys["d:02:flow_branch:6"] == ["흐름#2"]
    assert keys["d:02:flow_stage:1"] == ["흐름#1"] and keys["d:02:flow_stage:2"] == ["흐름#1", "흐름#2"]
    assert keys["d:02:summary:0"] is None and keys["d:03:step:1"] is None
    assert [i["label"] for i in enrichment.images] == ["공정 흐름도 1/2 (공정단계 1~2)", "공정 흐름도 2/2 (공정단계 2)"]
    assert target["images"] == 2


def test_add_images_failure_keeps_chunks(monkeypatch):
    def broken(*args, **kwargs):
        raise render_module.RenderError("soffice 없음")

    monkeypatch.setattr(render_module, "render_range_png", broken)
    out, _ = build_flow_chunks(chunks(), SECTION, graph(), doc_key="d")
    enrichment, target = flow_pipeline.FlowchartEnrichment(), {}
    result = flow_pipeline._add_images(enrichment, target, out, "x.xlsx", SECTION, graph(), _anchors((8, 14)),
                                       flow_pipeline.FlowchartImageOptions("w", "py", "s", 5), "f.xlsx")
    assert result == out and not any("flow_image_keys" in c["meta"] for c in result)
    assert enrichment.images == [] and target["images"] == 0 and target["image_error"] == "RenderError"


def test_flow_images_become_resources_and_lead_chunk_photos():
    plan = ExcelImagePlan()
    images = [{"key": "흐름#1", "sheet": "흐름", "range": "D8:H12", "label": "공정 흐름도 1/1", "png": b"P", "width": 1,
               "height": 2}]
    mapping = add_flow_images(plan, images, "doc", 3, "excel-j")
    row = plan.rows[0]
    assert mapping == {"흐름#1": "doc-v3-f01"}
    assert (row["role_cd"], row["mime_type"], row["from_cell"], row["to_cell"], row["status"]) == (
        "flowchart", "image/png", "D8", "H12", "committed")
    assert row["resource_path"].startswith("documents/doc/resources/doc-v3-f01/original/") and plan.items == []
    docs = excel_chunks_to_documents(
        [{"chunk_id": "d:02:flow_branch:3", "sheet": "흐름", "content_type": "flow_branch", "text": "분기",
          "meta": {"flow_image_keys": ["흐름#1"], "shape_range": "D8:H12"}}],
        resource_ids_by_index={0: ["doc-v3-i0001"]}, flow_image_resources=mapping)
    assert docs[0].metadata["resource_ids"] == ["doc-v3-f01", "doc-v3-i0001"]
    assert docs[0].metadata["source_range"] == "D8:H12"


# 2026.12.16(sooyeon.choi) 수정 - 흐름도 그림 옵션은 ExcelIngestOptions.from_settings에서 만든다
def test_flowchart_image_options_need_both_flags():
    from excel_ingest_fakes import EXCEL_SETTINGS

    base = dict(EXCEL_SETTINGS, sheet_preview_work_root="w", sheet_preview_python="py", sheet_preview_soffice="s",
                sheet_preview_timeout_seconds=9, flowchart_image_dpi=150)

    def image_options(**flags):
        return ExcelIngestOptions.from_settings(SimpleNamespace(**{**base, **flags})).flowchart_image

    assert image_options(flowchart_geom_enabled=False, flowchart_image_enabled=True) is None
    assert image_options(flowchart_geom_enabled=True, flowchart_image_enabled=False) is None
    opts = image_options(flowchart_geom_enabled=True, flowchart_image_enabled=True)
    assert (opts.work_root, opts.timeout_seconds, opts.dpi) == ("w", 9, 150)
