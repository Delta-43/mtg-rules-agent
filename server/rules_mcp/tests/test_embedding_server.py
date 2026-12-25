"""An unusable embedding server is reported before the old index is touched."""

import socket
from pathlib import Path

import pytest

from rules_mcp import embeddings, ingestor
from rules_mcp.settings import Settings


def _closed_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_unreachable_server_is_named_and_the_index_kept(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    address = f"http://127.0.0.1:{_closed_port()}/v1"
    monkeypatch.setattr(Settings, "EMBEDDING_BASE_URL", address)
    monkeypatch.setattr(Settings, "EMBEDDING_MODEL", "some-model")
    monkeypatch.setattr(Settings, "CHROMA_PERSIST_DIR", str(tmp_path))
    old = tmp_path / "chroma.sqlite3"
    old.write_text("old index")
    builder = ingestor.RulesIngestor()
    builder.chroma_dir = tmp_path
    with pytest.raises(RuntimeError, match=address):
        builder.ingest(recreate=True)
    assert old.exists()


def test_stand_in_needs_no_server(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Settings, "EMBEDDING_MODEL", embeddings.TEST_EMBEDDING_MODEL)
    embeddings.check_embedding_server()
