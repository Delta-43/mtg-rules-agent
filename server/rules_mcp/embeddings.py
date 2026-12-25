import hashlib
import logging
import socket
from urllib.parse import urlparse

from langchain_core.embeddings import Embeddings
from pydantic import SecretStr

from .settings import Settings as Config

logger = logging.getLogger(__name__)

# CI's keyless stand-in: a deterministic hash embedding. Search results are
# meaningless, which is fine for a smoke test over a one-rule fixture corpus.
TEST_EMBEDDING_MODEL = "test/hash"
_TEST_DIMENSIONS = 64


class HashEmbeddings(Embeddings):
    """Deterministic, keyless vectors from a text's SHA-256. See TEST_EMBEDDING_MODEL."""

    @staticmethod
    def _vector(text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        return [(digest[i % len(digest)] - 127.5) / 127.5 for i in range(_TEST_DIMENSIONS)]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


def embedding_signature() -> str:
    """Identifies which model built the index. Vectors from two models can't be
    mixed, so ingestor.py rebuilds the index when this changes. The server's
    address is left out: the same model elsewhere gives the same vectors."""
    return Config.EMBEDDING_MODEL


def check_embedding_server(connect_seconds: float = 10) -> None:
    """Fails at once, with what to fix, when the embedding model can't be used.
    Called before an index is cleared or built: a blocked port otherwise hangs
    for many minutes behind "Ingesting", after the old index is gone."""
    embeddings = build_embeddings()
    if isinstance(embeddings, HashEmbeddings):
        return
    url = urlparse(Config.EMBEDDING_BASE_URL)
    port = url.port or (443 if url.scheme == "https" else 80)
    try:
        socket.create_connection((url.hostname or "", port), connect_seconds).close()
    except OSError as error:
        raise RuntimeError(
            f"Can't reach the embedding server at {Config.EMBEDDING_BASE_URL} ({error}). If it "
            "runs on this machine it must listen on 0.0.0.0, the address must use "
            "host.docker.internal, and the firewall must let Docker reach the port."
        ) from error
    try:
        embeddings.embed_query("ready?")
    except Exception as error:
        raise RuntimeError(
            f"The embedding server refused EMBEDDING_MODEL={Config.EMBEDDING_MODEL}: {error}"
        ) from error


def build_embeddings() -> Embeddings:
    """EMBEDDING_MODEL on the OpenAI-compatible server at EMBEDDING_BASE_URL,
    or the keyless test stand-in."""
    if Config.EMBEDDING_MODEL == TEST_EMBEDDING_MODEL:
        logger.warning("Using %s test embeddings: search results are meaningless.",
                       TEST_EMBEDDING_MODEL)
        return HashEmbeddings()
    if not Config.EMBEDDING_BASE_URL or not Config.EMBEDDING_MODEL:
        raise RuntimeError(
            "Set EMBEDDING_BASE_URL and EMBEDDING_MODEL (run ./setup.sh, or edit .env)."
        )

    from langchain_openai import OpenAIEmbeddings

    host = urlparse(Config.EMBEDDING_BASE_URL).hostname or ""
    openrouter = host == "openrouter.ai" or host.endswith(".openrouter.ai")
    logger.info("Embeddings: %s at %s", Config.EMBEDDING_MODEL, host)
    return OpenAIEmbeddings(
        model=Config.EMBEDDING_MODEL,
        # The client insists on a key; local servers ignore it.
        api_key=SecretStr(Config.EMBEDDING_API_KEY or "not-needed"),
        base_url=Config.EMBEDDING_BASE_URL,
        # Send text, not OpenAI token ids: other models have other tokenizers.
        check_embedding_ctx_length=False,
        # The default of 2 lost a whole rebuild to one "model busy" reply.
        max_retries=6,
        model_kwargs=(
            {"extra_body": {"provider": {"zdr": True, "data_collection": "deny"}}}
            if openrouter and Config.OPENROUTER_ZERO_RETENTION else {}
        ),
    )
