from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.graphs.nodes.assemble_context import (
    _CONTEXT_TOKEN_SAFETY_MARGIN,
    _prompt_tokens,
    assemble_context,
)
from app.graphs.nodes.format_citations import format_citations
from app.prompts.templates import build_rag_messages
from app.utils.citation_parser import compact_citations, extract_citation_ids


# 2026.07.10(sooyeon.choi) 수정 - 공백 인용 허용과 줄 시작 번호 목록 제외 규칙 회귀 검증
@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("내용입니다[1].", [1]),
        ("내용입니다 [1].", [1]),
        ("내용입니다\t[1].", [1]),
        ("내용입니다 [1][2].", [1, 2]),
        ("내용입니다 [1] [2].", [1, 2]),
        ("첫 문장 [1]. 둘째 문장 [1].", [1, 1]),
        ("[1] 첫 번째 항목", []),
        ("  [2] 두 번째 항목", []),
        ("- [3] 세 번째 항목", []),
        ("[1] 항목\n설명입니다 [2].", [2]),
    ],
)
def test_extract_citation_ids(answer, expected):
    assert extract_citation_ids(answer) == expected


def _chunk(chunk_id, document_id, text, score):
    return {
        "chunk_id": chunk_id,
        "document_id": document_id,
        "text": text,
        "score": score,
        "metadata": {
            "filename": f"{document_id}.pdf",
            "section_name": "기준",
            "header_path": [],
            "page_number": 1,
        },
    }


@pytest.mark.asyncio
async def test_assemble_context_returns_only_numbered_context_chunks():
    # 2026.07.10(sooyeon.choi) 수정 - 중복 제거 후 final_context 번호와 context_chunks 순서가 같은지 검증
    first = _chunk("chunk-a", "doc-a", "첫 번째 실제 컨텍스트", 0.9)
    duplicate = _chunk("chunk-a-copy", "doc-copy", "첫 번째 실제 컨텍스트", 0.8)
    second = _chunk("chunk-b", "doc-b", "두 번째 실제 컨텍스트", 0.7)
    state = {
        "reranked_chunks": [first, duplicate, second],
        "citation_limit": 3,
        "relevance_threshold": 0.1,
        "timing": {},
    }
    settings = SimpleNamespace(
        max_context_chars=10_000,
        relevance_threshold=0.1,
        context_max_chunks_per_document=2,
    )

    with (
        patch(
            "app.graphs.nodes.assemble_context.get_settings",
            return_value=settings,
        ),
        patch(
            "app.graphs.nodes.assemble_context.get_retrieval_config",
            return_value=SimpleNamespace(context_top_k=3),
        ),
        # 2026.07.10(sooyeon.choi) 수정 - 진단 로그 설정도 테스트 환경 값으로 고정
        patch(
            "app.graphs.utils.get_settings",
            return_value=SimpleNamespace(rag_diagnostic_log=False),
        ),
    ):
        result = await assemble_context(state)

    assert result["context_chunk_count"] == 2
    assert result["context_chunks"] == [first, second]
    assert "[1]" in result["final_context"]
    assert "[2]" in result["final_context"]


@pytest.mark.asyncio
async def test_assemble_context_respects_full_prompt_token_budget():
    first = _chunk("chunk-a", "doc-a", "안전 " * 100, 0.9)
    second = _chunk("chunk-b", "doc-b", "관리 " * 100, 0.8)
    question = "안전 기준을 알려줘"
    first_context = f"[1] [doc-a.pdf] 기준\n{first['text']}"
    first_prompt_tokens = _prompt_tokens(question, first_context, 1)
    settings = SimpleNamespace(
        max_context_chars=10_000,
        relevance_threshold=0.1,
        context_max_chunks_per_document=2,
        vllm_max_model_len=first_prompt_tokens + _CONTEXT_TOKEN_SAFETY_MARGIN + 100,
        vllm_max_tokens=100,
    )
    state = {
        "original_query": question,
        "reranked_chunks": [first, second],
        "citation_limit": 2,
        "relevance_threshold": 0.1,
        "timing": {},
    }

    with (
        patch("app.graphs.nodes.assemble_context.get_settings", return_value=settings),
        patch(
            "app.graphs.nodes.assemble_context.get_retrieval_config",
            return_value=SimpleNamespace(context_top_k=2),
        ),
        patch(
            "app.graphs.utils.get_settings",
            return_value=SimpleNamespace(rag_diagnostic_log=False),
        ),
    ):
        result = await assemble_context(state)

    assert result["context_chunks"] == [first]
    assert second["text"] not in result["final_context"]


@pytest.mark.asyncio
@pytest.mark.parametrize("budget_kind", ["characters", "tokens"])
async def test_assemble_context_skips_oversized_spreadsheet_and_keeps_citation_mapping(budget_kind):
    oversized = _chunk("large", "doc-a", "Process Fan 1400 RPM", 0.99)
    oversized["metadata"].update({
        "document_type": "spreadsheet",
        "display_markdown": "| Process Fan | 1400 RPM |\n" * 1000,
    })
    smaller = _chunk("small", "doc-a", "Process Fan 1400 RPM test", 0.9)
    settings = SimpleNamespace(
        max_context_chars=500 if budget_kind == "characters" else 100_000,
        relevance_threshold=0.25,
        context_max_chunks_per_document=2,
        vllm_max_model_len=8192,
        vllm_max_tokens=2048,
    )
    with (
        patch("app.graphs.nodes.assemble_context.get_settings", return_value=settings),
        patch("app.graphs.nodes.assemble_context.get_retrieval_config",
              return_value=SimpleNamespace(context_top_k=2)),
        patch("app.graphs.utils.get_settings",
              return_value=SimpleNamespace(rag_diagnostic_log=False)),
    ):
        result = await assemble_context({
            "original_query": "Process Fan 1400 RPM",
            "reranked_chunks": [oversized, smaller],
            "timing": {},
        })

    assert result["context_chunks"] == [smaller]
    assert result["context_chunk_count"] == 1
    assert result["final_context"].startswith("[1] ")
    assert smaller["text"] in result["final_context"]
    assert "[2]" not in result["final_context"]
    assert len(result["final_context"]) <= settings.max_context_chars
    assert _prompt_tokens("Process Fan 1400 RPM", result["final_context"], 1) <= (
        settings.vllm_max_model_len - settings.vllm_max_tokens - _CONTEXT_TOKEN_SAFETY_MARGIN
    )


@pytest.mark.asyncio
async def test_format_citations_uses_context_chunk_numbering():
    # 2026.07.10(sooyeon.choi) 수정 - reranked 중간 청크가 제외돼도 [2]가 실제 두 번째 컨텍스트를 가리키는지 검증
    removed_chunk = _chunk("removed", "removed-doc", "제외된 중복 청크", 0.99)
    first_context = _chunk("chunk-a", "doc-a", "첫 번째 실제 컨텍스트", 0.8)
    second_context = _chunk("chunk-b", "doc-b", "두 번째 실제 컨텍스트", 0.7)
    state = {
        "generated_answer": "두 번째 문서의 내용입니다 [2].",
        "reranked_chunks": [first_context, removed_chunk, second_context],
        "context_chunks": [first_context, second_context],
        "context_chunk_count": 2,
        "citation_limit": 2,
        "original_query": "두 번째 문서",
        "preprocess_result": {"extracted_keywords": ["두 번째"]},
        "timing": {},
    }

    with (
        patch(
            "app.graphs.nodes.format_citations.get_settings",
            return_value=SimpleNamespace(max_citation_results=2),
        ),
        patch("app.graphs.nodes.format_citations.ManualDisplayService"),
    ):
        result = await format_citations(state)

    assert [c["citation_id"] for c in result["citations"]] == [2]
    assert result["citations"][0]["chunk_id"] == "chunk-b"
    assert result["citations"][0]["document_id"] == "doc-b"


@pytest.mark.asyncio
async def test_format_citations_keeps_all_valid_references_in_id_order():
    # 2026.07.10(sooyeon.choi) 수정 - score 정렬/후처리 제한 없이 본문이 사용한 유효 ID를 보존하는지 검증
    context_chunks = [
        _chunk("chunk-a", "doc-a", "첫 번째", 0.1),
        _chunk("chunk-b", "doc-b", "두 번째", 0.9),
        _chunk("chunk-c", "doc-c", "세 번째", 0.5),
    ]
    state = {
        "generated_answer": "근거입니다 [3]. 추가 근거입니다 [1]. 범위 밖 [99].",
        "context_chunks": context_chunks,
        "context_chunk_count": 3,
        "citation_limit": 3,
        "original_query": "근거",
        "preprocess_result": {},
        "timing": {},
    }

    with (
        patch(
            "app.graphs.nodes.format_citations.get_settings",
            return_value=SimpleNamespace(max_citation_results=3),
        ),
        patch("app.graphs.nodes.format_citations.ManualDisplayService"),
    ):
        result = await format_citations(state)

    assert [c["citation_id"] for c in result["citations"]] == [1, 3]
    assert [c["chunk_id"] for c in result["citations"]] == ["chunk-a", "chunk-c"]
    assert [c["document_id"] for c in result["citations"]] == ["doc-a", "doc-c"]


# 2026.08.20(sooyeon.choi) 수정 - Excel Markdown과 시트·셀 위치가 컨텍스트/인용에 유지되는지 검증
@pytest.mark.asyncio
async def test_spreadsheet_context_and_citation_use_display_markdown():
    chunk = _chunk("excel-chunk", "excel-doc", "품명: 모터\n수량: 2", 0.9)
    chunk["metadata"].update({
        "filename": "parts.xlsx",
        "document_type": "spreadsheet",
        "display_markdown": "| 품명 | 수량 |\n| --- | --- |\n| 모터 | 2 |",
        "sheet_name": "부품",
        "source_range": "A2:B2",
        "resource_ids": ["resource-1"],
    })
    state = {
        "reranked_chunks": [chunk],
        "citation_limit": 1,
        "relevance_threshold": 0.1,
        "timing": {},
    }
    settings = SimpleNamespace(
        max_context_chars=10_000,
        relevance_threshold=0.1,
        context_max_chunks_per_document=2,
        max_citation_results=1,
    )

    with (
        patch("app.graphs.nodes.assemble_context.get_settings", return_value=settings),
        patch(
            "app.graphs.nodes.assemble_context.get_retrieval_config",
            return_value=SimpleNamespace(context_top_k=1),
        ),
        patch(
            "app.graphs.utils.get_settings",
            return_value=SimpleNamespace(rag_diagnostic_log=False),
        ),
    ):
        context_result = await assemble_context(state)

    assert "[parts.xlsx] 부품 A2:B2" in context_result["final_context"]
    assert "| 품명 | 수량 |" in context_result["final_context"]
    assert "품명: 모터" not in context_result["final_context"]

    citation_state = {
        "generated_answer": "모터 수량은 2입니다 [1].",
        "context_chunks": [chunk],
        "context_chunk_count": 1,
        "citation_limit": 1,
        "original_query": "모터 수량",
        "preprocess_result": {},
        "timing": {},
    }
    with (
        patch("app.graphs.nodes.format_citations.get_settings", return_value=settings),
        patch("app.graphs.nodes.format_citations.ManualDisplayService"),
    ):
        citation_result = await format_citations(citation_state)

    citation = citation_result["citations"][0]
    assert citation["chunk_text"].startswith("| 품명 | 수량 |")
    assert citation["document_type"] == "spreadsheet"
    assert citation["original_filename"] == "parts.xlsx"
    assert citation["sheet_name"] == "부품"
    assert citation["source_range"] == "A2:B2"
    assert citation["display_markdown"].startswith("| 품명 | 수량 |")
    assert citation["resource_ids"] == ["resource-1"]


# 2026.12.09(sooyeon.choi) 추가 - 답변 [n] 인용 번호 정리(CITATION_COMPACT_ENABLED)·인용 규칙 판(CITATION_STYLE)
@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("체결합니다[1][1].", "체결합니다[1]."),
        ("체결합니다[3][1][3].", "체결합니다[1][3]."),
        ("체결합니다 [2] [1].", "체결합니다 [1][2]."),
        # 같은 줄(문단)에서는 마지막 묶음에만 남긴다
        ("A입니다[1]. B입니다[1]. C입니다[1][2].", "A입니다. B입니다. C입니다[1][2]."),
        ("A입니다 [1]. B입니다 [2].", "A입니다 [1]. B입니다 [2]."),
        # 2026.12.10(sooyeon.choi) 수정 - 묶음(목록·표) 단위: 같은 번호는 마지막 항목·행에만
        ("- 1단계[1][2]\n- 2단계[1][2]\n- 3단계[2]", "- 1단계\n- 2단계[1]\n- 3단계[2]"),
        ("| 체결[1] | 확인[1] |\n| 조임[1] | 점검[1] |", "| 체결 | 확인 |\n| 조임 | 점검[1] |"),
        # 빈 줄·제목 줄로 나뉜 묶음은 각각 유지
        ("- 1단계[1]\n\n- 2단계[1]", "- 1단계[1]\n\n- 2단계[1]"),
        ("개요입니다[1].\n### 절차\n- 체결[1]", "개요입니다[1].\n### 절차\n- 체결[1]"),
        ("**1. 체결**\n* A입니다[1][IMG:x1].\n* B입니다[1][IMG:x1].", "**1. 체결**\n* A입니다[IMG:x1].\n* B입니다[1][IMG:x1]."),
        # 사진 배지·줄 시작 번호 목록·코드 블록은 그대로
        ("체결합니다[1][IMG:aaa111]. 확인합니다[1].", "체결합니다[IMG:aaa111]. 확인합니다[1]."),
        ("[1] 첫 항목 설명[1]", "[1] 첫 항목 설명[1]"),
        ("```\nx[1] y[1]\n```", "```\nx[1] y[1]\n```"),
        ("인용 없음", "인용 없음"),
        ("", ""),
    ],
)
def test_compact_citations(answer, expected):
    assert compact_citations(answer) == expected


def test_compact_citations_keeps_cited_id_set():
    answer = "가[2][1]. 나[1].\n\n| a[3] | b[3][2] |\n- 다[4][4]"
    assert set(extract_citation_ids(compact_citations(answer))) == set(extract_citation_ids(answer))


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [False, True])
async def test_format_citations_compacts_answer_only_when_enabled(enabled):
    context_chunks = [_chunk("chunk-a", "doc-a", "첫 번째", 0.9), _chunk("chunk-b", "doc-b", "두 번째", 0.8)]
    answer = "가입니다[1]. 나입니다[1][2][2]."
    state = {
        "generated_answer": answer,
        "context_chunks": context_chunks,
        "context_chunk_count": 2,
        "citation_limit": 2,
        "original_query": "질문",
        "preprocess_result": {},
        "timing": {},
    }
    with (
        patch(
            "app.graphs.nodes.format_citations.get_settings",
            return_value=SimpleNamespace(max_citation_results=2, citation_compact_enabled=enabled),
        ),
        patch("app.graphs.nodes.format_citations.ManualDisplayService"),
    ):
        result = await format_citations(state)

    assert [c["citation_id"] for c in result["citations"]] == [1, 2]
    if enabled:
        assert result["generated_answer"] == "가입니다. 나입니다[1][2]."
    else:
        assert "generated_answer" not in result


def test_citation_style_prompt_variants():
    sentence = build_rag_messages("질문", "문맥", "[1], [2]")[0]["content"]
    assert sentence == build_rag_messages("질문", "문맥", "[1], [2]", citation_style="sentence")[0]["content"]
    assert "cite ALL of them together" in sentence and "빠짐없이 인용" in sentence
    assert "{" not in sentence.split("### CONTEXT")[0]  # 자리표시자가 남지 않음

    paragraph = build_rag_messages("질문", "문맥", "[1], [2]", citation_style="paragraph")[0]["content"]
    assert "ONCE at the end of each paragraph" in paragraph and "Available document numbers: [1], [2]." in paragraph
    assert "cite ALL" not in paragraph and "빠짐없이" not in paragraph and "반드시 표기" not in paragraph
    assert "{" not in paragraph.split("### CONTEXT")[0]
    # 알 수 없는 값은 기존 규칙으로
    assert build_rag_messages("질문", "문맥", "[1]", citation_style="x")[0]["content"] == (
        build_rag_messages("질문", "문맥", "[1]")[0]["content"]
    )
