"""Fixture-based regression coverage for rules_mcp/parser.py's hierarchy
builder. Previously this repo had zero correctness tests for the parser --
CI only checked that the module imports cleanly (see CLAUDE.md)
-- which is exactly how a real bug shipped silently:
flush_rule() used to drop a rule (subrules included) whenever its heading
didn't end in terminal punctuation, which is the normal shape for every
keyword-ability rule (e.g. "702.19. Trample", with the actual definition
entirely in 702.19a-702.19g underneath). That dropped ~30% of the whole
Comprehensive Rules (807 rules parsed instead of ~1172) with no visible
error. These tests exercise the same "odd ending" shape directly against
small, realistic sample input, so a regression shaped like that bug fails
CI instead of silently degrading search_rules in production.
"""

from rules_mcp.parser import build_rule_hierarchy, merge_pdf_lines


def _rules(hierarchy: list[dict]) -> list[dict]:
    """Flattens a parsed hierarchy down to its rule dicts, for assertions
    that don't care about the chapter/section nesting."""
    return [
        rule
        for chapter in hierarchy
        for section in chapter["sections"]
        for rule in section["rules"]
    ]


def test_keyword_ability_rule_with_no_terminal_punctuation_is_kept() -> None:
    """The exact historical regression: a rule whose own heading text is just
    a short title (no terminal punctuation), with the real content living in
    its lettered subrules, must not be silently dropped."""
    lines = [
        "7. Additional Rules",
        "702. Keyword Abilities",
        "702.19. Trample",
        "702.19a Trample is a static ability that modifies combat damage assignment.",
        "702.19b The controller of an attacking creature with trample assigns damage.",
    ]
    hierarchy = build_rule_hierarchy(lines)
    rules = _rules(hierarchy)

    assert len(rules) == 1
    rule = rules[0]
    assert rule["rule_id"] == "702.19"
    assert rule["text"] == "Trample"
    assert [s["subrule_id"] for s in rule["subrules"]] == ["702.19a", "702.19b"]


def test_normal_rule_with_terminal_punctuation_is_kept() -> None:
    lines = [
        "1. Game Concepts",
        "100. General",
        "100.1. These Magic rules apply to any Magic game with two or more players.",
    ]
    rules = _rules(build_rule_hierarchy(lines))
    assert len(rules) == 1
    assert rules[0]["rule_id"] == "100.1"
    assert rules[0]["subrules"] == []


def test_multiple_rules_and_sections_all_survive() -> None:
    """A small but realistic multi-chapter, multi-section sample -- the kind
    of "sane rule count" check CLAUDE.md called for,
    without needing a real multi-thousand-line PDF fixture."""
    lines = [
        "1. Game Concepts",
        "100. General",
        "100.1. These Magic rules apply to any Magic game with two or more players.",
        "100.2. To play, each player needs their own deck of traditional Magic cards.",
        "101. The Magic Golden Rules",
        "101.1. Whenever a card's text directly contradicts these rules, the card takes "
        "precedence.",
        "7. Additional Rules",
        "702. Keyword Abilities",
        "702.19. Trample",
        "702.19a Trample is a static ability.",
        "702.20. Trap",
        "702.20a Trap is a static ability that represents an alternative cost.",
    ]
    hierarchy = build_rule_hierarchy(lines)

    assert len(hierarchy) == 2  # two chapters
    assert [c["heading"] for c in hierarchy] == ["1. Game Concepts", "7. Additional Rules"]

    game_concepts_sections = {s["section_id"]: s for s in hierarchy[0]["sections"]}
    assert set(game_concepts_sections) == {"100", "101"}
    assert len(game_concepts_sections["100"]["rules"]) == 2
    assert len(game_concepts_sections["101"]["rules"]) == 1

    additional_rules_sections = {s["section_id"]: s for s in hierarchy[1]["sections"]}
    assert len(additional_rules_sections["702"]["rules"]) == 2
    assert _rules(hierarchy)[-1]["rule_id"] == "702.20"


def test_rule_with_no_section_is_dropped_not_crashed() -> None:
    """flush_rule() only appends when current_section is set -- a malformed
    fixture with a rule but no enclosing section shouldn't raise, and
    shouldn't fabricate a section either."""
    hierarchy = build_rule_hierarchy(["702.19. Trample", "702.19a Trample is a static ability."])
    assert _rules(hierarchy) == []


def test_merge_pdf_lines_rejoins_word_wrapped_continuation_text() -> None:
    """pdfminer emits one physical line per wrapped line, not one per logical
    rule -- merge_pdf_lines must fold continuation lines back into the
    heading line that opened them before build_rule_hierarchy ever sees it."""
    raw_lines = [
        "100.1. These Magic rules apply to any Magic",
        "game with two or more players, including",
        "two-player games and multiplayer games.",
        "100.2. To play, each player needs their own deck.",
    ]
    merged = merge_pdf_lines(raw_lines)
    assert merged == [
        "100.1. These Magic rules apply to any Magic game with two or more players, including "
        "two-player games and multiplayer games.",
        "100.2. To play, each player needs their own deck.",
    ]
