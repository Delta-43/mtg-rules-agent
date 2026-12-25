# mtg-rules-mcp

A standalone Model Context Protocol (MCP) server that exposes **semantic search over
the Magic: The Gathering Comprehensive Rules**, backed by a local ChromaDB vector
index kept current from the official rules PDF on wizards.com.

Unlike the several existing Scryfall-card-focused MCP servers in the MTG/MCP
ecosystem, this project is scoped specifically to rules text — it's meant to be
composed alongside a card-data MCP server (e.g.
[bmurdock/scryfall-mcp](https://github.com/bmurdock/scryfall-mcp)) rather than
duplicate that surface.

This package is deliberately self-contained (no imports from outside `rules_mcp/`)
so it can be lifted into its own repository unchanged.

## What it exposes

### Tools

- `search_rules(query, section?, k?)` — semantic search over the Comprehensive
  Rules. Returns matching rule chunks tagged with their `rule_id` for citation.
  `section` optionally restricts results to a chapter/section number (e.g. `"704"`).
- `get_rule_by_id(rule_id)` — exact lookup by rule number (e.g. `"702.19"`),
  not semantic search. Used to independently verify a specific rule number
  actually exists before citing it (see the main repo's `CLAUDE.md` for why
  this exists and why `search_rules` isn't reliable for that job).
- `get_rules_chapter(chapter)` — exact fetch of an entire chapter (e.g.
  `"122"` for Counters), every rule in it, no similarity ranking at all.
  For "framework" rules questions (how counters/replacement effects/
  layers/state-based actions work in general) where `search_rules` can
  fail to surface the governing rule because it's worded too abstractly to
  match a specific-card-phrased query — confirmed live: rule 122.6 never
  surfaced for any natural phrasing of a real Doubling Season question,
  ranking 974th of 1172 rules by embedding similarity. See the main repo's
  `CLAUDE.md`/`server/STATUS.md` for the full writeup, including
  `llm_agent/agent.py`'s deterministic `FRAMEWORK_CHAPTER_TRIGGERS`, which
  pre-seeds a call to this tool for questions matching a known keyword
  list, ahead of the model's own reasoning.
- `match_rule_terms(text)` — finds Comprehensive Rules **Glossary** terms in a
  question (keyword abilities like "Deathtouch", keyword actions like
  "Proliferate", defined terms like "Dies") and returns the rule numbers each
  entry cites, as JSON. The judge backend uses it to pre-load those exact
  rules; the answering model never sees this tool. The glossary is parsed
  from the same PDF (`glossary.py`) into `MagicCompRules_glossary.json` beside
  the rules JSON; a boot that finds it missing builds it from the PDF on disk
  without re-ingesting anything.
- `get_rule_text(rule_ids)` — whole rules, exactly as the parser holds them
  (section, text, lettered subrules), as JSON. The judge backend sends each
  cited rule's text with the answer so a reader can open it; the answering
  model never sees this tool. It reads the parsed rules JSON, not the vector
  index, whose chunks overlap and can split a line.

## Transport

Runs over MCP **Streamable HTTP**:

```bash
python -m rules_mcp.server
```

**It does not serve HTTP until its first ingest finishes**, which takes minutes from an empty index
and seconds with an existing one. Anything that depends on it must wait for its health check.

Configure with environment variables (see `settings.py`):

| Variable | Default | Purpose |
|---|---|---|
| `HTTP_HOST` | `0.0.0.0` | Bind address |
| `HTTP_PORT` | `8100` | Bind port |
| `EMBEDDING_BASE_URL` | `LLM_BASE_URL` | Any OpenAI-compatible server, ending in `/v1` |
| `EMBEDDING_MODEL` | *(required)* | Embedding model; `test/hash` is a keyless stand-in for CI |
| `EMBEDDING_API_KEY` | *(none)* | Defaults to `LLM_API_KEY` when the server is the same |
| `CHROMA_PERSIST_DIR` | `./data/chroma` | Vector store path |
| `CHROMA_COLLECTION_NAME` | `mtg_rules` | Chroma collection name |
| `PDF_PARSER_DIR` | `./data/pdf_parser` | Rules PDF/JSON path |
| `REFRESH_ON_BOOT` | `true` | Check for a newer rules PDF and re-ingest on startup |
| `REFRESH_INTERVAL_HOURS` | `24` | While running, check this often for a newer rules PDF (0 = only at boot) |
| `INGEST_CONCURRENCY` | CPU count, capped at 8 | Concurrent embedding batches during ingestion — see "Ingestion concurrency" below |

## Running standalone

```bash
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
EMBEDDING_BASE_URL=http://localhost:11434/v1 EMBEDDING_MODEL=mxbai-embed-large ./.venv/bin/python -m rules_mcp.server
```

Or via Docker (this directory is a self-contained build context):

```bash
docker build -t mtg-rules-mcp .
docker run -p 127.0.0.1:8100:8100 --add-host host.docker.internal:host-gateway \
  -e EMBEDDING_BASE_URL=http://host.docker.internal:11434/v1 \
  -e EMBEDDING_MODEL=mxbai-embed-large mtg-rules-mcp
```

## Verifying with the MCP Inspector

```bash
npx @modelcontextprotocol/inspector
```

Connect to `http://localhost:8100/mcp` (Streamable HTTP) and call `search_rules`
with a real rules question to confirm `rule_id`-tagged citations come back.

## Running tests

`tests/` covers the parser, glossary, index checks and refresh with small fixtures. From `server/`:

```bash
pip install -r rules_mcp/requirements.txt
pip install pytest
python -m pytest rules_mcp/tests/
```

## Manual ingestion

The server re-ingests automatically on boot when the rules PDF changed or the
Chroma index is empty (see `REFRESH_ON_BOOT`), and checks Wizards' rules page
again every `REFRESH_INTERVAL_HOURS` while it runs: a new edition is
re-embedded in place, without a restart, and searches keep working meanwhile.
`/health` reports the indexed edition (`rules.effective`: the PDF's own
"effective as of" date, recorded in `.rules_edition` beside the index only
after an ingest succeeds, so a failed ingest is retried at the next check). Ingestion is incremental: each
rule's content hash is tracked in a `.ingest_manifest.json` file next to the
Chroma persist dir, so a Comprehensive Rules update only re-embeds the rules
whose text actually changed, not the whole collection (1,174 rules in 1,955 chunks today).

To force a full rebuild manually (wipes and re-embeds everything):

```bash
python -m rules_mcp.parser     # download/parse the latest Comprehensive Rules
python -m rules_mcp.ingestor   # re-embed and rebuild the Chroma index
```

Run this once after upgrading an existing deployment to a version with
incremental ingestion — a persist dir from before has no manifest, so its
first incremental ingest would otherwise add new-scheme chunks without
deleting the old ones.

## Embeddings

Embedding uses the `/embeddings` endpoint of any OpenAI-compatible server (`EMBEDDING_BASE_URL`,
`EMBEDDING_MODEL`). **Matching dimensions is not the same as a compatible vector
space**: two embedding models don't place similar text at comparable
coordinates. `ingest()` records which model built the collection
(`.embedding_signature` next to the Chroma persist dir) and forces a full
re-embed, not an incremental diff, whenever it changes, so a model switch
never mixes two vector spaces in one collection.

`EMBEDDING_MODEL=test/hash` gives deterministic, keyless vectors
from a SHA-256 of the text. Search results are meaningless; CI's smoke test
uses it.

## Ingestion concurrency

`INGEST_CONCURRENCY` (default: CPU count, capped at 8) controls how many
embedding batches `ingest()` sends concurrently. Hosted embeddings are
latency-bound, so a few requests in flight shorten a full rebuild; past
about 8, 429 "model busy" retries eat the gain.
