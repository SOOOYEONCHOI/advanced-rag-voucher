"""설정값 정비 테스트 (2026.12.16(sooyeon.choi) 추가 - configuration_refactoring_requirements.md AC-09·AC-10).

- 필수값 누락·잘못된 선택지·범위 밖 수치는 키 이름만 담은 ConfigurationError로 기동을 멈춘다(값은 메시지에 없음)
- 우선순위: 런타임 설정 > 환경 변수 > .env > 필드 기본값
- 내부 기본값(internal)은 환경 변수·.env로 바꿀 수 없고, 남아 있으면 find_ignored_env_keys가 키 이름만 알려 준다
"""

import importlib

import pytest

REQUIRED = {
    "VLLM_API_URL": "http://llm.invalid",
    "VLLM_MODEL_NAME": "llm-model",
    "VLLM_API_KEY": "llm-secret-value",
    "VLLM_MAX_TOKENS": "1024",
    "VLLM_TEMPERATURE": "0",
    "VLLM_MAX_MODEL_LEN": "8192",
    "EMBEDDING_API_URL": "http://embed.invalid",
    "EMBEDDING_MODEL_NAME": "embed-model",
    "EMBEDDING_DIM": "1024",
    "EMBEDDING_MAX_MODEL_LEN": "8192",
    "ENABLE_RERANKING": "true",
    "RERANKER_API_URL": "http://rerank.invalid",
    "RERANKER_API_KEY": "rerank-secret",
    "RERANKER_MODEL_NAME": "rerank-model",
    "DOCLING_PARSER_HOST": "http://docling.invalid",
    "QDRANT_HOST": "qdrant.invalid",
    "QDRANT_PORT": "6333",
    "JWT_SECRET_KEY": "jwt-secret-value",
    "CORS_ORIGINS": "http://localhost",
    "MAX_CHUNK_SIZE": "800",
    "CHUNK_OVERLAP": "160",
    "ENABLE_SEMANTIC_ENRICHMENT": "false",
}


@pytest.fixture
def config(monkeypatch):
    module = importlib.import_module("app.core.config")
    if not hasattr(module, "load_settings"):
        pytest.skip("app.core.config가 테스트용 가짜 모듈로 대체된 실행 순서")
    # 셸·컨테이너 환경 변수가 결과를 바꾸지 않도록 설정 필드 이름과 같은 변수를 지운다
    names = set(module.Settings.model_fields) | module.REMOVED_ENV_KEYS
    for key in list(__import__("os").environ):
        if key.lower() in names:
            monkeypatch.delenv(key, raising=False)
    return module


def _env_file(tmp_path, values):
    path = tmp_path / "test.env"
    path.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
    return str(path)


def _load(config, tmp_path, values=None, **overrides):
    return config.load_settings(_env_file=_env_file(tmp_path, REQUIRED if values is None else values), **overrides)


def test_required_values_load_with_defaults(config, tmp_path):
    settings = _load(config, tmp_path)
    assert settings.vllm_model_name == "llm-model"
    # 운영 값으로 올린 내부 기본값
    assert settings.answer_image_source == "citation"
    assert settings.drawing_parse_mode == "backend"
    assert settings.flowchart_geom_enabled is True
    assert settings.reranker_prompt_format == "qwen3"
    # 2026.12.17 dev 검증값으로 고정한 값
    assert settings.kiwi_bm25_encoder_version == "kiwi-bm25-v3"
    assert settings.guardrail_injection_check_enabled is True
    assert settings.guardrail_unsafe_match_mode == "normalized"
    assert settings.excel_general_mode == "auto"
    assert settings.hybrid_rrf_k == 20
    assert settings.dense_original_query_share == 0.5


def test_missing_required_lists_key_names_only(config, tmp_path):
    values = {k: v for k, v in REQUIRED.items() if k not in {"JWT_SECRET_KEY", "QDRANT_HOST"}}
    with pytest.raises(config.ConfigurationError) as exc:
        _load(config, tmp_path, values)
    message = str(exc.value)
    assert "필수 설정 누락" in message
    assert "JWT_SECRET_KEY" in message and "QDRANT_HOST" in message
    assert "llm-secret-value" not in message


@pytest.mark.parametrize(
    "key, value",
    [
        ("RERANKER_PROMPT_FORMAT", "unknown"),
        ("VLLM_TEMPERATURE", "-1"),
        ("EMBEDDING_BATCH_SIZE", "0"),
        ("EMBEDDING_DIM", "0"),
        ("QDRANT_PORT", "abc"),
    ],
)
def test_invalid_value_fails_fast_without_value_in_message(config, tmp_path, key, value):
    with pytest.raises(config.ConfigurationError) as exc:
        _load(config, tmp_path, {**REQUIRED, key: value})
    message = str(exc.value)
    assert "잘못된 설정값" in message and key in message
    assert "llm-secret-value" not in message and "jwt-secret-value" not in message


def test_internal_values_ignore_env_and_dotenv(config, tmp_path, monkeypatch):
    monkeypatch.setenv("FLOWCHART_GEOM_ENABLED", "false")
    monkeypatch.setenv("GUARDRAIL_INJECTION_CHECK_ENABLED", "false")
    settings = _load(config, tmp_path, {**REQUIRED, "ANSWER_IMAGE_SOURCE": "llm", "RETRIEVAL_ENGINE": "legacy",
                                        "KIWI_BM25_ENCODER_VERSION": "kiwi-bm25-v1"})
    assert settings.guardrail_injection_check_enabled is True
    assert settings.kiwi_bm25_encoder_version == "kiwi-bm25-v3"
    assert settings.flowchart_geom_enabled is True
    assert settings.answer_image_source == "citation"
    assert settings.retrieval_engine == "qdrant_hybrid"


def test_internal_values_accept_constructor_arguments(config, tmp_path):
    # 테스트·평가 코드가 생성자 인자로 내부 기본값을 바꾸는 경로는 유지한다
    settings = _load(config, tmp_path, flowchart_geom_enabled=False)
    assert settings.flowchart_geom_enabled is False


def test_restore_requires_retention_even_with_constructor_arguments(config, tmp_path):
    with pytest.raises(config.ConfigurationError):
        _load(config, tmp_path, document_version_vector_retention_enabled=False)


def test_priority_env_over_dotenv_over_default(config, tmp_path, monkeypatch):
    assert _load(config, tmp_path).embedding_batch_size == 32                                        # 기본값
    assert _load(config, tmp_path, {**REQUIRED, "EMBEDDING_BATCH_SIZE": "8"}).embedding_batch_size == 8  # .env
    monkeypatch.setenv("EMBEDDING_BATCH_SIZE", "4")
    assert _load(config, tmp_path, {**REQUIRED, "EMBEDDING_BATCH_SIZE": "8"}).embedding_batch_size == 4  # 환경 변수
    # 2026.12.17 검색 튜닝값은 내부 기본값이라 .env로 바뀌지 않는다(런타임 설정으로만 조정)
    assert _load(config, tmp_path, {**REQUIRED, "CANDIDATE_TOP_K": "30"}).candidate_top_k == 40


def test_runtime_settings_override_defaults(config, tmp_path, monkeypatch):
    runtime = importlib.import_module("app.core.runtime_settings")
    base = _load(config, tmp_path)

    class _Repo:
        def get_version(self):
            return 7

        def get_all(self):
            return {"candidate_top_k": 12}

    monkeypatch.setattr(runtime, "AppSettingsRepository", _Repo)
    monkeypatch.setattr(runtime, "get_settings", lambda: base)
    runtime.invalidate_runtime_settings()
    try:
        assert runtime.get_runtime_settings().candidate_top_k == 12
    finally:
        runtime.invalidate_runtime_settings()


def test_find_ignored_env_keys_reports_names_only(config, tmp_path, monkeypatch):
    env_file = _env_file(tmp_path, {**REQUIRED, "FLOWCHART_GEOM_ENABLED": "true", "TOP_K_RESULTS": "10"})
    monkeypatch.setenv("RESOURCE_DELIVERY", "pull")
    keys = config.find_ignored_env_keys((env_file,))
    assert {"FLOWCHART_GEOM_ENABLED", "TOP_K_RESULTS", "RESOURCE_DELIVERY"} <= set(keys)
    assert not {"VLLM_API_URL", "EMBEDDING_BATCH_SIZE", "LOG_LEVEL"} & set(keys)
    assert all("=" not in key for key in keys)


def test_runtime_keys_are_internal_settings_fields(config):
    from app.repositories.app_settings_repository import SETTING_TYPES

    # 2026.12.17 관리자 런타임 설정 키는 .env로 바꿀 수 없는 내부 기본값이고, 런타임 설정으로만 조정한다
    assert set(SETTING_TYPES) <= config.internal_field_names()
