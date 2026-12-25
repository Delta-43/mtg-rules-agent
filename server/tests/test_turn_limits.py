"""A failing chat model falls back to the second one, a
fallback that takes over mid-stream replaces the partial text, and a turn
past TURN_DEADLINE_SECONDS fails cleanly instead of hanging."""

import asyncio
import time
from collections.abc import Iterator
from typing import Any

import pytest
from langchain.agents import create_agent
from langchain.agents.middleware import ModelFallbackMiddleware
from langchain_core.messages import AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGenerationChunk, ChatResult
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

from core_config import Config
from llm_agent.agent import AGENT_ERROR_ANSWER, MTGJudgeAgent
from llm_agent.test_models import ScriptedChatModel


@tool
def search_rules(query: str) -> str:
    """Search the rules."""
    return "[502.3] The active player untaps all their permanents."


class _Down(ScriptedChatModel):
    """A primary that fails every call, as when its provider is down."""

    def _generate(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> ChatResult:
        raise RuntimeError("503 provider unavailable")

    def _stream(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> Iterator[Any]:
        raise RuntimeError("503 provider unavailable")


class _DiesMidStream(ScriptedChatModel):
    """Streams a few words of a final answer, then the connection drops."""

    def _stream(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> Iterator[Any]:
        if any(getattr(m, "type", "") == "tool" for m in messages):
            yield ChatGenerationChunk(message=AIMessageChunk(content="Half an ans"))
            raise RuntimeError("connection reset")
        yield from super()._stream(messages, *args, **kwargs)


class _Silent(ScriptedChatModel):
    """Calls the tool, then ends the turn with no text at all."""

    def _generate(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> ChatResult:
        result = super()._generate(messages, *args, **kwargs)
        if any(getattr(m, "type", "") == "tool" for m in messages):
            result.generations[0].message.content = ""
        return result

    def _stream(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> Iterator[Any]:
        if any(getattr(m, "type", "") == "tool" for m in messages):
            yield ChatGenerationChunk(message=AIMessageChunk(content=""))
            return
        yield from super()._stream(messages, *args, **kwargs)


class _Hangs(ScriptedChatModel):
    def _generate(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> ChatResult:
        time.sleep(3)
        return super()._generate(messages, *args, **kwargs)

    def _stream(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> Iterator[Any]:
        time.sleep(3)
        yield from super()._stream(messages, *args, **kwargs)


def _judge(primary: ScriptedChatModel, fallback: bool = True) -> MTGJudgeAgent:
    graph = create_agent(
        model=primary, tools=[search_rules], checkpointer=InMemorySaver(),
        middleware=[ModelFallbackMiddleware(ScriptedChatModel())] if fallback else [],
    )
    return MTGJudgeAgent(agent=graph, mcp_client=None)  # type: ignore[arg-type]


async def _collect(judge: MTGJudgeAgent, thread: str) -> list[tuple[str, Any]]:
    return [event async for event in judge.stream_tokens("Untap step?", thread)]


def test_a_down_primary_is_answered_by_the_fallback() -> None:
    result = asyncio.run(_judge(_Down()).query("What happens during the untap step?", "f1"))
    assert result["answer"].startswith("Rule 502.3 says:")
    assert result["sources"]["rules"] == ["502.3"]
    assert "failed" not in result


def test_a_down_primary_streams_the_fallbacks_answer() -> None:
    events = asyncio.run(_collect(_judge(_Down()), "f2"))
    tokens = "".join(p for k, p in events if k == "token")
    assert tokens.startswith("Rule 502.3 says:")
    assert ("sources", events[-1][1]) == events[-1] and events[-1][1]["rules"] == ["502.3"]


def test_a_fallback_after_partial_tokens_replaces_them() -> None:
    events = asyncio.run(_collect(_judge(_DiesMidStream()), "f3"))
    replaced = [p for k, p in events if k == "replace"]
    assert replaced and replaced[-1].startswith("Rule 502.3 says:")
    assert "Half an ans" not in replaced[-1]


def test_without_a_fallback_a_down_primary_fails_cleanly() -> None:
    result = asyncio.run(_judge(_Down(), fallback=False).query("Untap?", "f4"))
    assert result == {"answer": AGENT_ERROR_ANSWER, "sources": result["sources"], "failed": True}


def test_an_empty_answer_is_a_failure_not_a_blank_card() -> None:
    result = asyncio.run(_judge(_Silent(), fallback=False).query("Untap?", "e1"))
    assert result["failed"] is True and result["answer"] == AGENT_ERROR_ANSWER
    events = asyncio.run(_collect(_judge(_Silent(), fallback=False), "e2"))
    assert events[-1] == ("error", AGENT_ERROR_ANSWER)


@pytest.fixture
def short_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Config, "TURN_DEADLINE_SECONDS", 1)


def test_a_turn_past_its_deadline_fails_and_is_counted(short_deadline: None) -> None:
    async def timed() -> tuple[dict[str, Any], float]:
        # Timed inside the loop: asyncio.run() then waits for the sleeping
        # model thread at shutdown, which the person never waits for.
        started = time.monotonic()
        result = await _judge(_Hangs(), fallback=False).query("Untap?", "d1")
        return result, time.monotonic() - started

    result, elapsed = asyncio.run(timed())
    assert result["failed"] is True
    assert elapsed < 2


def test_a_streamed_turn_past_its_deadline_ends_in_an_error(short_deadline: None) -> None:
    events = asyncio.run(_collect(_judge(_Hangs(), fallback=False), "d2"))
    assert events[-1] == ("error", AGENT_ERROR_ANSWER)
