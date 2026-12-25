import os


def _bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if not value:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    value = os.getenv(name)
    return int(value) if value else default


class Settings:
    """Self-contained config for the rules-mcp server.

    Deliberately does not import anything from the rest of this monorepo (e.g.
    `core_config`) so this package can be lifted into its own repo unchanged.
    """

    # Any OpenAI-compatible /embeddings endpoint (Ollama's is http://host:11434/v1).
    # "test/hash" is CI's keyless stand-in (embeddings.py).
    # Blank means the chat model's server; its key goes to that server only.
    _LLM_BASE_URL = os.getenv("LLM_BASE_URL") or ""
    EMBEDDING_BASE_URL = os.getenv("EMBEDDING_BASE_URL") or _LLM_BASE_URL
    EMBEDDING_API_KEY = os.getenv("EMBEDDING_API_KEY") or (
        os.getenv("LLM_API_KEY") or "" if EMBEDDING_BASE_URL == _LLM_BASE_URL else ""
    )
    EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL") or ""
    # OpenRouter only: route to hosts that keep and train on nothing.
    OPENROUTER_ZERO_RETENTION = _bool("OPENROUTER_ZERO_RETENTION", True)

    PDF_PARSER_DIR = os.getenv("PDF_PARSER_DIR", "./data/pdf_parser")
    CHROMA_PERSIST_DIR = os.getenv("CHROMA_PERSIST_DIR", "./data/chroma")
    CHROMA_COLLECTION_NAME = os.getenv("CHROMA_COLLECTION_NAME", "mtg_rules")

    RULES_PDF_FILENAME = os.getenv("RULES_PDF_FILENAME", "MagicCompRules.pdf")
    RULES_JSON_FILENAME = os.getenv(
        "RULES_JSON_FILENAME", "MagicCompRule_parsed_hierarchical.json"
    )
    # The Glossary as a term index (glossary.py), written beside the rules JSON.
    GLOSSARY_JSON_FILENAME = os.getenv("GLOSSARY_JSON_FILENAME", "MagicCompRules_glossary.json")

    MTG_RULES_URL = os.getenv(
        "MTG_RULES_URL",
        "https://media.wizards.com/2026/downloads/MagicCompRules%2020260807.pdf",
    )
    MTG_RULES_INDEX_URL = os.getenv(
        "MTG_RULES_INDEX_URL", "https://magic.wizards.com/en/rules"
    )

    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

    HTTP_HOST = os.getenv("HTTP_HOST", "0.0.0.0")
    HTTP_PORT = _int("HTTP_PORT", 8100)

    # If true, the server checks for a newer rules PDF and re-ingests on startup
    # before accepting requests, so a long-running container self-refreshes
    # instead of requiring a host-side setup step.
    REFRESH_ON_BOOT = _bool("REFRESH_ON_BOOT", True)

    # Hours between checks for a newer rules PDF while running (0 = off).
    REFRESH_INTERVAL_HOURS = _int("REFRESH_INTERVAL_HOURS", 24)

    # Embedding batches ingest() sends at once. Helps when each call waits on a
    # network; past ~8, hosted servers' "busy" retries eat the gain.
    INGEST_CONCURRENCY = _int("INGEST_CONCURRENCY", min(os.cpu_count() or 2, 8))
