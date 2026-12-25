from llm_agent.agent import _truncate_repetition, _truncate_self_correction


def test_self_correction_keeps_only_text_after_last_wait_marker() -> None:
    answer = (
        "The Saproling is white and a Forest.\n\n"
        "**Wait, a correction on Celestial Dawn's wording:** it only makes "
        "nonland permanents white.\n\n"
        "**Final Result:**\nThe Saproling is green and a Forest Plains land."
    )
    cleaned = _truncate_self_correction(answer)
    assert "Wait" not in cleaned
    assert cleaned.startswith("**Final Result:**")
    assert "green" in cleaned


def test_self_correction_keeps_only_text_after_last_actually_marker() -> None:
    answer = (
        "It returns with both a +1/+1 and a -1/-1 counter.\n\n"
        "Actually, the correct sequence is:\n1. It dies.\n2. It returns.\n\n"
        "Final answer: it returns with no counters at all."
    )
    cleaned = _truncate_self_correction(answer)
    assert "Actually" not in cleaned
    assert cleaned == "Final answer: it returns with no counters at all."


def test_self_correction_uses_the_last_of_multiple_markers() -> None:
    answer = (
        "First take.\n\n"
        "**Corrected Layer Application:**\nSecond take.\n\n"
        "Middle content.\n\n"
        "**Correction on the Loop:**\nTransition text.\n\n"
        "Final, correct take."
    )
    cleaned = _truncate_self_correction(answer)
    assert cleaned == "Final, correct take."


def test_self_correction_falls_back_to_marker_paragraph_when_it_is_last() -> None:
    answer = "First take.\n\n**Correction:** actually the right answer is X."
    cleaned = _truncate_self_correction(answer)
    assert "actually the right answer is X" in cleaned


def test_self_correction_leaves_unaffected_answers_alone() -> None:
    answer = (
        "You must wait until end of turn for this to resolve. "
        "This actually happens during the cleanup step, per rule 514.\n\n"
        "**Citations:** 514.1"
    )
    assert _truncate_self_correction(answer) == answer


def test_self_correction_no_markers_returns_answer_unchanged() -> None:
    answer = "A straightforward answer with no self-correction at all."
    assert _truncate_self_correction(answer) == answer


_TABLE = (
    "| When you activate adapt | Sacrificed at |\n"
    "|-------------------------|------------------------------|\n"
    "| Your end step | Your opponent's end step |\n"
    "| Your opponent's end step | Your next end step |\n"
)


def test_a_markdown_table_is_not_cut() -> None:
    answer = "The difference is when it's sacrificed.\n\n" + _TABLE + "\nSo activate it on theirs."
    assert _truncate_repetition(answer) == answer


def test_a_repeated_sentence_is_still_cut() -> None:
    loop = "the creature is exiled again. " * 5
    result = _truncate_repetition("It returns. " + loop)
    assert result.startswith("It returns")
    assert "cut short" in result
    assert result.count("the creature is exiled again.") < 2


def test_a_rule_line_of_one_character_is_not_cut() -> None:
    answer = "Answer.\n\n" + "-" * 60 + "\n\nMore."
    assert _truncate_repetition(answer) == answer
