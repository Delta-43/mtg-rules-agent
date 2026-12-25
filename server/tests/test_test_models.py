"""llm_agent/test_models.py: CI's keyless scripted model must really drive the
agent: call search_rules, then answer citing the rule it got back, through
both query() and stream_tokens()."""

import asyncio

from langchain.agents import create_agent
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

from llm_agent.agent import MTGJudgeAgent
from llm_agent.test_models import ScriptedChatModel


@tool
def search_rules(query: str) -> str:
    """Search the rules."""
    return "[502.3] The active player untaps all their permanents."


def _agent() -> MTGJudgeAgent:
    graph = create_agent(
        model=ScriptedChatModel(), tools=[search_rules], checkpointer=InMemorySaver()
    )
    return MTGJudgeAgent(agent=graph, mcp_client=None)  # type: ignore[arg-type]


def test_query_calls_search_rules_and_cites_the_rule() -> None:
    result = asyncio.run(_agent().query("What happens during the untap step?", "t1"))
    assert result["answer"].startswith("Rule 502.3 says:")
    assert result["sources"]["rules"] == ["502.3"]


def test_stream_yields_tokens_and_the_cited_rule() -> None:
    async def collect() -> tuple[str, dict]:
        text, sources = "", {}
        async for kind, payload in _agent().stream_tokens("Untap step?", "t2"):
            if kind == "token":
                text += payload
            elif kind == "sources":
                sources = payload
        return text, sources

    text, sources = asyncio.run(collect())
    assert "502.3" in text
    assert sources["rules"] == ["502.3"]
