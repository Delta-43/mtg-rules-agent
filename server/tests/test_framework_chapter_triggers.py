from llm_agent.agent import _framework_chapters_for


def test_613_triggers_on_original_single_keywords() -> None:
    assert "613" in _framework_chapters_for("How do layers work for continuous effects?")
    assert "613" in _framework_chapters_for("Which timestamp applies first here?")


def test_613_triggers_on_order_plus_type_compound_clause() -> None:
    # The real question from docs/testing/rulings_docket.md entry #13 that
    # exposed this gap -- none of the original single-word keywords appear.
    question = (
        "With both in play, what color/land-type does a Saproling token "
        "end up as, and does entry order matter?"
    )
    assert "613" in _framework_chapters_for(question)


def test_613_does_not_trigger_on_unrelated_order_question() -> None:
    # "Order" alone, with no type/color/characteristic word nearby, is
    # typically a stack/casting-order question (608/601 territory), not a
    # layers question -- the compound clauses must not fire on this.
    assert "613" not in _framework_chapters_for(
        "Does the order I cast my spells in matter for the stack?"
    )
    assert "613" not in _framework_chapters_for(
        "What order do triggered abilities go on the stack in?"
    )


def test_other_chapters_unaffected_by_613s_compound_clauses() -> None:
    chapters = _framework_chapters_for("How do +1/+1 counters interact with -1/-1 counters?")
    assert chapters == ["122"]


def test_unrelated_question_triggers_no_chapters() -> None:
    assert _framework_chapters_for("What does Lightning Bolt do?") == []


def test_keywords_match_only_at_a_word_start() -> None:
    # Substring matching let "layer" fire on "Sunslayer" and "player", and
    # "dependent" on "independent" (the Glissa Sunslayer answers, 2026-10-11).
    assert _framework_chapters_for("What does Glissa Sunslayer do?") == []
    assert _framework_chapters_for("Can a player respond to that?") == []
    assert "613" not in _framework_chapters_for("Are these two effects independent?")
    assert "613" not in _framework_chapters_for("Does the border or prototype matter?")


def test_keywords_still_match_their_inflected_forms() -> None:
    assert "613" in _framework_chapters_for("Which layer does this apply in?")
    assert "613" in _framework_chapters_for("Is there a dependency between them?")
    assert "122" in _framework_chapters_for("How many counters does it get?")
    assert "615" in _framework_chapters_for("Is the damage prevented?")
    assert "613" in _framework_chapters_for("Do colors change in timestamp order?")


def test_countering_a_spell_is_not_about_counters() -> None:
    for question in (
        "Can I counter Krosan Grip with Counterspell?", "Was my spell countered?",
        "can they counter the treasure ability",
    ):
        assert "122" not in _framework_chapters_for(question)
    assert "122" in _framework_chapters_for("I counter it, but how many +1/+1 counters stay?")
    assert "122" in _framework_chapters_for("does the stun counter come off")


def test_responding_to_mana_loads_mana_abilities() -> None:
    assert "605" in _framework_chapters_for("can they respond when i sacrifice a treasure")
    assert "605" in _framework_chapters_for("Is this a mana ability?")
    assert "605" not in _framework_chapters_for("What does Treasure Cruise do?")
