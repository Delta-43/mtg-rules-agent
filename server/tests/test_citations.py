"""The citation checks on a finished answer (llm_agent/agent.py): rule
numbers and subrule letters confirmed against the rules text, unconfirmed
ones marked in the answer (TODO T1), and links kept only when a tool result
supplied them, with the web sources narrowed to the ones the answer links."""

import asyncio
from typing import Any

from langchain_core.messages import ToolMessage

from llm_agent.agent import (
    UNVERIFIED_MARK,
    _check_rule_citations,
    _check_web_citations,
    _extract_sources,
)

HEXPROOF = (
    "[702.11] 7. Additional Rules > 702. Keyword Abilities > 702.11.\nHexproof\n"
    "702.11a. Hexproof is a static ability.\n"
    "702.11b. “Hexproof” on a permanent means …"
)


def _tool(name: str, content: str) -> ToolMessage:
    return ToolMessage(content=content, name=name, tool_call_id=name)


class _Lookup:
    """get_rule_by_id: knows 702.11 (whole) and 603.3."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def ainvoke(self, args: dict[str, str]) -> str:
        self.calls.append(args["rule_id"])
        if args["rule_id"] == "702.11":
            return HEXPROOF
        if args["rule_id"] == "603.3":
            return "[603.3] 603.3. Once an ability has triggered...\n603.3b. If multiple..."
        return f"No rule found with id '{args['rule_id']}'."


def _check(answer: str, messages: list, lookup: Any = None) -> tuple[str, dict]:
    sources = _extract_sources(messages)
    checked = asyncio.run(_check_rule_citations(answer, messages, sources, lookup))
    return checked, sources


def test_rules_and_subrules_in_the_turns_rules_text_pass_untouched() -> None:
    answer = "Per rule 702.11b, hexproof stops opponents' targeting (702.11)."
    checked, sources = _check(answer, [_tool("get_rule_by_id", HEXPROOF)])
    assert checked == answer
    assert sources["rules"] == ["702.11"]


def test_an_invented_subrule_is_marked_and_cited_nothing() -> None:
    answer = "Rule 702.11z says hexproof lasts forever."
    checked, sources = _check(answer, [_tool("get_rule_by_id", HEXPROOF)])
    assert checked == f"Rule 702.11z{UNVERIFIED_MARK} says hexproof lasts forever."
    assert sources["rules"] == []


def test_a_subrule_missing_from_a_search_chunk_is_looked_up_whole() -> None:
    chunk = "[702.11] 702.11a. Hexproof is a static ability."  # one chunk, no 702.11b
    lookup = _Lookup()
    checked, sources = _check("See 702.11b.", [_tool("search_rules", chunk)], lookup)
    assert checked == "See 702.11b."
    assert lookup.calls == ["702.11"]
    assert sources["rules"] == ["702.11"]


def test_numbers_from_memory_are_looked_up_and_unknown_ones_marked() -> None:
    lookup = _Lookup()
    checked, sources = _check("603.3b orders them; 999.9 does not exist.", [], lookup)
    assert checked == f"603.3b orders them; 999.9{UNVERIFIED_MARK} does not exist."
    assert sources["rules"] == ["603.3"]


def test_search_results_the_answer_never_names_are_not_cited() -> None:
    search = "[702.11] 702.11a. Hexproof...\n\n[508.2] 508.2. Second...\n\n[724.1] 724.1. ..."
    _, sources = _check("Hexproof (702.11a) is static.", [_tool("search_rules", search)])
    assert sources["rules"] == ["702.11"]


def test_prices_percentages_and_urls_are_not_rule_numbers() -> None:
    answer = "It costs $100.50, wins 100.5% of the time: https://example.com/a/702.11z"
    checked, sources = _check(answer, [], _Lookup())
    assert checked == answer and sources["rules"] == []


def test_a_rule_already_marked_is_not_marked_twice() -> None:
    answer = f"Rule 999.9{UNVERIFIED_MARK} is made up."
    assert _check(answer, [], _Lookup())[0] == answer


WEB = (
    "[web result] Salvation thread (https://www.mtgsalvation.com/forums/1)\nPeople say... "
    "(see https://evil.example/body-link)\n\n---\n\n"
    "[web result] Your triggers are YOUR responsibility (https://www.reddit.com/r/mtgrules/2)\n"
    "Others say...\n\n---\n\n"
    "[web result] Fortnite on Xbox (https://www.xbox.com/play/fortnite)\nGames."
)


def _web(answer: str) -> tuple[str, dict]:
    messages = [_tool("web_search", WEB)]
    sources = _extract_sources(messages)
    return _check_web_citations(answer, messages, sources), sources


def test_sources_come_from_result_lines_not_page_text() -> None:
    sources = _extract_sources([_tool("web_search", WEB)])
    assert "https://evil.example/body-link" not in sources["web_links"]
    assert len(sources["web_links"]) == 3


def test_only_the_web_pages_the_answer_links_are_its_sources() -> None:
    answer = "Players agree ([MTG Salvation](https://www.mtgsalvation.com/forums/1))."
    checked, sources = _web(answer)
    assert checked == answer
    assert sources["web_links"] == ["https://www.mtgsalvation.com/forums/1"]


def test_an_unlinked_answer_is_matched_by_the_site_or_title_it_names() -> None:
    _, sources = _web('A thread titled "Your triggers are YOUR responsibility" argues...')
    assert sources["web_links"] == ["https://www.reddit.com/r/mtgrules/2"]
    _, sources = _web("On MTG Salvation, players agree.")
    assert sources["web_links"] == ["https://www.mtgsalvation.com/forums/1"]


def test_results_the_answer_neither_links_nor_names_are_not_sources() -> None:
    _, sources = _web("My web search found nothing relevant.")
    assert sources["web_links"] == []


def test_links_no_result_supplied_are_unlinked_or_removed() -> None:
    answer = "See [this guide](https://evil.example/body-link) or https://evil.example/y."
    checked, _ = _web(answer)
    assert checked == "See this guide or (link removed)."


def test_a_link_with_no_address_is_unlinked() -> None:
    # Seen 2026-12-25: a rule number linked to a bare "https://".
    assert _check_web_citations("See [rule 306.4](https://).", [], {}) == "See rule 306.4."
