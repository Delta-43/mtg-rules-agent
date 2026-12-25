"""Finds card names in a question however they are typed.

The classifier's `card_name_candidates()` only sees capitalised phrases, but
people type "blood artist and wrath of god" on a phone. Those cards were left
for the model to look up, which cost one or two extra LLM rounds (several
seconds) per answer. This matches the question against Scryfall's public list
of every card name instead: exact names only, ignoring case and punctuation.

The list is fetched in the background and refreshed daily. Nothing about the
question leaves this process. Without a list (still loading, Scryfall down)
nothing is found and the agent looks cards up itself, as before.
"""

import asyncio
import logging
import re
import time

import httpx

logger = logging.getLogger(__name__)

CARD_NAMES_URL = "https://api.scryfall.com/catalog/card-names"
_REFRESH_SECONDS = 24 * 3600
_RETRY_SECONDS = 600
# Words that don't identify a card by themselves. A name needs two others:
# "the end" (a card) is in "until the end of turn", and one-word names
# ("Shock", "Sacrifice", "Opposition") are ordinary English.
_SMALL_WORDS = frozenset(
    "a an and are as at be by de for from i in into is it la my no not of off on or out "
    "the to up upon with you your".split()
)
# Real card names that are also everyday rules terms.
_RULES_TERMS = frozenset({"the command zone"})


def _words(text: str) -> list[str]:
    text = re.sub(r"[-–—/]", " ", text.lower())
    return re.sub(r"[^\w\s]", "", text).split()


class CardNameIndex:
    """Exact lookup of multi-word card names inside free text."""

    def __init__(self, names: list[str] | None = None) -> None:
        self._names: dict[str, str] = {}
        self._longest = 0
        self._next_load = 0.0
        self._loading: asyncio.Task[None] | None = None
        self.load(names or [])

    def load(self, names: list[str]) -> None:
        """Replaces the list. Each face of a "Front // Back" card counts."""
        index: dict[str, str] = {}
        for name in names:
            for face in name.split(" // "):
                words = _words(face)
                key = " ".join(words)
                if key in _RULES_TERMS or sum(w not in _SMALL_WORDS for w in words) < 2:
                    continue
                index.setdefault(key, face)
        self._names = index
        self._longest = max((len(key.split()) for key in index), default=0)

    def find(self, text: str) -> list[str]:
        """The card names in `text`, in order, the longest match at each word."""
        words = _words(text)
        found: list[str] = []
        at = 0
        while at < len(words):
            for size in range(min(self._longest, len(words) - at), 1, -1):
                name = self._names.get(" ".join(words[at:at + size]))
                if name is not None:
                    if name not in found:
                        found.append(name)
                    at += size
                    break
            else:
                at += 1
        return found

    def refresh_soon(self) -> None:
        """Starts a background load when the list is missing or a day old.
        Never waited for: a question must not be slower because of it."""
        if time.monotonic() < self._next_load or (self._loading and not self._loading.done()):
            return
        self._loading = asyncio.create_task(self._fetch())

    async def _fetch(self) -> None:
        self._next_load = time.monotonic() + _RETRY_SECONDS
        headers = {"Accept": "application/json"}  # Scryfall refuses requests without one
        try:
            async with httpx.AsyncClient(timeout=20, headers=headers) as client:
                response = await client.get(CARD_NAMES_URL)
                response.raise_for_status()
                names = response.json()["data"]
            # Building the index takes a noticeable fraction of a second.
            await asyncio.to_thread(self.load, names)
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
            logger.warning("Card name list not loaded: %s", type(error).__name__)
            return
        self._next_load = time.monotonic() + _REFRESH_SECONDS
        logger.info("Card name list loaded: %d names", len(self._names))
