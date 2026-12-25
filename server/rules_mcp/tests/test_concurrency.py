"""Tool calls overlap: FastMCP runs a plain `def` tool on
its event loop, so one search waiting on the embedding API once held up every
other call (20 concurrent searches took 20 times as long as one)."""

import asyncio
import time

import pytest

from rules_mcp import server


def _slow(*_args: object) -> str:
    time.sleep(0.3)  # the embedding request and the Chroma query
    return "[702.19] Trample"


@pytest.mark.parametrize("tool, private, args", [
    (server.search_rules, "_search_rules", ("trample",)),
    (server.get_rule_by_id, "_get_rule_by_id", ("702.19",)),
    (server.get_rules_chapter, "_get_rules_chapter", ("702",)),
])
def test_concurrent_calls_overlap(monkeypatch, tool, private, args) -> None:
    monkeypatch.setattr(server, private, _slow)

    async def many() -> float:
        started = time.monotonic()
        results = await asyncio.gather(*(tool(*args) for _ in range(5)))
        assert results == ["[702.19] Trample"] * 5
        return time.monotonic() - started

    assert asyncio.run(many()) < 0.9  # serial would be 1.5 s
