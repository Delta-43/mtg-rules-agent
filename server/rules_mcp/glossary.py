"""The Comprehensive Rules Glossary, parsed into a term index.

The Glossary closes the rules PDF: each entry is a term line followed by its
definition, which names the governing rules ("See rule 702.2, "Deathtouch.""),
sometimes in numbered senses ("Counter": 1. ... rule 701.6; 2. ... rule 122).
Keyword abilities and keyword actions say so in their first words ("A keyword
ability that ..."). That makes the Glossary a ready-made, maintained index from
the words players use to the rules that decide them, rebuilt with every rules
update instead of hand-curated.

`match_terms()` finds glossary terms in a question so the judge can pre-load
the exact rules they point at (and so phrases like "Flying" or "Target" aren't
looked up as card names). Pure functions, no I/O: tested without a PDF.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

# "rule 702.2", "rules 810.8", "rule 704.5k", "rule 613". Section references
# ("section 6") are deliberately not collected: a whole section is too broad
# to pre-load.
_RULE_REF = re.compile(r"\brules?\s+(\d{3}(?:\.\d+[a-z]?)?)")
_SEE_ALSO = re.compile(r"See also ([^.]+)\.")
_ALIAS = re.compile(r"^See ([A-Z][^.,]*)\.$")
_SENSE = re.compile(r"^\d+\.\s")
# Glossary terms too generic to say anything about a question: matching them
# would pre-load rules for nearly every message.
_TOO_COMMON = frozenset(
    "card cards player players game turn spell spells ability abilities object objects "
    "permanent permanents creature creatures effect effects source sources owner controller "
    "control own you opponent opponents mana color colorless life land lands text name "
    "cast play draw if".split()
)


@dataclass
class GlossaryEntry:
    term: str
    definition: str
    # "keyword_ability", "keyword_action" or "term"
    kind: str = "term"
    # Rule ids in the order the definition cites them: "702.2", "704.5k", "613".
    rules: list[str] = field(default_factory=list)
    see_also: list[str] = field(default_factory=list)
    # Set when the whole entry is "See <other term>." (e.g. Wizardcycling).
    alias_of: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _heading(name: str) -> re.Pattern[str]:
    # A line holding only the heading; a page break (form feed) can precede it.
    return re.compile(r"^[\x0c ]*" + name + r"[ \t]*$", re.MULTILINE)


def _glossary_text(full_text: str) -> str:
    """The Glossary section: from its heading to Credits. The table of
    contents lists both headings too, so the last occurrences win."""
    starts = list(_heading("Glossary").finditer(full_text))
    ends = list(_heading("Credits").finditer(full_text))
    if not starts or not ends or ends[-1].start() <= starts[-1].end():
        return ""
    return full_text[starts[-1].end():ends[-1].start()]


def _looks_like_term(line: str) -> bool:
    # A term line is short and has no sentence punctuation; a continuation of
    # a definition split by a page break reads like a sentence fragment.
    return (
        0 < len(line) <= 60
        and line[0].isupper()
        and not line.endswith((".", ",", ";", ":", "”", "\""))
        and not _SENSE.match(line)
    )


def _blocks(text: str) -> list[list[str]]:
    blocks: list[list[str]] = []
    current: list[str] = []
    for raw in text.replace("\x0c", "\n").splitlines():
        line = raw.strip()
        if not line or line.isdigit():  # blank line or a page number
            if current:
                blocks.append(current)
                current = []
            continue
        current.append(line)
    if current:
        blocks.append(current)
    return blocks


def _kind(definition: str) -> str:
    if definition.startswith("A keyword ability"):
        return "keyword_ability"
    if definition.startswith("A keyword action"):
        return "keyword_action"
    return "term"


def parse_glossary(full_text: str) -> list[GlossaryEntry]:
    """Every Glossary entry in the rules text extracted from the PDF."""
    entries: list[GlossaryEntry] = []
    pending_term: str | None = None
    for block in _blocks(_glossary_text(full_text)):
        if pending_term is None and _looks_like_term(block[0]) and len(block) > 1:
            term, body = block[0], block[1:]
        elif pending_term is not None:
            term, body, pending_term = pending_term, block, None
        elif len(block) == 1 and _looks_like_term(block[0]):
            pending_term = block[0]  # the definition starts after a page break
            continue
        elif entries:
            # A definition continued across a page break.
            entries[-1].definition += " " + " ".join(block)
            continue
        else:
            continue
        entries.append(GlossaryEntry(term=term, definition=" ".join(body)))

    for entry in entries:
        entry.definition = re.sub(r"\s+", " ", entry.definition).strip()
        entry.kind = _kind(entry.definition)
        entry.rules = list(dict.fromkeys(_RULE_REF.findall(entry.definition)))
        entry.see_also = [
            name.strip()
            for match in _SEE_ALSO.findall(entry.definition)
            for name in re.split(r",\s*|\s+and\s+", match)
            if name.strip()
        ]
        alias = _ALIAS.match(entry.definition)
        entry.alias_of = alias.group(1).strip() if alias else None
    return entries


def _term_pattern(term: str) -> re.Pattern[str]:
    # Whole words, case-insensitive, allowing a plural or verb "s"/"es"/"ed"/"ing"
    # on the last word ("loyalty abilities" needs the y -> ies form too).
    words = term.lower().split()
    last = re.escape(words[-1])
    if last.endswith("y"):
        last = last[:-1] + "(?:y|ies)"
    last += r"(?:s|es|ed|d|ing)?"
    body = r"\s+".join([re.escape(w) for w in words[:-1]] + [last])
    return re.compile(r"(?<![\w-])" + body + r"(?![\w-])", re.IGNORECASE)


class TermIndex:
    """Finds glossary terms in free text. Built once per glossary."""

    def __init__(self, entries: list[GlossaryEntry]) -> None:
        by_term = {e.term: e for e in entries}
        self.entries: list[GlossaryEntry] = []
        for entry in entries:
            target = by_term.get(entry.alias_of or "")
            if target is not None and not entry.rules:
                entry = GlossaryEntry(
                    term=entry.term,
                    definition=entry.definition,
                    kind=target.kind,
                    rules=target.rules,
                    alias_of=target.term,
                )
            # "(Obsolete)" entries describe old card wording; the term itself is
            # what a player would type.
            name = re.sub(r"\s*\(.*?\)\s*", " ", entry.term).strip()
            if not name or name.lower() in _TOO_COMMON:
                continue
            self.entries.append(entry)
        # Longest first, so "Loyalty Ability" wins over "Loyalty" for the same words.
        self._patterns = sorted(
            ((_term_pattern(re.sub(r"\s*\(.*?\)\s*", " ", e.term).strip()), e)
             for e in self.entries),
            key=lambda pair: -len(pair[1].term),
        )

    def match_terms(self, text: str) -> list[GlossaryEntry]:
        """Glossary entries whose term appears in `text`, in order of first
        appearance. Overlapping matches go to the longer term."""
        taken: list[tuple[int, int]] = []
        found: list[tuple[int, GlossaryEntry]] = []
        for pattern, entry in self._patterns:
            for match in pattern.finditer(text):
                start, end = match.span()
                if any(start < e and s < end for s, e in taken):
                    continue
                taken.append((start, end))
                found.append((start, entry))
                break
        return [entry for _start, entry in sorted(found, key=lambda pair: pair[0])]
