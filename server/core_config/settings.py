"""Every setting is an environment variable (docker compose reads them from
`.env`). A blank value means "not set", so `NAME=` in `.env` keeps the default."""

import os


def _str(name: str, default: str = "") -> str:
    return (os.getenv(name) or "").strip() or default


def _int(name: str, default: int) -> int:
    return int(_str(name) or default)


def _bool(name: str, default: bool) -> bool:
    value = _str(name).lower()
    return value in {"1", "true", "yes", "on"} if value else default


class Config:
    # --- The model: any OpenAI-compatible server (Ollama, OpenRouter, vLLM, ...) ---
    LLM_BASE_URL = _str("LLM_BASE_URL")
    LLM_API_KEY = _str("LLM_API_KEY")  # local servers usually need none
    LLM_MODEL = _str("LLM_MODEL")  # must support tool calling
    # A second model on the same server, tried when the first one fails.
    LLM_FALLBACK_MODEL = _str("LLM_FALLBACK_MODEL")
    LLM_MAX_TOKENS = _int("LLM_MAX_TOKENS", 4096)
    # low / medium / high, or "default" to leave it to the model.
    LLM_REASONING_EFFORT = _str("LLM_REASONING_EFFORT", "default")
    LLM_TIMEOUT_SECONDS = _int("LLM_TIMEOUT_SECONDS", 120)
    # OpenRouter only: route to hosts that keep and train on nothing. Turn it
    # off to use ":free" models, whose hosts require allowing training.
    OPENROUTER_ZERO_RETENTION = _bool("OPENROUTER_ZERO_RETENTION", True)

    # --- One question ---
    TURN_DEADLINE_SECONDS = _int("TURN_DEADLINE_SECONDS", 300)
    # Earlier questions a conversation remembers. A chat app reuses one
    # conversation_id for months; without a limit every question would re-send it all.
    HISTORY_TURNS = _int("HISTORY_TURNS", 5)

    # --- Optional: question classifier (off unless a model is named) ---
    # A small, quick model: any chat model on an OpenAI-compatible server, or a
    # decision model on OpenRouter (typesafe/jev-1.14). Same server as the
    # chat model unless it has its own; the key is shared only with that server.
    CLASSIFIER_MODEL = _str("CLASSIFIER_MODEL")
    CLASSIFIER_BASE_URL = _str("CLASSIFIER_BASE_URL", LLM_BASE_URL)
    CLASSIFIER_API_KEY = _str(
        "CLASSIFIER_API_KEY", LLM_API_KEY if CLASSIFIER_BASE_URL == LLM_BASE_URL else ""
    )
    CLASSIFIER_TIMEOUT_SECONDS = _int("CLASSIFIER_TIMEOUT_SECONDS", 15)

    # --- Optional: web search (off unless one of these is set) ---
    SEARXNG_URL = _str("SEARXNG_URL")
    BRAVE_SEARCH_API_KEY = _str("BRAVE_SEARCH_API_KEY")
    BRAVE_SEARCH_MONTHLY_CAP = _int("BRAVE_SEARCH_MONTHLY_CAP", 900)
    WEB_SEARCH_MAX_RESULTS = _int("WEB_SEARCH_MAX_RESULTS", 5)
    WEB_SEARCH_FETCH_TOP_N = _int("WEB_SEARCH_FETCH_TOP_N", 3)

    # --- The server ---
    HOST = _str("HOST", "127.0.0.1")
    PORT = _int("PORT", 8000)
    # The address the port is really published on. In Docker HOST is always
    # 0.0.0.0 (inside the container), so compose passes the host-side one here.
    BIND_ADDRESS = _str("BIND_ADDRESS", HOST)
    API_KEY = _str("API_KEY")
    LOG_LEVEL = _str("LOG_LEVEL", "INFO").upper()
    DB_PATH = _str("DB_PATH", "data/conversations/conversations.db")

    # --- The tool servers ---
    RULES_MCP_URL = _str("RULES_MCP_URL", "http://localhost:8100/mcp")
    SCRYFALL_MCP_URL = _str("SCRYFALL_MCP_URL", "http://localhost:3000/mcp")
