"""Finding card names typed in any case (llm_agent/card_names.py)."""

import asyncio
from typing import Any

import httpx
import pytest

from llm_agent import card_names
from llm_agent.agent import MTGJudgeAgent
from llm_agent.card_names import CardNameIndex
from llm_agent.classifier import TurnPlan

NAMES = [
    "Blood Artist", "Wrath of God", "Kokusho, the Evening Star", "Ashnod's Altar",
    "Fire // Ice", "Unholy Annex // Ritual Chamber", "The End", "Shock", "Sacrifice",
    "The Command Zone", "Lim-Dûl's Vault", "Blood Moon", "Pili-Pala", "Wing Shards",
]


@pytest.mark.parametrize("text, expected", [
    ("if i have blood artist and wrath of god resolves", ["Blood Artist", "Wrath of God"]),
    ("i sac kokusho the evening star to ashnods altar",
     ["Kokusho, the Evening Star", "Ashnod's Altar"]),
    ("Ashnod’s Altar?", ["Ashnod's Altar"]),  # a phone's curly apostrophe
    ("what is ritual chamber", ["Ritual Chamber"]),
    ("can pili pala untap, or Pili-Pala?", ["Pili-Pala"]),
    ("wing shards and WING SHARDS", ["Wing Shards"]),
    ("lim-dûl's vault", ["Lim-Dûl's Vault"]),
])
def test_finds_names_however_they_are_typed(text: str, expected: list[str]) -> None:
    assert CardNameIndex(NAMES).find(text) == expected


@pytest.mark.parametrize("text", [
    "does it last until the end of turn",
    "can i sacrifice it, or does that shock them",
    "my commander goes to the command zone",
    "",
])
def test_ordinary_rules_talk_is_not_a_card(text: str) -> None:
    assert CardNameIndex(NAMES).find(text) == []


def test_an_empty_list_finds_nothing() -> None:
    assert CardNameIndex().find("blood artist") == []


def _mock_http(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    client = httpx.AsyncClient
    monkeypatch.setattr(
        card_names.httpx, "AsyncClient",
        lambda **kw: client(transport=httpx.MockTransport(handler), **kw),
    )


def test_the_list_loads_once_in_the_background(monkeypatch: pytest.MonkeyPatch) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"data": NAMES})

    _mock_http(monkeypatch, handler)
    index = CardNameIndex()

    async def go() -> None:
        index.refresh_soon()
        index.refresh_soon()
        assert index._loading is not None
        await index._loading
        index.refresh_soon()

    asyncio.run(go())
    assert [str(r.url) for r in requests] == [card_names.CARD_NAMES_URL]
    assert index.find("blood moon") == ["Blood Moon"]


@pytest.mark.parametrize("response", [
    httpx.Response(503), httpx.Response(200, text="<html>"), httpx.Response(200, json={}),
])
def test_a_failed_load_keeps_the_old_list(
    monkeypatch: pytest.MonkeyPatch, response: httpx.Response
) -> None:
    _mock_http(monkeypatch, lambda request: response)
    index = CardNameIndex(NAMES)
    asyncio.run(index._fetch())
    assert index.find("blood moon") == ["Blood Moon"]


class _Cards:
    def __init__(self) -> None:
        self.asked: list[str] = []

    async def ainvoke(self, args: dict[str, Any]) -> str:
        self.asked.append(args["identifier"])
        return f"# {args['identifier']}\n\n**Oracle Text:** ..."


def test_the_agent_preloads_a_lowercase_card_once() -> None:
    index = CardNameIndex(NAMES)
    index._next_load = float("inf")
    tool = _Cards()
    agent = MTGJudgeAgent(
        agent=None, mcp_client=None,  # type: ignore[arg-type]
        prefetch_tools={"get_card": tool}, card_names=index,
    )
    asyncio.run(agent._build_initial_messages(
        "does Blood Moon stop wrath of god", TurnPlan(in_scope=1.0, cards=["Blood Moon"])
    ))
    assert sorted(tool.asked) == ["Blood Moon", "Wrath of God"]
