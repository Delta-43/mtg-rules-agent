# rules-mcp

Ingest, index and refresh of the Comprehensive Rules. The project's map, commands and shared rules are in [`../../CLAUDE.md`](../../CLAUDE.md).

- `ingestor.py`'s `recreate=True` clears the persist dir's *contents*, never the directory:
  it is a Docker bind mount and `rmtree` on a mount point fails with "Device or resource busy".
- The "already ingested" check at boot is the `.ingest_complete` marker file, not a Chroma
  query: chromadb caches state per persist path within a process, and a throwaway client
  leaves the next one (the one `ingest()` opens after a wipe) failing writes with "attempt to
  write a readonly database".
- Ingest is incremental: deterministic chunk ids (`{rule_id}::{i}`) plus content hashes in
  `.ingest_manifest.json`; only changed rules are re-embedded. A persist dir that predates
  the manifest would double its chunks on the first ingest, so run one
  `python -m rules_mcp.ingestor` (full recreate) to baseline it. Run it via one clean
  background mechanism: a killed process mid-recreate leaves a partially wiped collection.
- `.embedding_signature` records which embedding model built the collection;
  a change forces a full re-embed. **Boot checks it
  too** (`embeddings_changed()`), not just `ingest()`: boot only ingested when the rules changed, so
  a model switch once left a server serving a 1024-d index to 768-d queries and every `search_rules`
  call failed, hidden by the agent's fallbacks. An index with no signature file is judged by its
  stored vector dimension (read from `chroma.sqlite3` with plain `sqlite3`, never a chromadb client):
  a mismatch rebuilds, a match adopts the current signature.
- **A failed boot ingest that leaves no marker exits the process** (the restart policy retries),
  rather than serving a partial collection; a missing marker always means a clean rebuild. A failed
  refresh with a complete index keeps serving it. Hosted embeddings retry 429s (`max_retries=6`).
- **A parser bug once dropped ~30% of the rules** (807 parsed instead of ~1,172): headings
  without terminal punctuation (every keyword-ability rule, e.g. `702.19. Trample`) were
  discarded with their subrules. Fixed; `server/rules_mcp/tests/` covers the shape. A rule
  count drifting toward ~807 means it is back.
- **New rules editions arrive by themselves**: rules-mcp re-checks Wizards' page daily while running
  (`REFRESH_INTERVAL_HOURS`; it once only looked at boot) and ingests the changed rules in place, never a
  recreate. Its `/health` reports the edition the index holds (`.rules_edition` beside the index, written only after
  an ingest succeeds, so a failed one is retried at the next check and never reported as served).
- **Its Chroma tools run in worker threads** (`_blocking()` in `server.py`): FastMCP runs a plain
  `def` tool on its event loop, so one slow search once held up every other call. A new tool that does
  I/O follows the same pattern.
- `rules-mcp` does not serve HTTP until its first ingest finishes (minutes). A container that
  depends on it must wait for it to be healthy, or restart until it is (compose uses `depends_on: service_healthy`).
