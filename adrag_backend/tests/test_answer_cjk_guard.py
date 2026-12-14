"""2026.12.07(sooyeon.choi) 수정 - 답변 한자·중국어 혼입 차단(app/utils/cjk_guard.py) 테스트."""

import asyncio
import importlib
import logging
import sys
from types import SimpleNamespace

import pytest
from tokenizers import Tokenizer, decoders, models

# 일부 기존 테스트가 수집 단계에서 sys.modules["app.core.config"]를 stub(Settings 없음)으로 바꿔 둔다.
# 이 파일의 import 동안만 실제 설정 모듈을 쓰고, 끝나면 stub을 되돌린다(test_answer_images.py와 같은 방식).
_config_stub = sys.modules.get("app.core.config")
if _config_stub is not None and not hasattr(_config_stub, "Settings"):
    sys.modules.pop("app.core.config")
    importlib.import_module("app.core.config")
try:
    from app.prompts.templates import RAG_CJK_RULE, build_rag_messages
    from app.utils import cjk_guard

    generate_answer_module = importlib.import_module("app.graphs.nodes.generate_answer")
finally:
    if _config_stub is not None and not hasattr(_config_stub, "Settings"):
        sys.modules["app.core.config"] = _config_stub

# 0:<unk> 1:안전 2:中 3:国 4:部品 5:<0xE4> 6:<0xEA> 7:점검
_SP_VOCAB = {"<unk>": 0, "안전": 1, "中": 2, "国": 3, "部品": 4, "<0xE4>": 5, "<0xEA>": 6, "점검": 7}


@pytest.fixture
def sp_tokenizer_path(tmp_path):
    """Gemma 같은 SentencePiece(byte fallback) 형식의 작은 토크나이저."""
    tok = Tokenizer(models.BPE(vocab=_SP_VOCAB, merges=[], unk_token="<unk>", byte_fallback=True))
    tok.decoder = decoders.Sequence([decoders.ByteFallback(), decoders.Fuse()])
    path = tmp_path / "sp_tokenizer.json"
    tok.save(str(path))
    cjk_guard.load_cjk_tokens.cache_clear()
    yield str(path)
    cjk_guard.load_cjk_tokens.cache_clear()


@pytest.fixture
def bytelevel_tokenizer_path(tmp_path):
    """Qwen 같은 byte-level BPE 형식. 'ä¸' = 0xE4 0xB8(한자 앞부분), 'ìķĪ' = '안' 전체."""
    vocab = {"ä¸": 0, "ìķĪ": 1, "a": 2}
    tok = Tokenizer(models.BPE(vocab=vocab, merges=[]))
    tok.decoder = decoders.ByteLevel()
    path = tmp_path / "bl_tokenizer.json"
    tok.save(str(path))
    cjk_guard.load_cjk_tokens.cache_clear()
    yield str(path)
    cjk_guard.load_cjk_tokens.cache_clear()


def test_load_cjk_tokens_sentencepiece(sp_tokenizer_path):
    tokens = {t.token_id: t for t in cjk_guard.load_cjk_tokens(sp_tokenizer_path)}
    # 한자 토큰과 한자 첫 바이트(0xE4)만 차단 대상, 한글·한글 첫 바이트(0xEA)는 제외
    assert set(tokens) == {2, 3, 4, 5}
    assert tokens[4].chars == frozenset("部品")
    assert tokens[5].lead_bytes == frozenset({0xE4})


def test_load_cjk_tokens_bytelevel(bytelevel_tokenizer_path):
    ids = {t.token_id for t in cjk_guard.load_cjk_tokens(bytelevel_tokenizer_path)}
    assert ids == {0}


def test_logit_bias_blocks_all_cjk_without_source_hanja(sp_tokenizer_path):
    bias = cjk_guard.build_cjk_logit_bias(sp_tokenizer_path, set())
    assert bias == {"2": -100.0, "3": -100.0, "4": -100.0, "5": -100.0}


def test_logit_bias_allows_source_hanja(sp_tokenizer_path):
    allowed = cjk_guard.allowed_cjk_chars("3번 部品을 체결한다", "질문")
    bias = cjk_guard.build_cjk_logit_bias(sp_tokenizer_path, allowed)
    # 원문에 있는 部品과 그 첫 바이트(部=0xE9, 品=0xE5)는 허용, 원문에 없는 中·国·0xE4는 계속 차단
    assert set(bias) == {"2", "3", "5"}


def test_find_unexpected_cjk():
    assert cjk_guard.find_unexpected_cjk("部品을 中国 방향으로 中 회전합니다", {"部", "品"}) == ["中", "国"]
    assert cjk_guard.find_unexpected_cjk("볼트를 체결합니다", set()) == []


def test_prompt_rule_only_when_enabled():
    plain = build_rag_messages("질문", "문맥", "[1]")[0]["content"]
    guarded = build_rag_messages("질문", "문맥", "[1]", cjk_guard=True)[0]["content"]
    assert RAG_CJK_RULE not in plain
    assert "{cjk_rule}" not in plain
    assert RAG_CJK_RULE in guarded


class _RecordingLlm:
    supports_token_bias = True

    def __init__(self, tokens):
        self.tokens = tokens
        self.kwargs = None
        self.messages = None

    async def chat_stream(self, messages, usage_sink=None, **kwargs):
        self.messages = messages
        self.kwargs = kwargs
        for token in self.tokens:
            yield token


async def _ignore_event(name, data):
    return None


def _run_node(monkeypatch, llm, settings, context="3번 部品을 체결한다[1]"):
    monkeypatch.setattr(generate_answer_module, "resolve_llm_from_state", lambda state, s: llm)
    monkeypatch.setattr(generate_answer_module, "get_settings", lambda: settings)
    monkeypatch.setattr(generate_answer_module, "adispatch_custom_event", _ignore_event)
    return asyncio.run(generate_answer_module.generate_answer({
        "original_query": "체결 방법은?",
        "final_context": context,
        "context_chunk_count": 1,
        "reranked_chunks": [],
    }))


def test_generate_answer_default_keeps_existing_call(monkeypatch):
    llm = _RecordingLlm(["部品을 체결합니다[1]."])
    result = _run_node(monkeypatch, llm, SimpleNamespace())
    assert result["outcome_code"] == "success"
    assert llm.kwargs == {}
    assert RAG_CJK_RULE not in llm.messages[0]["content"]


def test_generate_answer_guard_sends_logit_bias(monkeypatch, sp_tokenizer_path):
    llm = _RecordingLlm(["部品을 체결합니다[1]."])
    settings = SimpleNamespace(answer_cjk_guard_enabled=True, answer_cjk_tokenizer_path=sp_tokenizer_path)
    result = _run_node(monkeypatch, llm, settings)
    assert result["outcome_code"] == "success"
    assert set(llm.kwargs["extra_body"]["logit_bias"]) == {"2", "3", "5"}
    assert RAG_CJK_RULE in llm.messages[0]["content"]


def test_generate_answer_guard_skips_bias_for_external_provider(monkeypatch, sp_tokenizer_path):
    llm = _RecordingLlm(["체결합니다[1]."])
    llm.supports_token_bias = False
    settings = SimpleNamespace(answer_cjk_guard_enabled=True, answer_cjk_tokenizer_path=sp_tokenizer_path)
    _run_node(monkeypatch, llm, settings)
    assert llm.kwargs == {}
    assert RAG_CJK_RULE in llm.messages[0]["content"]


def test_generate_answer_guard_bad_tokenizer_path_still_answers(monkeypatch, tmp_path):
    cjk_guard.load_cjk_tokens.cache_clear()
    llm = _RecordingLlm(["체결합니다[1]."])
    settings = SimpleNamespace(answer_cjk_guard_enabled=True, answer_cjk_tokenizer_path=str(tmp_path / "none.json"))
    result = _run_node(monkeypatch, llm, settings)
    assert result["outcome_code"] == "success"
    assert llm.kwargs == {}


def test_generate_answer_guard_logs_unexpected_cjk(monkeypatch, caplog):
    llm = _RecordingLlm(["部品을 中国 방향으로 체결합니다[1]."])
    settings = SimpleNamespace(answer_cjk_guard_enabled=True, answer_cjk_tokenizer_path="")
    with caplog.at_level(logging.WARNING):
        result = _run_node(monkeypatch, llm, settings)
    # 답변은 바꾸지 않고 원문에 없는 한자만 경고
    assert result["generated_answer"] == "部品을 中国 방향으로 체결합니다[1]."
    assert any("中国" in r.getMessage() and "部" not in r.getMessage() for r in caplog.records)
