"""흐름도 VLM 보강 3단계 — 이름 매칭·프롬프트·VLM 답 병합·호출 단위 테스트 (2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강, R3-4).

원본 문서 내용은 쓰지 않고 합성 그래프로 검증한다. 실제 Gemma 호출 결과는 보고서 flowchart-vlm-3.md.
"""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from app.ingest.excel_vlm import client as client_module
from app.ingest.excel_vlm.client import VisionClient, VlmCallError
from app.ingest.excel_vlm.flowchart.merge import VlmParseError, merge_vlm, parse_json
from app.ingest.excel_vlm.flowchart.prompt import build_messages, build_user_text, response_schema
from app.ingest.excel_vlm.flowchart.stage_match import match_stages_by_name

STEPS = [
    {"no": 1, "title": "입고", "rows": [8, 10], "fields": {"공정단계": "입고"}},
    {"no": 2, "title": "중간", "rows": [11, 11], "fields": {"공정단계": "중간\n검수"}},
    {"no": 3, "title": "출하", "rows": [12, 12], "fields": {"공정단계": "출하 검수"}},
    {"no": 4, "title": "완료", "rows": [20, 21], "fields": {"공정단계": "완료"}},
]


def node(sid, text, geom="rect", stage=1, rng="D8", block=0):
    return {"id": sid, "text": text, "geom": geom, "range": rng, "stage_no": stage, "stage": None, "block": block}


def graph(nodes, edges=(), unresolved=()):
    return {"nodes": nodes, "edges": [{"from": a, "to": b, "source": "xml", "verified": False} for a, b in edges],
            "unresolved_connectors": [{"connector": c} for c in unresolved], "isolated_nodes": [],
            "edge_label_shapes": []}


# ------------------------------------------------------------------ 이름 매칭
def test_stage_name_match_uses_full_cell_and_block_limit():
    g = graph([
        node("1", "중간 검수", "flowChartDecision", stage=1, rng="D9"),       # 셀 전체 "중간\n검수" → 2
        node("2", "출하 검수 Sheet 항목", stage=1, rng="I9:L12"),             # → 3
        node("3", "작업 완료", "roundRect", stage=3, rng="D12"),              # "완료"는 2자라 후보 아님
        node("4", "VOC 조치 완료", stage=4, rng="D20", block=1),
    ])
    out, changed = match_stages_by_name(g, STEPS)
    stages = {n["id"]: (n["stage_no"], n.get("stage_source")) for n in out["nodes"]}
    assert changed == 2
    assert stages == {"1": (2, "name"), "2": (3, "name"), "3": (3, None), "4": (4, None)}
    assert out["nodes"][0]["stage_no_xml"] == 1 and g["nodes"][0]["stage_no"] == 1  # 입력은 그대로


def test_stage_name_match_respects_block_rows():
    steps = STEPS + [{"no": 5, "title": "출하 검수 반복", "rows": [30, 31], "fields": {"공정단계": "출하 검수 반복"}}]
    g = graph([node("1", "출하 검수 반복 확인", stage=1, rng="D9:D12", block=0)])
    out, changed = match_stages_by_name(g, steps)
    assert (changed, out["nodes"][0]["stage_no"]) == (1, 3)   # 5단계(30~31행)는 묶음(9~12행) 밖


# ------------------------------------------------------------------ 프롬프트
def test_prompt_lists_ids_hints_and_schema_enums():
    g = graph([node("10", "판단", "flowChartDecision"), node("20", "작업", stage=2)], edges=[("10", "20")])
    ids = {"10": "N01", "20": "N02"}
    text = build_user_text(g, ids, STEPS, 2)
    assert "N01 | 판단 | 판단 | 위치 단계 1" in text and "N01 -> N02" in text
    assert "N01" in text.split("[할 일]")[1]                     # 분기 부족 판단 노드를 묻는다
    assert "선이 보이지 않으면" in text
    schema = response_schema(ids, STEPS)
    edge = schema["properties"]["edges"]["items"]["properties"]
    assert edge["from"]["enum"] == ["N01", "N02"]
    assert schema["properties"]["node_stage"]["items"]["properties"]["stage_no"]["enum"] == [1, 2, 3, 4]
    messages = build_messages(g, ids, STEPS, [b"png1", b"png2"])
    assert [p["type"] for p in messages[1]["content"]] == ["text", "image_url", "image_url"]


# ------------------------------------------------------------------ 병합
def test_parse_json_accepts_code_fence_and_rejects_garbage():
    assert parse_json('```json\n{"edges": []}\n```') == {"edges": []}
    with pytest.raises(VlmParseError):
        parse_json("모르겠습니다")


def _ids():
    return {"1": "N01", "2": "N02", "3": "N03"}


def test_merge_drops_unknown_self_duplicate_and_reversal():
    g = graph([node("1", "A"), node("2", "B"), node("3", "C")], edges=[("1", "2")], unresolved=["9"])
    answer = {"edges": [
        {"from": "N99", "to": "N01", "label": "NONE", "confidence": "high"},
        {"from": "N01", "to": "N01", "label": "NONE", "confidence": "high"},
        {"from": "N01", "to": "N02", "label": "NONE", "confidence": "high"},
        {"from": "N02", "to": "N01", "label": "NONE", "confidence": "high"},
        {"from": "N02", "to": "N03", "label": "OK", "confidence": "medium", "evidence": "화살표"},
    ], "node_stage": [], "conflicts": [{"from": "N01", "to": "N02", "reason": "방향 반대"}], "unknown": ["N03"]}
    out, stats = merge_vlm(g, answer, _ids(), STEPS)
    assert stats.dropped == {"unknown_id": 1, "self_loop": 1, "duplicate": 1, "reverses_confirmed": 1}
    added = [e for e in out["edges"] if e["source"] == "vlm"]
    assert added == [{"from": "2", "to": "3", "source": "vlm", "verified": False, "confidence": "medium",
                      "evidence": "화살표", "label": "OK"}]
    assert out["vlm_conflicts"] == [{"from": "1", "to": "2", "reason": "방향 반대"}]
    assert out["vlm_unknown"] == ["3"]
    assert [e for e in g["edges"] if e["source"] == "vlm"] == []   # 입력은 그대로


def test_merge_marks_edges_without_line_evidence_low():
    g = graph([node("1", "A", "flowChartDecision"), node("2", "B"), node("3", "C")], edges=[("1", "2")])
    answer = {"edges": [{"from": "N01", "to": "N03", "label": "NG", "confidence": "high"}],
              "node_stage": [], "conflicts": [], "unknown": []}
    out, stats = merge_vlm(g, answer, _ids(), STEPS)
    edge = out["edges"][-1]
    assert (edge["confidence"], edge["rule"], stats.low_confidence) == ("low", "no_line_evidence", 1)


def test_merge_cycle_and_duplicate_label_rules():
    g = graph([node("1", "A", "flowChartDecision"), node("2", "B"), node("3", "C"), node("4", "D")],
              edges=[("1", "2"), ("2", "3"), ("3", "4")], unresolved=["9"])
    g["edges"][0]["label"] = "OK"
    answer = {"edges": [
        {"from": "N04", "to": "N02", "label": "NONE", "confidence": "high"},    # 판단 아닌 곳에서 시작하는 순환
        {"from": "N01", "to": "N03", "label": "OK", "confidence": "high"},      # 같은 판단에 OK 두 개
    ], "node_stage": [], "conflicts": [], "unknown": []}
    out, _ = merge_vlm(g, answer, {**_ids(), "4": "N04"}, STEPS)
    rules = {(e["from"], e["to"]): e.get("rule") for e in out["edges"] if e["source"] == "vlm"}
    assert rules == {("4", "2"): "cycle_not_from_decision", ("1", "3"): "duplicate_label"}


def test_merge_stage_limits():
    g = graph([node("1", "A", rng="D8:D12"), node("2", "B", rng="D9"), node("3", "C", rng="D10")])
    answer = {"edges": [], "conflicts": [], "unknown": [], "node_stage": [
        {"node": "N01", "stage_no": 3},     # 묶음(8~12행) 안 → 반영
        {"node": "N02", "stage_no": 4},     # 4단계(20~21행)는 묶음 밖 → 버림
        {"node": "N03", "stage_no": 9},     # 없는 단계 → 버림
    ]}
    out, stats = merge_vlm(g, answer, _ids(), STEPS)
    n1 = out["nodes"][0]
    assert (n1["stage_no"], n1["stage"], n1["stage_no_xml"], n1["stage_source"]) == (3, "출하", 1, "vlm")
    assert stats.dropped == {"stage_outside_block": 1, "bad_stage": 1} and stats.stage_changed == 1


# ------------------------------------------------------------------ 호출
_REAL_ASYNC_CLIENT = httpx.AsyncClient


def _patch_transport(monkeypatch, handler):
    monkeypatch.setattr(client_module.httpx, "AsyncClient",
                        lambda **kw: _REAL_ASYNC_CLIENT(transport=httpx.MockTransport(handler), **kw))


def test_client_retries_without_schema_on_400(monkeypatch):
    seen = []

    def handler(request):
        body = json.loads(request.content)
        seen.append(("response_format" in body, request.headers.get("authorization")))
        if "response_format" in body:
            return httpx.Response(400, json={"error": "unsupported"})
        return httpx.Response(200, json={"model": "m", "choices": [{"message": {"content": "{}"}}],
                                         "usage": {"prompt_tokens": 5, "completion_tokens": 2}})

    _patch_transport(monkeypatch, handler)
    resp = asyncio.run(VisionClient("http://vlm", "k", "m").chat([], schema={"type": "object"}))
    assert seen == [(True, "Bearer k"), (False, "Bearer k")]
    assert (resp.text, resp.retries, resp.used_response_format, resp.prompt_tokens) == ("{}", 1, False, 5)


def test_client_errors_and_health(monkeypatch):
    _patch_transport(monkeypatch, lambda request: httpx.Response(500))
    with pytest.raises(VlmCallError, match="HTTP 500"):
        asyncio.run(VisionClient("http://vlm", "", "m").chat([]))
    _patch_transport(monkeypatch, lambda request: httpx.Response(200, json={"data": [{"id": "m"}]}))
    assert asyncio.run(VisionClient("http://vlm", "", "m").health()) is True
    assert asyncio.run(VisionClient("http://vlm", "", "other").health()) is False
    with pytest.raises(VlmCallError):
        VisionClient("", "", "m")
