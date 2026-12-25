"""Long-lived conversations: a failed turn must not break the next one, and
old turns are forgotten. Run through the real graph and a real SQLite store."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from langchain.agents import create_agent
from langchain_core.messages import BaseMessage, HumanMessage
from langchain_core.tools import tool
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from core_config import Config
from llm_agent.agent import MTGJudgeAgent
from llm_agent.test_models import ScriptedChatModel

slow_tool = False


@tool
async def search_rules(query: str) -> str:
    """Search the rules."""
    if slow_tool:
        await asyncio.sleep(5)
    return "[502.3] The active player untaps all their permanents."


async def _with_judge(run: Callable[[MTGJudgeAgent], Awaitable[None]]) -> None:
    async with AsyncSqliteSaver.from_conn_string(Config.DB_PATH) as saver:
        graph = create_agent(model=ScriptedChatModel(), tools=[search_rules], checkpointer=saver)
        await run(MTGJudgeAgent(agent=graph, mcp_client=None))  # type: ignore[arg-type]


async def _messages(judge: MTGJudgeAgent, thread: str) -> list[BaseMessage]:
    state = await judge._agent.aget_state({"configurable": {"thread_id": thread}})
    return state.values.get("messages", [])


@pytest.mark.parametrize("streamed", [False, True])
def test_a_turn_cut_off_in_a_tool_call_leaves_no_trace(monkeypatch: Any, streamed: bool) -> None:
    async def run(judge: MTGJudgeAgent) -> None:
        assert "failed" not in await judge.query("First?", "telegram-1")
        before = await _messages(judge, "telegram-1")
        monkeypatch.setitem(globals(), "slow_tool", True)
        monkeypatch.setattr(Config, "TURN_DEADLINE_SECONDS", 0.3)
        if streamed:
            events = [e async for e in judge.stream_tokens("Second?", "telegram-1")]
            assert events[-1][0] == "error"
        else:
            assert (await judge.query("Second?", "telegram-1"))["failed"]
        assert [m.id for m in await _messages(judge, "telegram-1")] == [m.id for m in before]
        monkeypatch.setitem(globals(), "slow_tool", False)
        monkeypatch.setattr(Config, "TURN_DEADLINE_SECONDS", 30)
        assert "failed" not in await judge.query("Third?", "telegram-1")

    asyncio.run(_with_judge(run))


def test_only_the_last_turns_are_kept_and_sources_stay_this_turns(monkeypatch: Any) -> None:
    monkeypatch.setattr(Config, "HISTORY_TURNS", 2)

    async def run(judge: MTGJudgeAgent) -> None:
        for i in range(5):
            result = await judge.query(f"Question {i}?", "telegram-2")
            assert result["sources"]["rules"] == ["502.3"]
        messages = await _messages(judge, "telegram-2")
        assert isinstance(messages[0], HumanMessage)
        asked = [m.content for m in messages if isinstance(m, HumanMessage)]
        assert asked == ["Question 2?", "Question 3?", "Question 4?"]  # 2 earlier + this one
        await judge.forget_thread("telegram-2")
        assert await _messages(judge, "telegram-2") == []

    asyncio.run(_with_judge(run))
