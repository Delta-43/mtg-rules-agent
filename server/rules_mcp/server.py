import asyncio
import json
import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from langchain_chroma import Chroma
# NOTE: pinned to mcp<2 (see requirements.txt) to match langchain-mcp-adapters,
# which as of this writing still requires mcp<2.0.0. mcp v2 renamed this class to
# MCPServer (mcp.server.mcpserver) -- revisit this import once
# langchain-mcp-adapters supports mcp v2.
from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from .embeddings import build_embeddings
from .glossary import GlossaryEntry, TermIndex
from .ingestor import INGEST_MARKER, RulesIngestor, embeddings_changed
from .parser import MTGRulesPDFParser, refresh_if_needed, rules_effective_date
from .settings import Settings as Config

logging.basicConfig(level=getattr(logging, Config.LOG_LEVEL))
logger = logging.getLogger(__name__)

mcp = FastMCP("mtg-rules", host=Config.HTTP_HOST, port=Config.HTTP_PORT)


# Which rules are loaded, for /health (how to tell which edition is indexed)
_rules: dict[str, str | None] = {"effective": None, "checked_at": None}


@mcp.custom_route("/health", methods=["GET"])
async def health(_request: Request) -> JSONResponse:
    return JSONResponse({"status": "healthy", "rules": dict(_rules)})


# The edition the index was built from, written only after an ingest
# succeeds. The PDF on disk is not proof: a refresh replaces it before the
# ingest, so an ingest that then fails would leave /health naming an edition
# that isn't searchable, and the PDF looking current would stop any retry.
EDITION_FILE = ".rules_edition"


def _edition_path() -> Path:
    return Path(Config.CHROMA_PERSIST_DIR) / EDITION_FILE


def _index_edition() -> str | None:
    try:
        return _edition_path().read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def _pdf_edition() -> str | None:
    return rules_effective_date(Path(Config.PDF_PARSER_DIR) / Config.RULES_PDF_FILENAME)


def _record_edition(edition: str | None) -> None:
    if edition:
        _edition_path().write_text(edition + "\n", encoding="utf-8")


def _ensure_json_matches_pdf() -> None:
    # A parse that failed after a download leaves the old JSON behind the new
    # PDF; ingesting it and recording the PDF's edition would be a lie.
    parser = MTGRulesPDFParser()
    json_path, pdf_path = parser.json_path, parser.pdf_path
    if json_path.exists() and json_path.stat().st_mtime >= pdf_path.stat().st_mtime:
        return
    if parser.parse_pdf() is None:
        raise RuntimeError("Could not parse the rules PDF")


def _note_rules_checked() -> None:
    _rules["effective"] = _index_edition()
    _rules["checked_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")


# Built lazily (see _get_vector_store) so it's only opened *after* _bootstrap() has
# finished any recreate=True rebuild — opening it earlier and then having ingest()
# rmtree the persist dir out from under an already-open Chroma client is asking for
# stale-handle trouble.
_vector_store: Chroma | None = None
# Tools run in worker threads (see _blocking), so two first calls must not
# both build a client.
_vector_store_lock = threading.Lock()


def _get_vector_store() -> Chroma:
    global _vector_store
    with _vector_store_lock:
        if _vector_store is None:
            embeddings = build_embeddings()
            _vector_store = Chroma(
                collection_name=Config.CHROMA_COLLECTION_NAME,
                embedding_function=embeddings,
                persist_directory=Config.CHROMA_PERSIST_DIR,
            )
    return _vector_store


async def _blocking(func: Callable[..., str], *args: Any) -> str:
    # FastMCP runs a plain `def` tool on its event loop, so one search waiting
    # on the embedding API held up every other call: 20 concurrent searches
    # took 20 times as long as one (load test, 2026-12-15). In a thread they
    # overlap.
    return await asyncio.to_thread(func, *args)


@mcp.tool()
async def search_rules(query: str, section: str | None = None, k: int = 5) -> str:
    """Semantically search the Magic: The Gathering Comprehensive Rules.

    Args:
        query: Natural-language rules question or interaction to search for.
        section: Optional chapter/section number to restrict results to (e.g. "704").
        k: Max number of matching rule chunks to return (default 5, max 10).
    """
    return await _blocking(_search_rules, query, section, k)


def _search_rules(query: str, section: str | None, k: int) -> str:
    search_kwargs: dict = {"k": max(1, min(k, 10))}
    if section:
        search_kwargs["filter"] = {"section_id": section}

    retriever = _get_vector_store().as_retriever(
        search_type="similarity", search_kwargs=search_kwargs
    )
    docs = retriever.invoke(query)

    if not docs:
        message = f"No rules found matching '{query}'"
        if section:
            message += f" in section {section}"
        return message + "."

    parts = []
    for doc in docs:
        rule_id = doc.metadata.get("rule_id", "Unknown")
        parts.append(f"[{rule_id}] {doc.page_content}")
    return "\n\n".join(parts)


@mcp.tool()
async def get_rule_by_id(rule_id: str) -> str:
    """Look up a specific Magic: The Gathering rule by its exact number (e.g.
    "702.19"), not a semantic search. Confirms whether a rule number actually
    exists and returns its real text if so -- use this to verify a specific
    rule number before citing it, rather than trusting memory.

    Args:
        rule_id: Exact top-level rule number, e.g. "702.19" (not a lettered
            subrule like "702.19a" -- rules are indexed at the parent-rule
            level, so strip any trailing letter first).
    """
    return await _blocking(_get_rule_by_id, rule_id)


def _get_rule_by_id(rule_id: str) -> str:
    result = _get_vector_store().get(where={"rule_id": rule_id})
    documents = result.get("documents") or []
    if not documents:
        return f"No rule found with id '{rule_id}'."
    return f"[{rule_id}] " + "\n".join(documents)


_term_index: tuple[float, TermIndex] | None = None


def _get_term_index() -> TermIndex | None:
    # Reloaded when the glossary file changes (a rules update rewrites it).
    global _term_index
    path = Path(Config.PDF_PARSER_DIR) / Config.GLOSSARY_JSON_FILENAME
    if not path.exists():
        return None
    mtime = path.stat().st_mtime
    if _term_index is None or _term_index[0] != mtime:
        entries = [GlossaryEntry(**e) for e in json.loads(path.read_text(encoding="utf-8"))]
        _term_index = (mtime, TermIndex(entries))
    return _term_index[1]


@mcp.tool()
def match_rule_terms(text: str) -> str:
    """Find Comprehensive Rules Glossary terms (keyword abilities, keyword
    actions and defined rules terms such as "Deathtouch", "Dies" or "Target")
    in a piece of text, with the rule numbers each term's glossary entry
    cites. Returns a JSON list of {term, kind, rules}, in order of
    appearance; an empty list when the glossary hasn't been built yet.

    Used by the judge backend to pre-load the exact rules a question's terms
    point at. Not offered to the answering model.

    Args:
        text: The question or passage to scan.
    """
    index = _get_term_index()
    if index is None:
        return "[]"
    return json.dumps(
        [{"term": e.term, "kind": e.kind, "rules": e.rules} for e in index.match_terms(text)]
    )


_rule_index: tuple[float, dict[str, dict]] | None = None


def _get_rule_index() -> dict[str, dict] | None:
    # The parser's whole rules, by rule id; reloaded when a rules update
    # rewrites the file. Search chunks overlap and split lines, so text meant
    # for people comes from here.
    global _rule_index
    path = Path(Config.PDF_PARSER_DIR) / Config.RULES_JSON_FILENAME
    if not path.exists():
        return None
    mtime = path.stat().st_mtime
    if _rule_index is None or _rule_index[0] != mtime:
        index: dict[str, dict] = {}
        for chapter in json.loads(path.read_text(encoding="utf-8")):
            for section in chapter.get("sections", []):
                title = f"{section.get('section_id', '')}. {section.get('section_title', '')}"
                for rule in section.get("rules", []):
                    index[rule["rule_id"]] = {
                        "section": title,
                        "text": rule.get("text", ""),
                        "subrules": [
                            {"id": sub["subrule_id"], "text": sub["text"]}
                            for sub in rule.get("subrules", [])
                        ],
                    }
        _rule_index = (mtime, index)
    return _rule_index[1]


@mcp.tool()
def get_rule_text(rule_ids: list[str]) -> str:
    """The exact text of whole Comprehensive Rules, for showing to people:
    a JSON object of rule id -> {section, text, subrules: [{id, text}]},
    with unknown ids left out.

    Used by the judge backend so a reader can open a cited rule. Not offered
    to the answering model.

    Args:
        rule_ids: Top-level rule numbers, e.g. ["702.19", "613.1"].
    """
    index = _get_rule_index() or {}
    return json.dumps({rid: index[rid] for rid in rule_ids if rid in index}, ensure_ascii=False)


@mcp.tool()
async def get_rules_chapter(chapter: str) -> str:
    """Look up the complete text of an entire Magic: The Gathering Comprehensive
    Rules chapter by its number (e.g. "122" for Counters, "614" for Replacement
    Effects) -- every rule in that chapter, not a semantic search.

    Use this for "framework" rules questions -- how counters, replacement
    effects, layers/continuous effects, or state-based actions work in
    general -- rather than search_rules. These chapters are worded abstractly
    (they don't mention specific cards, keywords, or permanent types), so a
    card-specific search_rules query often fails to surface the one rule that
    actually resolves the interaction even though it's the governing rule.
    Confirmed live: for "does a planeswalker's ETB loyalty count as counters
    put on it for Doubling Season's replacement effect," search_rules never
    surfaces rule 122.6 (the rule that answers this) for any natural phrasing
    of the question -- it ranks near the bottom of the entire 1172-rule index
    by embedding similarity, despite being the rule that matters. Chapters are
    small (single digits to ~30 rules), so fetching the whole thing is cheap
    and, unlike a ranked top-k search, is guaranteed to include every rule in
    it regardless of how oddly one specific rule's wording happens to embed.

    Args:
        chapter: Exact chapter number, e.g. "122" (not a full rule number like
            "122.6" -- use get_rule_by_id for a single rule).
    """
    return await _blocking(_get_rules_chapter, chapter)


def _get_rules_chapter(chapter: str) -> str:
    result = _get_vector_store().get(where={"section_id": chapter})
    documents = result.get("documents") or []
    metadatas = result.get("metadatas") or []
    if not documents:
        return f"No chapter found with number '{chapter}'."

    by_rule: dict[str, list[str]] = {}
    for doc, meta in zip(documents, metadatas):
        by_rule.setdefault(meta["rule_id"], []).append(doc)
    parts = [f"[{rule_id}] " + "\n".join(chunks) for rule_id, chunks in sorted(by_rule.items())]
    return "\n\n".join(parts)


def _index_is_empty() -> bool:
    # Checked via the ingest-complete marker file rather than by opening a Chroma
    # client: chromadb caches system state per persist_directory within a
    # process, so a client opened here just to read a count would leave the
    # *next* client (ingest()'s own, after recreate=True wipes and rebuilds this
    # same path) stuck against stale state -- writes fail with "attempt to write
    # a readonly database". See INGEST_MARKER in ingestor.py.
    return not (Path(Config.CHROMA_PERSIST_DIR) / INGEST_MARKER).exists()


def _bootstrap() -> None:
    """Refresh the rules PDF/JSON and (re)ingest into Chroma only when something
    actually changed, so a container restart doesn't re-embed the collection
    every time. The ingest itself is incremental (see RulesIngestor.ingest): a
    Comprehensive Rules update only re-embeds the rules whose text actually
    changed, tracked via a content-hash manifest -- not the whole collection.
    A genuinely empty index takes the same code path and just finds everything
    "new", since there's no prior manifest to diff against."""
    if not Config.REFRESH_ON_BOOT:
        return
    try:
        json_updated = refresh_if_needed()
        chroma_is_empty = _index_is_empty()
        stale_embeddings = not chroma_is_empty and embeddings_changed(
            Path(Config.CHROMA_PERSIST_DIR)
        )
        edition, indexed = _pdf_edition(), _index_edition()
        # An index with no edition file predates it and is adopted below.
        behind = not chroma_is_empty and indexed is not None and edition != indexed
        if json_updated or chroma_is_empty or stale_embeddings or behind:
            logger.info(
                "Ingesting rules into ChromaDB (updated=%s, empty=%s, embeddings changed=%s, "
                "index edition %s behind the PDF's %s)...",
                json_updated,
                chroma_is_empty,
                stale_embeddings,
                indexed,
                edition,
            )
            if behind and not json_updated:
                _ensure_json_matches_pdf()
            # No marker means no complete index: whatever is in the dir is
            # left over from an interrupted run, so start clean rather than
            # build on top of it.
            RulesIngestor().ingest(recreate=stale_embeddings or chroma_is_empty)
        else:
            logger.info("Rules index already current; skipping ingest.")
        _record_edition(edition)
    except Exception:
        if _index_is_empty():
            # A failed ingest leaves a partial collection and no marker.
            # Serving it would answer searches from a fraction of the rules;
            # exiting lets the container's restart policy try again instead.
            logger.exception("Rules ingest on boot failed and left no complete index; exiting.")
            raise SystemExit(1) from None
        logger.exception("Rules refresh on boot failed; serving the existing complete index.")


def refresh_running() -> bool:
    """One check for newer rules while serving. Only rules whose text changed
    are re-embedded (incremental ingest, never a recreate), into the same
    collection the tools read, so searches keep working throughout. Returns
    True when new rules were loaded."""
    global _vector_store
    try:
        downloaded = refresh_if_needed()
        edition = _pdf_edition()
        # Also retries an ingest that failed on an earlier check: the PDF is
        # current by then, so only the edition file says the index is not.
        if not downloaded and (edition is None or edition == _index_edition()):
            return False
        logger.info("Rules edition %s is not indexed yet; ingesting the changed rules...", edition)
        if not downloaded:  # a retry: the parse after its download may have failed
            _ensure_json_matches_pdf()
        RulesIngestor().ingest(recreate=False)
        _record_edition(edition)
        # Reopen on next use, so nothing keeps a handle from before the ingest.
        _vector_store = None
        return True
    except Exception:
        # The previous index is complete and still served; the next check retries.
        logger.exception("Rules refresh while running failed; keeping the current index.")
        return False
    finally:
        _note_rules_checked()


def _refresh_loop(interval_hours: int) -> None:
    while True:
        time.sleep(interval_hours * 3600)
        refresh_running()


def main() -> None:
    _bootstrap()
    _note_rules_checked()
    if Config.REFRESH_INTERVAL_HOURS > 0:
        threading.Thread(
            target=_refresh_loop, args=(Config.REFRESH_INTERVAL_HOURS,),
            name="rules-refresh", daemon=True,
        ).start()
    mcp.run(transport="streamable-http")


if __name__ == "__main__":
    main()
