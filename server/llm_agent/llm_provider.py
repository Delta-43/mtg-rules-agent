import logging
from typing import Any
from urllib.parse import urlparse

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from core_config import Config
from llm_agent.test_models import SCRIPTED_MODEL, ScriptedChatModel

logger = logging.getLogger(__name__)


class LLMConfigError(RuntimeError):
    """Raised when the model settings can't work (e.g. no model named)."""


def is_openrouter() -> bool:
    host = urlparse(Config.LLM_BASE_URL).hostname or ""
    return host == "openrouter.ai" or host.endswith(".openrouter.ai")


def build_chat_model(model: str | None = None, max_retries: int = 2) -> BaseChatModel:
    """LLM_MODEL (or `model`, the fallback) on the OpenAI-compatible server at
    LLM_BASE_URL. `test/scripted` returns CI's keyless stand-in."""
    model = model or Config.LLM_MODEL
    if model == SCRIPTED_MODEL:
        logger.warning("LLM_MODEL=%s: scripted test model, not a real LLM.", SCRIPTED_MODEL)
        return ScriptedChatModel()
    if not Config.LLM_BASE_URL or not model:
        raise LLMConfigError("Set LLM_BASE_URL and LLM_MODEL (run ./setup.sh, or edit .env).")
    if is_openrouter() and not Config.LLM_API_KEY:
        raise LLMConfigError("OpenRouter needs LLM_API_KEY.")

    host = urlparse(Config.LLM_BASE_URL).hostname or ""
    effort = Config.LLM_REASONING_EFFORT
    options: dict[str, Any] = {}
    extra_body: dict[str, Any] = {}
    # Always cap the output: without it OpenRouter reserves the model's whole
    # output window and refuses the call when the balance can't cover it.
    if is_openrouter() or host == "api.openai.com":
        options["max_completion_tokens"] = Config.LLM_MAX_TOKENS
    else:
        # The older name, which is the one local servers know.
        extra_body["max_tokens"] = Config.LLM_MAX_TOKENS
    if effort != "default":
        if is_openrouter():
            extra_body["reasoning"] = {"effort": effort}
        else:
            options["reasoning_effort"] = effort
    if is_openrouter() and Config.OPENROUTER_ZERO_RETENTION:
        # A model with no such host fails with a 404 naming the data policy.
        extra_body["provider"] = {"zdr": True, "data_collection": "deny"}
    if host != "api.openai.com":  # OpenAI's reasoning models refuse a temperature
        options["temperature"] = 0.1
    return ChatOpenAI(
        base_url=Config.LLM_BASE_URL,
        # The client insists on a key; local servers ignore it.
        api_key=SecretStr(Config.LLM_API_KEY or "not-needed"),
        model=model,
        timeout=Config.LLM_TIMEOUT_SECONDS,
        max_retries=max_retries,
        use_responses_api=False,
        extra_body=extra_body or None,
        **options,
    )
