"""What MTGJudgeAgent pre-seeds from a classifier plan (agent._build_initial_messages)
and how it confirms a classifier-named card against Scryfall (agent._card_matches)."""

import asyncio
from typing import Any

from llm_agent.agent import OFF_TOPIC_ANSWER, MTGJudgeAgent, _card_matches
from llm_agent.classifier import TurnPlan


def test_card_match_accepts_spelling_slips_and_short_names() -> None:
    assert _card_matches("Superior Spiderman", "# Superior Spider-Man\n\n**Mana Cost:**")
    assert _card_matches("Urborg", "# Urborg, Tomb of Yawgmoth\n")
    assert _card_matches("Delver of Secrets", "# Delver of Secrets // Insectile Aberration\n")
    assert _card_matches("Grizzly Bears", "# Grizzly Bears\n")


def test_card_match_rejects_a_different_card_from_a_fuzzy_lookup() -> None:
    # The 2026-10-11 Glissa answers: "Glissa" resolved to another Glissa.
    assert not _card_matches("Glissa Sunslayer", "# Glissa Sunseeker\n")
    assert not _card_matches("Magic", "# Magic Missile\n")
    assert not _card_matches("Clone", "No card found")


class _Tool:
    def __init__(self, reply: Any) -> None:
        self.reply = reply
        self.calls: list[dict[str, Any]] = []

    async def ainvoke(self, args: dict[str, Any]) -> Any:
        self.calls.append(args)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply(args) if callable(self.reply) else self.reply


def _agent(**tools: _Tool) -> MTGJudgeAgent:
    chapter = tools.pop("get_rules_chapter", None)
    return MTGJudgeAgent(
        agent=None, mcp_client=None,  # type: ignore[arg-type]
        get_rules_chapter_tool=chapter, prefetch_tools=dict(tools),
    )


def _card_text(args: dict[str, Any]) -> str:
    name = args["identifier"]
    return "No card found" if name == "Nonsense" else f"# {name}\n\n**Oracle Text:** ..."


def test_without_a_classifier_rules_and_named_cards_are_preseeded() -> None:
    chapter = _Tool("[613.1] layers")
    agent = _agent(
        get_rules_chapter=chapter, search_rules=_Tool("[1] r"), get_card=_Tool(_card_text)
    )
    question = "Which layer applies first with Rest in Peace?"
    for plan in (None, TurnPlan.unavailable()):  # turned off, or it failed
        messages = asyncio.run(agent._build_initial_messages(question, plan))
        assert {c["name"] for c in messages[1]["tool_calls"]} == {
            "get_rules_chapter", "search_rules", "get_card",
        }
    assert chapter.calls == [{"chapter": "613"}] * 2


def test_a_plan_preseeds_rules_search_chapter_cards_and_rulings() -> None:
    rulings = _Tool(lambda a: f"Official rulings for {a['identifier']}:\n- (2024) x")
    agent = _agent(
        get_rules_chapter=_Tool("[614.1] replacement"),
        search_rules=_Tool("[702.2] deathtouch"),
        get_card=_Tool(_card_text),
        get_card_rulings=rulings,
    )
    plan = TurnPlan(in_scope=0.99, chapter="614", cards=["Rest in Peace", "Nonsense"])
    messages = asyncio.run(
        agent._build_initial_messages("If Rest in Peace is out, do dies triggers work?", plan)
    )
    calls = messages[1]["tool_calls"]
    assert [c["name"] for c in calls] == [
        "get_card", "get_rules_chapter", "search_rules", "get_card_rulings",
    ]
    assert all(c["id"].startswith("framework-") for c in calls)
    assert rulings.calls == [{"identifier": "Rest in Peace"}]  # "Nonsense" wasn't confirmed
    assert len(messages) == 2 + len(calls)


def test_a_failed_prefetch_is_skipped() -> None:
    agent = _agent(search_rules=_Tool(RuntimeError("rules-mcp down")), get_card=_Tool(_card_text))
    plan = TurnPlan(in_scope=0.99, cards=["Clone"])
    messages = asyncio.run(agent._build_initial_messages("Does Clone copy counters?", plan))
    assert [c["name"] for c in messages[1]["tool_calls"]] == ["get_card"]


def test_query_declines_without_running_the_agent() -> None:
    agent = _agent()  # no graph at all: running it would raise
    result = asyncio.run(agent.query("What's 17 times 23?", "t1", plan=TurnPlan(in_scope=0.01)))
    assert result["answer"] == OFF_TOPIC_ANSWER
    assert result["sources"]["rules"] == []


def test_term_rules_prefer_keywords_skip_chapters_and_cap() -> None:
    from llm_agent.agent import _term_rule_ids

    matches = [
        {"term": "Dies", "kind": "term", "rules": ["700.4"]},
        {"term": "Target", "kind": "term", "rules": ["115"]},  # a whole chapter: skipped
        {"term": "Deathtouch", "kind": "keyword_ability", "rules": ["702.2"]},
        {"term": "World Rule", "kind": "term", "rules": ["704.5k"]},  # subrule -> parent
        {"term": "Layer", "kind": "term", "rules": ["613.1"]},  # inside a pre-loaded chapter
        {"term": "Trample", "kind": "keyword_ability", "rules": ["702.19"]},
        {"term": "Respond", "kind": "term", "rules": ["117.7"]},
    ]
    assert _term_rule_ids(matches, chapters=["613"]) == ["702.2", "702.19", "700.4", "704.5"]


def test_a_plan_preloads_term_rules_and_skips_term_named_cards() -> None:
    import json

    terms = [
        {"term": "Deathtouch", "kind": "keyword_ability", "rules": ["702.2"]},
        {"term": "Flying", "kind": "keyword_ability", "rules": ["702.9"]},
    ]
    get_card = _Tool(_card_text)
    rules = _Tool(lambda a: f"[{a['rule_id']}] rule text")
    agent = _agent(
        match_rule_terms=_Tool(json.dumps(terms)),
        get_rule_by_id=rules,
        get_card=get_card,
    )
    plan = TurnPlan(in_scope=0.99, cards=["Flying", "Glissa Sunslayer"])
    messages = asyncio.run(agent._build_initial_messages("Does Flying stop deathtouch?", plan))
    assert rules.calls == [{"rule_id": "702.2"}, {"rule_id": "702.9"}]
    assert get_card.calls == [{"identifier": "Glissa Sunslayer"}]  # "Flying" is a term
    names = [c["name"] for c in messages[1]["tool_calls"]]
    assert names.count("get_rule_by_id") == 2


def test_a_failing_term_lookup_is_skipped() -> None:
    agent = _agent(match_rule_terms=_Tool(RuntimeError("rules-mcp down")), get_card=_Tool(""))
    plan = TurnPlan(in_scope=0.99, cards=[])
    assert asyncio.run(agent._build_initial_messages("q", plan)) == [
        {"role": "user", "content": "q"}
    ]


_CARDS = {
    "Superior Spider-Man": (
        "Mind Swap — You may have Superior Spider-Man enter as a copy of any creature card "
        "in a graveyard. When you do, exile that card."
    ),
    "Uldaros Theorix": (
        "Flying\nWhen Uldaros Theorix enters, if you cast him, exile up to one target "
        "nonland card of each card type from your graveyard. Copy those cards."
    ),
    "Grizzly Bears": "",
}


def _oracle_card(args: dict[str, Any]) -> str:
    name = args["identifier"]
    return f"# {name}\n\n**Oracle Text:**\n{_CARDS[name]}\n\n**Set:** Test"


class _Classifier:
    def __init__(self, passed: bool | None) -> None:
        self.passed = passed
        self.asked: list[list[dict[str, str]]] = []

    async def triggers_together(self, question: str, cards: list[dict[str, str]]) -> Any:
        from llm_agent.classifier import Decision

        self.asked.append(cards)
        if self.passed is None:
            return None
        return Decision(
            probability=0.4 if self.passed else 0.1, passed=self.passed, model="typesafe/jev-1.14",
        )


def _trigger_agent(classifier: _Classifier) -> tuple[MTGJudgeAgent, _Tool]:
    rule = _Tool(lambda a: f"[{a['rule_id']}] text")
    agent = _agent(get_card=_Tool(_oracle_card), get_rule_by_id=rule)
    agent.classifier = classifier  # type: ignore[assignment]
    return agent, rule


def _rule_results(messages: list[dict]) -> dict[str, str]:
    calls = {c["id"]: c for c in messages[1]["tool_calls"]}
    return {
        calls[m["tool_call_id"]]["args"]["rule_id"]: m["content"]
        for m in messages[2:]
        if m["name"] == "get_rule_by_id"
    }


def test_triggered_abilities_are_the_sentences_that_open_one() -> None:
    from llm_agent.agent import _triggered_abilities

    assert _triggered_abilities(_CARDS["Superior Spider-Man"]) == ["When you do, exile that card"]
    assert _triggered_abilities(_CARDS["Uldaros Theorix"]) == [
        "When Uldaros Theorix enters, if you cast him, exile up to one target nonland card "
        "of each card type from your graveyard"
    ]
    assert _triggered_abilities("Flying\nDeathtouch") == []
    assert _triggered_abilities(
        "Unholy Annex ({2}{B}): At the beginning of your end step, draw a card.\n\n"
        "Ritual Chamber ({3}{B}{B}): When you unlock this door, create a 6/6 Demon."
    ) == [
        "At the beginning of your end step, draw a card",
        "When you unlock this door, create a 6/6 Demon",
    ]
    assert _triggered_abilities("Landfall — Whenever a land you control enters, scry 1.") == [
        "Whenever a land you control enters, scry 1"
    ]


def test_triggers_together_preload_both_trigger_rules_with_why_notes() -> None:
    classifier = _Classifier(passed=True)
    agent, rule = _trigger_agent(classifier)
    plan = TurnPlan(in_scope=0.99, cards=["Superior Spider-Man", "Uldaros Theorix"])
    messages = asyncio.run(agent._build_initial_messages("Can the ETB target it?", plan))
    rules = _rule_results(messages)
    assert set(rules) == {"603.12", "603.3"}
    assert '"When you do, exile that card" is a reflexive triggered ability' in rules["603.12"]
    assert "603.3b" in rules["603.3"] and rules["603.3"].endswith("[603.3] text")
    assert [c["name"] for c in classifier.asked[0]] == ["Superior Spider-Man", "Uldaros Theorix"]


def test_stack_order_rule_is_dropped_when_the_classifier_says_no_or_fails() -> None:
    for answer in (False, None):
        agent, rule = _trigger_agent(_Classifier(passed=answer))
        plan = TurnPlan(in_scope=0.99, cards=["Superior Spider-Man", "Uldaros Theorix"])
        rules = _rule_results(asyncio.run(agent._build_initial_messages("q?", plan)))
        assert set(rules) == {"603.12"}  # the reflexive rule needs no model


def test_one_triggered_ability_asks_nothing() -> None:
    classifier = _Classifier(passed=True)
    agent, rule = _trigger_agent(classifier)
    plan = TurnPlan(in_scope=0.99, cards=["Uldaros Theorix", "Grizzly Bears"])
    messages = asyncio.run(agent._build_initial_messages("q?", plan))
    assert classifier.asked == [] and rule.calls == []
    assert [c["name"] for c in messages[1]["tool_calls"]] == ["get_card", "get_card"]
