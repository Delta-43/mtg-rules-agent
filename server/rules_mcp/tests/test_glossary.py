"""rules_mcp/glossary.py: parsing the Comprehensive Rules Glossary out of the
PDF text and matching its terms in questions. The sample below keeps the real
extracted shape (pdfminer output, 2026-11-07): a form feed before the heading,
blank lines between entries, a definition split by a page break, numbered
senses, an alias and an obsolete term."""

from rules_mcp.glossary import TermIndex, parse_glossary

SAMPLE = (
    "Contents\nGlossary\nCredits\n"  # the table of contents mentions both headings
    "702.2. Deathtouch\n702.2a Deathtouch is a static ability.\n\n \n \n"
    "\x0cGlossary \n\n"
    "Copy \n1. To create a new object whose copiable values have been set to those of another "
    "object. \n2. An object whose copiable values have been set to those of another object. \n"
    "See rule 707, “Copying Objects.” \n\n"
    "Counter \n1. To cancel a spell or ability so it doesn’t resolve. See rule 701.6, "
    "“Counter.” \n2. A marker placed on an object or player. \nSee rule 122, "
    "“Counters.” \n\n"
    "Deathtouch \nA keyword ability that causes damage dealt by an object to be especially "
    "effective. See \nrule 702.2, “Deathtouch.” \n\n"
    "Dies \nA creature or planeswalker “dies” if it is put into a graveyard from the "
    "battlefield. See rule 700.4. \n\n"
    "Layer \nA system used to determine in which order continuous effects are applied. See "
    "rule 613, “Interaction of \n\n 212 \n\x0c"
    "Continuous Effects.” See also Dependency, Timestamp Order. \n\n"
    "Loyalty Ability \nAn activated ability with a loyalty symbol in its cost. See rule 606, "
    "“Loyalty Abilities.” \n\n"
    "Player \nOne of the people in the game. See rule 102. \n\n"
    "Proliferate \nA keyword action that adds counters. See rule 701.34, "
    "“Proliferate.” \n\n"
    "Tap Symbol (Obsolete) \nOld wording. See rule 107.5. \n\n"
    "Wizardcycling \nSee Typecycling. \n\n"
    "Typecycling \nA keyword ability. See rule 702.29, “Cycling.” \n\n"
    "\x0cCredits \nMagic: The Gathering Original Game Design: Richard Garfield\n"
)


def _by_term() -> dict:
    return {e.term: e for e in parse_glossary(SAMPLE)}


def test_parses_every_entry_after_the_last_glossary_heading() -> None:
    entries = _by_term()
    assert list(entries)[0] == "Copy" and "Typecycling" in entries
    assert "Deathtouch is a static ability" not in entries["Deathtouch"].definition


def test_kinds_and_rule_references() -> None:
    entries = _by_term()
    assert (entries["Deathtouch"].kind, entries["Deathtouch"].rules) == (
        "keyword_ability", ["702.2"]
    )
    assert entries["Proliferate"].kind == "keyword_action"
    assert entries["Counter"].rules == ["701.6", "122"]  # both senses
    assert entries["Dies"].rules == ["700.4"]


def test_a_definition_split_by_a_page_break_is_rejoined() -> None:
    layer = _by_term()["Layer"]
    assert layer.definition.endswith("See also Dependency, Timestamp Order.")
    assert layer.see_also == ["Dependency", "Timestamp Order"]
    assert "212" not in layer.definition  # the page number


def test_alias_and_obsolete_entries() -> None:
    entries = _by_term()
    assert entries["Wizardcycling"].alias_of == "Typecycling"
    index = TermIndex(list(entries.values()))
    found = index.match_terms("Can I wizardcycle? I mean, does wizardcycling work?")
    assert [(e.term, e.rules) for e in found] == [("Wizardcycling", ["702.29"])]
    assert [e.term for e in index.match_terms("the tap symbol")] == ["Tap Symbol (Obsolete)"]


def test_match_terms_handles_plurals_longest_match_and_common_words() -> None:
    index = TermIndex(parse_glossary(SAMPLE))
    found = index.match_terms(
        "With Doubling Season out, are my planeswalker's + loyalty abilities doubled? "
        "And if a creature with deathtouch dies, does the player get counters?"
    )
    # "loyalty abilities" is one term, not "loyalty" + something; "player" is
    # too common to mean anything.
    assert [e.term for e in found] == ["Loyalty Ability", "Deathtouch", "Dies", "Counter"]


def test_no_glossary_heading_means_no_entries() -> None:
    assert parse_glossary("702.2. Deathtouch\n") == []
