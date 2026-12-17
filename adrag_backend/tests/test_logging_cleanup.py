"""로그 정리 테스트: 외부 서버 상태 감시, 요청 ID, 접근 로그 필터, 노드 경로, 질의 완료 요약."""
import logging
from types import SimpleNamespace

import httpx
import pytest

from app.graphs.utils import chunk_log_payload, timed_node
from app.services.dependency_health import DependencyMonitor
from app.utils.log.log import AccessLogPathFilter, RequestIdFilter, request_id_var
from app.utils.log.middleware import RequestIdMiddleware

LOGGER = "app.services.dependency_health"


def _messages(caplog, level=None):
    return [r.getMessage() for r in caplog.records if level is None or r.levelno == level]


# ── 외부 서버 상태 감시 ─────────────────────────────────

def test_record_call_logs_only_state_changes(caplog):
    monitor = DependencyMonitor()
    error = httpx.ConnectError("refused")
    with caplog.at_level(logging.INFO, logger=LOGGER):
        monitor.record_call("reranker")
        monitor.record_call("reranker", error)
        monitor.record_call("reranker", error)
        monitor.record_call("reranker", error)
        monitor.record_call("reranker")
        monitor.record_call("reranker")
    messages = _messages(caplog)
    assert len(messages) == 2
    assert messages[0].startswith("event=dependency.state target=reranker status=down")
    assert messages[1].startswith("event=dependency.state target=reranker status=up")
    assert monitor.snapshot()["reranker"]["status"] == "ok"


def test_client_error_is_not_server_down(caplog):
    monitor = DependencyMonitor()
    request = httpx.Request("POST", "http://model/v1/score")
    bad_request = httpx.HTTPStatusError("400", request=request, response=httpx.Response(400, request=request))
    server_error = httpx.HTTPStatusError("503", request=request, response=httpx.Response(503, request=request))
    with caplog.at_level(logging.INFO, logger=LOGGER):
        monitor.record_call("llm", bad_request)
        assert monitor.snapshot()["llm"]["status"] == "ok"
        monitor.record_call("llm", server_error)
    assert monitor.snapshot()["llm"]["status"] == "down"
    assert monitor.required_down() == ["llm"]
    assert len(_messages(caplog, logging.WARNING)) == 1


def _settings(**overrides):
    values = dict(
        qdrant_host="", qdrant_port=6333,
        embedding_model_name="emb", embedding_api_url="", embedding_api_key="",
        vllm_model_name="llm", vllm_api_url="", vllm_api_key="",
        reranker_model_name="rr", reranker_api_url="", reranker_api_key="",
        vlm_model_name="", vlm_api_url="", vlm_api_key="",
        voice_asr_model_name="", voice_asr_api_url=None, voice_asr_api_key=None,
        docling_parser_host="",
    )
    values.update(overrides)
    return SimpleNamespace(**values)


async def test_check_all_logs_one_line_per_target(monkeypatch, caplog):
    import app.services.dependency_health as dh

    async def ok():
        return ""

    async def fail():
        raise httpx.ConnectTimeout("timeout")

    def fake_probes(settings):
        return {
            "postgres": ("", ok),
            "embedding": ("emb", ok),
            "reranker": ("rr", fail),
            "vlm": ("", None),
        }

    monkeypatch.setattr(dh, "_build_probes", fake_probes)
    monitor = DependencyMonitor()
    with caplog.at_level(logging.INFO, logger=LOGGER):
        results = await monitor.check_all(_settings())
    assert results == {"postgres": "ok", "embedding": "ok", "reranker": "down", "vlm": "disabled"}
    messages = _messages(caplog)
    assert len(messages) == 4
    assert all(m.startswith("event=dependency.check target=") for m in messages)
    assert any("target=reranker status=failed" in m for m in _messages(caplog, logging.WARNING))
    assert all("http://" not in m for m in messages)


async def test_recheck_down_logs_only_recovery(monkeypatch, caplog):
    import app.services.dependency_health as dh

    async def ok():
        return ""

    monkeypatch.setattr(dh, "_build_probes", lambda settings: {"llm": ("llm", ok)})
    monkeypatch.setattr(dh, "RECHECK_INTERVAL_SECONDS", 0)
    monitor = DependencyMonitor()
    monitor.record_call("llm", httpx.ConnectError("refused"))
    caplog.clear()
    with caplog.at_level(logging.INFO, logger=LOGGER):
        await monitor.recheck_down(_settings())
    messages = _messages(caplog)
    assert len(messages) == 1 and messages[0].startswith("event=dependency.state target=llm status=up")
    assert monitor.required_down() == []


def test_build_probes_disables_empty_targets():
    from app.services.dependency_health import _build_probes, _models_url

    probes = _build_probes(_settings(embedding_api_url="http://emb:8000"))
    assert probes["embedding"][1] is not None
    assert probes["llm"][1] is None
    assert probes["docling"][1] is None
    assert _models_url("http://asr:8007/v1") == "http://asr:8007/v1/models"
    assert _models_url("http://emb:8000/") == "http://emb:8000/v1/models"


# ── 요청 ID ─────────────────────────────────────────

async def test_request_id_middleware_sets_context_and_header():
    seen = {}
    sent = []

    async def app(scope, receive, send):
        seen["request_id"] = request_id_var.get()
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def send(message):
        sent.append(message)

    await RequestIdMiddleware(app)({"type": "http"}, None, send)
    header = dict(sent[0]["headers"])[b"x-request-id"].decode()
    assert seen["request_id"] == header and len(header) == 12
    assert request_id_var.get() == "-"


def test_request_id_filter_adds_attribute():
    record = logging.LogRecord("x", logging.INFO, __file__, 1, "event=test", None, None)
    token = request_id_var.set("abc")
    try:
        assert RequestIdFilter().filter(record) and record.request_id == "abc"
    finally:
        request_id_var.reset(token)


@pytest.mark.parametrize(
    "path,status,kept",
    [
        ("/api/health", 200, False),
        ("/api/spreadsheet-resources/12", 200, False),
        ("/api/ingest/jobs/abc", 200, False),
        ("/api/ingest/jobs/abc", 404, True),
        ("/api/query/stream", 200, True),
    ],
)
def test_access_log_filter(path, status, kept):
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d', ("1.2.3.4", "GET", path, "1.1", status), None
    )
    assert AccessLogPathFilter().filter(record) is kept


# ── 노드 경로 ────────────────────────────────────────

async def test_timed_node_records_path_and_failed_node():
    @timed_node("first")
    async def first(state):
        return {}

    @timed_node("second")
    async def second(state):
        raise RuntimeError("boom")

    state = {"node_path": [], "timing": {}}
    result = await first(state)
    assert result["node_path"] == ["first"] and "first_s" in result["timing"]
    state.update(result)
    with pytest.raises(RuntimeError) as info:
        await second(state)
    assert info.value.rag_failed_node == "second"
    assert info.value.rag_node_path == ["first", "second"]


def test_chunk_log_payload_has_no_text():
    payload = chunk_log_payload([{"chunk_id": "c1", "text": "문서 본문", "score": 0.5, "metadata": {}}])
    assert payload[0]["text_length"] == 5
    assert "text_preview" not in payload[0] and "문서 본문" not in str(payload)


# ── 질의 완료 요약 ────────────────────────────────────

def _summary_state():
    return {
        "node_path": ["validate_input", "guardrail", "retrieve", "rerank", "generate_answer"],
        "timing": {"retrieve_s": 0.31, "rerank_s": 0.42, "first_token_at": 123.0},
        "retrieved_chunks": [{}] * 20,
        "reranked_chunks": [{}] * 5,
        "citations": [{}],
        "answer_images": [],
        "outcome_code": "success",
        "original_query": "비밀 질문 원문",
        "generated_answer": "답변 원문",
    }


def test_query_summary_line(caplog):
    rag_service = pytest.importorskip("app.services.rag_service")
    with caplog.at_level(logging.INFO, logger="app.services.rag_service"):
        rag_service._log_query_summary(
            _summary_state(), mode="query", user_id="u1", collection_name="sop",
            input_mode="text", elapsed_ms=2140.7, log_id=77,
        )
    record = caplog.records[-1]
    message = record.getMessage()
    assert record.levelno == logging.INFO
    assert message.startswith("event=rag.query status=completed mode=query log_id=77")
    assert "path=validate_input>guardrail>retrieve>rerank>generate_answer" in message
    assert "node_ms=retrieve:310,rerank:420" in message
    assert "비밀 질문 원문" not in message and "답변 원문" not in message


def test_query_summary_error_uses_failed_node(caplog):
    rag_service = pytest.importorskip("app.services.rag_service")
    exc = RuntimeError("boom")
    exc.rag_failed_node = "rerank"
    exc.rag_node_path = ["validate_input", "rerank"]
    with caplog.at_level(logging.INFO, logger="app.services.rag_service"):
        rag_service._log_query_summary(
            {}, mode="stream", user_id="u1", collection_name="sop", input_mode="text", elapsed_ms=10, exc=exc,
        )
    record = caplog.records[-1]
    assert record.levelno == logging.ERROR and record.exc_info
    assert "failed_node=rerank path=validate_input>rerank" in record.getMessage()
    assert exc.rag_logged is True
