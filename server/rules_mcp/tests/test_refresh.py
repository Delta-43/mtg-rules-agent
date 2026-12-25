"""Rules freshness: the daily refresh while serving, the edition the index
was built from (what /health reports), and the
retry of an ingest that failed."""

from pathlib import Path

import pytest
from starlette.testclient import TestClient

from rules_mcp import parser, server


class _Ingestor:
    calls: list[bool] = []
    fail = False

    def ingest(self, recreate: bool = False) -> None:
        _Ingestor.calls.append(recreate)
        if _Ingestor.fail:
            raise RuntimeError("402 Insufficient credits")


@pytest.fixture(autouse=True)
def fakes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, object]:
    _Ingestor.calls, _Ingestor.fail = [], False
    state: dict[str, object] = {"downloaded": False, "pdf": "2026-11-06"}
    monkeypatch.setattr(server.Config, "CHROMA_PERSIST_DIR", str(tmp_path))
    monkeypatch.setattr(server.Config, "REFRESH_ON_BOOT", True)
    monkeypatch.setattr(server, "RulesIngestor", _Ingestor)
    monkeypatch.setattr(server, "refresh_if_needed", lambda: state["downloaded"])
    monkeypatch.setattr(server, "_pdf_edition", lambda: state["pdf"])

    def reparse() -> None:
        state["reparsed"] = True
    monkeypatch.setattr(server, "_ensure_json_matches_pdf", reparse)
    monkeypatch.setattr(server, "_index_is_empty", lambda: False)
    monkeypatch.setattr(server, "embeddings_changed", lambda _dir: False)
    return state


def test_boot_adopts_an_index_from_before_the_edition_file() -> None:
    server._bootstrap()
    assert _Ingestor.calls == []
    assert server._index_edition() == "2026-11-06"


def test_a_new_edition_is_ingested_in_place_and_recorded(fakes: dict[str, object]) -> None:
    server._record_edition("2026-11-06")
    fakes.update(downloaded=True, pdf="2027-02-06")
    server._vector_store = object()  # type: ignore[assignment]

    assert server.refresh_running() is True
    assert _Ingestor.calls == [False]  # never a recreate while serving
    assert server._vector_store is None
    assert server._rules["effective"] == "2027-02-06"


def test_nothing_new_touches_nothing() -> None:
    server._record_edition("2026-11-06")
    sentinel = object()
    server._vector_store = sentinel  # type: ignore[assignment]

    assert server.refresh_running() is False
    assert _Ingestor.calls == []
    assert server._vector_store is sentinel
    assert server._rules["effective"] == "2026-11-06"


def test_a_failed_ingest_keeps_the_old_edition_and_is_retried(fakes: dict[str, object]) -> None:
    server._record_edition("2026-11-06")
    fakes.update(downloaded=True, pdf="2027-02-06")
    _Ingestor.fail = True
    sentinel = object()
    server._vector_store = sentinel  # type: ignore[assignment]

    assert server.refresh_running() is False
    assert server._vector_store is sentinel
    assert server._rules["effective"] == "2026-11-06"  # not the PDF's edition

    # Next day: the PDF is already current, so only the edition file says
    # the index isn't. The ingest is tried again and now succeeds.
    fakes["downloaded"] = False
    _Ingestor.fail = False
    assert server.refresh_running() is True
    assert _Ingestor.calls == [False, False]
    assert server._rules["effective"] == "2027-02-06"


def test_boot_catches_up_an_index_behind_its_pdf(fakes: dict[str, object]) -> None:
    server._record_edition("2026-11-06")
    fakes["pdf"] = "2027-02-06"
    server._bootstrap()
    assert _Ingestor.calls == [False]
    assert server._index_edition() == "2027-02-06"


def test_a_failed_boot_ingest_records_no_edition(
    fakes: dict[str, object], monkeypatch: pytest.MonkeyPatch,
) -> None:
    server._record_edition("2026-11-06")
    fakes.update(downloaded=True, pdf="2027-02-06")
    _Ingestor.fail = True
    server._bootstrap()  # complete index: logged, keeps serving
    assert server._index_edition() == "2026-11-06"


def test_health_reports_the_indexed_edition() -> None:
    server._rules.update(effective="2026-11-06", checked_at="2026-12-14T02:00:00+00:00")
    body = TestClient(server.mcp.streamable_http_app()).get("/health").json()
    assert body == {"status": "healthy", "rules": {
        "effective": "2026-11-06", "checked_at": "2026-12-14T02:00:00+00:00"}}


def test_effective_date_comes_from_the_pdf_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        parser, "extract_text",
        lambda _path, page_numbers: "Magic: The Gathering Comprehensive Rules\n\n"
        "These rules are effective as of November\n6, 2026.\n",
    )
    assert parser.rules_effective_date(tmp_path / "x.pdf") == "2026-11-06"
    monkeypatch.setattr(parser, "extract_text", lambda _p, page_numbers: "no date here")
    assert parser.rules_effective_date(tmp_path / "x.pdf") is None


def test_a_fresh_index_never_reparses_the_pdf(
    fakes: dict[str, object], monkeypatch: pytest.MonkeyPatch,
) -> None:
    # CI seeds parsed JSON and an empty PDF stub: an empty index must be
    # built from the JSON, not fail parsing the stub.
    monkeypatch.setattr(server, "_index_is_empty", lambda: True)
    fakes["pdf"] = None
    server._bootstrap()
    assert _Ingestor.calls == [True]
    assert "reparsed" not in fakes
