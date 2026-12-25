from typing import Any

import pytest

from core_config import Config
from llm_agent.llm_provider import LLMConfigError, build_chat_model


def _payload(monkeypatch: Any, url: str, key: str = "", **settings: Any) -> dict[str, Any]:
    monkeypatch.setattr(Config, "LLM_BASE_URL", url)
    monkeypatch.setattr(Config, "LLM_API_KEY", key)
    monkeypatch.setattr(Config, "LLM_MODEL", "some-model")
    for name, value in settings.items():
        monkeypatch.setattr(Config, name, value)
    model: Any = build_chat_model()
    return model._get_request_payload([("user", "hi")])


def test_a_local_server_gets_plain_openai_fields_and_needs_no_key(monkeypatch: Any) -> None:
    payload = _payload(monkeypatch, "http://localhost:11434/v1")
    assert payload["model"] == "some-model" and payload["temperature"] == 0.1
    assert payload["extra_body"] == {"max_tokens": Config.LLM_MAX_TOKENS}


def test_openrouter_gets_zero_retention_and_effort(monkeypatch: Any) -> None:
    url = "https://openrouter.ai/api/v1"
    payload = _payload(monkeypatch, url, "k", LLM_REASONING_EFFORT="low")
    assert payload["max_completion_tokens"] == Config.LLM_MAX_TOKENS
    assert payload["extra_body"] == {
        "reasoning": {"effort": "low"}, "provider": {"zdr": True, "data_collection": "deny"},
    }
    payload = _payload(
        monkeypatch, url, "k", LLM_REASONING_EFFORT="default", OPENROUTER_ZERO_RETENTION=False
    )
    assert "provider" not in (payload.get("extra_body") or {})


def test_missing_settings_say_what_to_do(monkeypatch: Any) -> None:
    with pytest.raises(LLMConfigError, match="setup.sh"):
        _payload(monkeypatch, "")
    with pytest.raises(LLMConfigError, match="LLM_API_KEY"):
        _payload(monkeypatch, "https://openrouter.ai/api/v1")
