"""A classifier's "off topic" stands, unless the message names a real card."""

import asyncio

import pytest

from llm_agent.agent import MTGJudgeAgent
from llm_agent.card_names import CardNameIndex
from llm_agent.classifier import TurnPlan


class _SaysNo:
    async def plan(self, question: str) -> TurnPlan:
        return TurnPlan(in_scope=0.0, chapter=None, cards=[], model="small", decline_below=0.5)


@pytest.mark.parametrize(("question", "declined"), [
    ("What does The One Ring do?", False),
    ("i control thor, god of thunder", False),
    ("Who directed the Lord of the Rings films?", True),
])
def test_a_named_card_is_never_off_topic(question: str, declined: bool) -> None:
    agent = MTGJudgeAgent.__new__(MTGJudgeAgent)
    agent.classifier = _SaysNo()
    agent._card_names = CardNameIndex(["The One Ring", "Thor, God of Thunder"])
    plan = asyncio.run(agent._plan(question, None))
    assert plan is not None and plan.declined is declined
