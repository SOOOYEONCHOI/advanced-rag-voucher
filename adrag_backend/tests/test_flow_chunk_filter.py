"""흐름 청크 질문 의도 필터 테스트 (2026.12.01(sooyeon.choi) 추가 - 흐름도 보강 A안, R3-4).

보고서 flowchart-vlm-6.md §4 A안. 기본(꺼짐)에서는 기존 동작과 같아야 한다.
"""
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.graphs.flow_intent import (
    apply_flow_chunk_policy,
    has_flow_intent,
    intent_keywords,
    is_flow_chunk,
)
from app.graphs.nodes.assemble_context import assemble_context


def _chunk(chunk_id, text, content_type, score=0.9):
    return {
        "chunk_id": chunk_id,
        "document_id": "doc-1",
        "text": text,
        "score": score,
        "metadata": {
            "original_filename": "제조표준.xlsx",
            "document_type": "spreadsheet",
            "sheet_name": "제조공정도" if content_type.startswith("flow") else "전장BOX사전검수",
            "source_range": "D7:H14",
            "content_type": content_type,
            "chunk_type": content_type,
            "block_type": content_type,
            "header_path": [],
        },
    }


def _settings(**over):
    base = dict(
        flow_chunk_filter_enabled=True,
        flow_chunk_filter_mode="demote",
        flow_chunk_filter_types="flow_overview,flow_branch",
        flow_chunk_filter_keywords="",
    )
    base.update(over)
    return SimpleNamespace(**base)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("출하 검사에서 NG 나면 어디로 가?", True),
        ("해체 포장 끝나면 다음 작업은?", True),
        ("조립 순서를 알려줘", True),
        ("수입 검사 불합격이면 어떻게 처리해?", True),
        ("제조 공정 흐름을 설명해줘", True),
        ("전장 BOX 사전 검수 항목을 알려줘", False),
        ("Rotor 수입검사 항목은?", False),
        ("Belt Tension 기준값은 얼마야?", False),
        ("", False),
    ],
)
def test_has_flow_intent(query, expected):
    assert has_flow_intent(query, intent_keywords(_settings())) is expected


def test_is_flow_chunk_uses_content_type():
    assert is_flow_chunk(_chunk("a", "t", "flow_branch"))
    assert is_flow_chunk(_chunk("a", "t", "flow_overview"))
    # flow_stage(기존 공정단계 청크)와 표 청크는 기본 대상이 아니다
    assert not is_flow_chunk(_chunk("a", "t", "flow_stage"))
    assert not is_flow_chunk(_chunk("a", "t", "table"))


def _mixed():
    return [
        _chunk("f1", "판단: 전장 BOX 사전 검수", "flow_branch", 0.95),
        _chunk("t1", "검수 항목 표 1", "table", 0.90),
        _chunk("f2", "공정 흐름 개요", "flow_overview", 0.85),
        _chunk("t2", "검수 항목 표 2", "table", 0.80),
    ]


def test_disabled_keeps_order():
    chunks = _mixed()
    out, info = apply_flow_chunk_policy(chunks, "전장 BOX 사전 검수 항목", _settings(flow_chunk_filter_enabled=False))
    assert out is chunks and info["applied"] is False


def test_demote_moves_flow_chunks_to_the_end():
    out, info = apply_flow_chunk_policy(_mixed(), "전장 BOX 사전 검수 항목을 알려줘", _settings())
    assert [c["chunk_id"] for c in out] == ["t1", "t2", "f1", "f2"]
    assert info == {"applied": True, "mode": "demote", "flow_intent": False, "flow_chunks": 2}


def test_drop_removes_flow_chunks():
    out, info = apply_flow_chunk_policy(_mixed(), "전장 BOX 사전 검수 항목을 알려줘", _settings(flow_chunk_filter_mode="drop"))
    assert [c["chunk_id"] for c in out] == ["t1", "t2"] and info["mode"] == "drop"


def test_flow_question_is_untouched():
    chunks = _mixed()
    out, info = apply_flow_chunk_policy(chunks, "출하 검사에서 NG 나면 어디로 가?", _settings())
    assert out is chunks and info["applied"] is False and info["flow_intent"] is True


def test_unknown_mode_falls_back_to_demote():
    out, info = apply_flow_chunk_policy(_mixed(), "검수 항목", _settings(flow_chunk_filter_mode="삭제"))
    assert [c["chunk_id"] for c in out] == ["t1", "t2", "f1", "f2"] and info["mode"] == "demote"


def test_custom_keywords_override_default():
    settings = _settings(flow_chunk_filter_keywords="흐름도")
    assert has_flow_intent("다음 작업은?", intent_keywords(settings)) is False
    assert has_flow_intent("흐름도 보여줘", intent_keywords(settings)) is True


async def _run_assemble(query, settings_over=None):
    state = {
        "reranked_chunks": _mixed(),
        "original_query": query,
        "citation_limit": 2,
        "relevance_threshold": 0.1,
        "timing": {},
    }
    values = dict(
        max_context_chars=10_000,
        relevance_threshold=0.1,
        context_max_chunks_per_document=10,
        flow_chunk_filter_enabled=True,
        flow_chunk_filter_mode="demote",
        flow_chunk_filter_types="flow_overview,flow_branch",
        flow_chunk_filter_keywords="",
    )
    values.update(settings_over or {})
    settings = SimpleNamespace(**values)
    with (
        patch("app.graphs.nodes.assemble_context.get_settings", return_value=settings),
        patch("app.graphs.nodes.assemble_context.get_retrieval_config",
              return_value=SimpleNamespace(context_top_k=2)),
        patch("app.graphs.utils.get_settings", return_value=SimpleNamespace(rag_diagnostic_log=False)),
    ):
        return await assemble_context(state)


@pytest.mark.asyncio
async def test_assemble_context_demotes_flow_chunks_for_item_question():
    """"○○ 항목" 질문: 문맥 2개가 흐름 청크 대신 검수 시트 청크로 채워진다."""
    result = await _run_assemble("전장 BOX 사전 검수 항목을 알려줘")
    assert [c["chunk_id"] for c in result["context_chunks"]] == ["t1", "t2"]


@pytest.mark.asyncio
async def test_assemble_context_keeps_flow_chunks_for_flow_question():
    result = await _run_assemble("출하 검사에서 NG 나면 어디로 가?")
    assert [c["chunk_id"] for c in result["context_chunks"]] == ["f1", "t1"]


@pytest.mark.asyncio
async def test_assemble_context_default_off_keeps_current_behaviour():
    result = await _run_assemble("전장 BOX 사전 검수 항목을 알려줘", {"flow_chunk_filter_enabled": False})
    assert [c["chunk_id"] for c in result["context_chunks"]] == ["f1", "t1"]
