"""The cited rules' whole text rides with an answer's sources (TODO T2), so
a reader can open each rule chip; an unconfirmed number gets none."""

import asyncio
import json
from typing import Any

import pytest
from langchain_core.messages import ToolMessage

from llm_agent import agent as agent_module
from llm_agent.agent import MTGJudgeAgent, _extract_sources

HEXPROOF = (
    "[702.11] 7. Additional Rules > 702. Keyword Abilities > 702.11.\nHexproof\n"
    "702.11a. Hexproof is a static ability.\n702.11b. “Hexproof” on a permanent means …"
)
WHOLE = {"702.11": {"section": "702. Keyword Abilities", "text": "Hexproof", "subrules": [
    {"id": "702.11a", "text": "Hexproof is a static ability."},
]}}


class _RuleText:
    def __init__(self, fail: bool = False) -> None:
        self.calls: list[list[str]] = []
        self.fail = fail

    async def ainvoke(self, args: dict[str, Any]) -> list[dict[str, str]]:
        self.calls.append(args["rule_ids"])
        if self.fail:
            raise RuntimeError("rules-mcp down")
        found = {r: WHOLE[r] for r in args["rule_ids"] if r in WHOLE}
        return [{"type": "text", "text": json.dumps(found)}]  # MCP content blocks


def _judge(tool: Any) -> MTGJudgeAgent:
    return MTGJudgeAgent(agent=None, mcp_client=None,  # type: ignore[arg-type]
                         prefetch_tools={"get_rule_text": tool} if tool else {})


@pytest.fixture(autouse=True)
def no_edition(monkeypatch: pytest.MonkeyPatch) -> None:
    async def edition(self: MTGJudgeAgent) -> str:
        return "2026-11-06"
    monkeypatch.setattr(agent_module.MTGJudgeAgent, "_rules_edition", edition)


def _run(judge: MTGJudgeAgent, answer: str) -> dict[str, Any]:
    messages = [ToolMessage(content=HEXPROOF, name="get_rule_by_id", tool_call_id="1")]
    sources = _extract_sources(messages)
    asyncio.run(judge._check_citations(answer, messages, sources))
    return sources


def test_confirmed_rules_carry_their_whole_text() -> None:
    tool = _RuleText()
    sources = _run(_judge(tool), "Rule 702.11b stops targeting; 702.11z does not exist.")
    assert tool.calls == [["702.11"]]
    assert sources["rule_texts"] == WHOLE


def test_no_cited_rules_means_no_lookup() -> None:
    tool = _RuleText()
    sources = _run(_judge(tool), "It just dies.")
    assert tool.calls == []
    assert "rule_texts" not in sources


def test_a_failed_lookup_leaves_the_answer_and_drops_only_the_texts() -> None:
    sources = _run(_judge(_RuleText(fail=True)), "Rule 702.11b stops targeting.")
    assert sources["rules"] == ["702.11"]
    assert sources["rule_texts"] == {}
