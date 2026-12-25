"""ingestor.embeddings_changed(): the boot-time check that an existing index
was built by the configured embedding model. Found missing
(2026-10-12): an index built at 1024 dimensions kept being served after the
provider switched to a 768-dimension model, and every search_rules call
failed."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from rules_mcp import ingestor
from rules_mcp.ingestor import EMBEDDING_SIGNATURE_FILE, embeddings_changed


class _FakeEmbeddings:
    def __init__(self, dimension: int) -> None:
        self.dimension = dimension

    def embed_query(self, text: str) -> list[float]:
        return [0.0] * self.dimension


def _write_chroma_db(chroma_dir: Path, dimension: int) -> None:
    with closing(sqlite3.connect(chroma_dir / "chroma.sqlite3")) as conn, conn:
        conn.execute("CREATE TABLE collections (name TEXT, dimension INTEGER)")
        conn.execute(
            "INSERT INTO collections VALUES (?, ?)",
            (ingestor.Config.CHROMA_COLLECTION_NAME, dimension),
        )


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ingestor, "embedding_signature", lambda: "hosted:bge-base")
    monkeypatch.setattr(ingestor, "build_embeddings", lambda: _FakeEmbeddings(768))


def test_matching_signature_is_unchanged(tmp_path: Path, configured: None) -> None:
    (tmp_path / EMBEDDING_SIGNATURE_FILE).write_text("hosted:bge-base")
    assert embeddings_changed(tmp_path) is False


def test_different_signature_is_changed(tmp_path: Path, configured: None) -> None:
    (tmp_path / EMBEDDING_SIGNATURE_FILE).write_text("local:mxbai-embed-large")
    assert embeddings_changed(tmp_path) is True


def test_no_signature_and_a_different_dimension_is_changed(
    tmp_path: Path, configured: None
) -> None:
    _write_chroma_db(tmp_path, dimension=1024)
    assert embeddings_changed(tmp_path) is True
    assert not (tmp_path / EMBEDDING_SIGNATURE_FILE).exists()


def test_no_signature_and_the_same_dimension_adopts_the_signature(
    tmp_path: Path, configured: None
) -> None:
    _write_chroma_db(tmp_path, dimension=768)
    assert embeddings_changed(tmp_path) is False
    assert (tmp_path / EMBEDDING_SIGNATURE_FILE).read_text() == "hosted:bge-base"


def test_no_signature_and_no_readable_index_is_changed(
    tmp_path: Path, configured: None
) -> None:
    assert embeddings_changed(tmp_path) is True
