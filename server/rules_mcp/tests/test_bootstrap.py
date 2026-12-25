"""server._bootstrap(): when boot rebuilds the index, and that a failed
rebuild exits instead of serving a partial collection."""

import pytest

from rules_mcp import server


class _RecordingIngestor:
    calls: list[bool] = []

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    def ingest(self, recreate: bool = False) -> None:
        _RecordingIngestor.calls.append(recreate)
        if self.fail:
            raise RuntimeError("402 Insufficient credits")


@pytest.fixture(autouse=True)
def quiet_boot(monkeypatch: pytest.MonkeyPatch) -> None:
    _RecordingIngestor.calls = []
    monkeypatch.setattr(server.Config, "REFRESH_ON_BOOT", True)
    monkeypatch.setattr(server, "refresh_if_needed", lambda: False)
    monkeypatch.setattr(server, "RulesIngestor", _RecordingIngestor)
    monkeypatch.setattr(server, "_ensure_json_matches_pdf", lambda: None)
    monkeypatch.setattr(server, "_pdf_edition", lambda: None)
    monkeypatch.setattr(server, "_index_edition", lambda: None)


def test_a_current_index_is_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "_index_is_empty", lambda: False)
    monkeypatch.setattr(server, "embeddings_changed", lambda _dir: False)
    server._bootstrap()
    assert _RecordingIngestor.calls == []


def test_changed_embeddings_force_a_clean_rebuild(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "_index_is_empty", lambda: False)
    monkeypatch.setattr(server, "embeddings_changed", lambda _dir: True)
    server._bootstrap()
    assert _RecordingIngestor.calls == [True]


def test_an_index_without_its_marker_is_rebuilt_from_scratch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(server, "_index_is_empty", lambda: True)
    server._bootstrap()
    assert _RecordingIngestor.calls == [True]


def test_a_failed_rebuild_with_no_complete_index_exits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "_index_is_empty", lambda: True)
    monkeypatch.setattr(server, "RulesIngestor", lambda: _RecordingIngestor(fail=True))
    with pytest.raises(SystemExit):
        server._bootstrap()


def test_a_failed_refresh_keeps_serving_a_complete_index(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(server, "_index_is_empty", lambda: False)

    def no_credits(_dir: object) -> bool:
        raise RuntimeError("402 Insufficient credits")

    monkeypatch.setattr(server, "embeddings_changed", no_credits)
    server._bootstrap()  # logs, doesn't raise
    assert _RecordingIngestor.calls == []
