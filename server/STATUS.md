# STATUS: server/

_Where this stands right now. Update it when that changes._

Version 2, for one person hosting on their own server. See [`README.md`](README.md) for the layout.

## Works

- `/chat` and `/chat/stream`, with follow-ups, plain text, message splitting, fixed error
  codes and "start over": see the [API reference](../docs/API.md).
- Any OpenAI-compatible server for each of the three models (chat, embedding, classifier).
- Rule numbers checked against the rules, links checked against search results, and
  known model misbehaviour cleaned up after the answer.
- Rules downloaded, indexed, and refreshed daily.
- Optional: web search (SearXNG, Brave), a classifier, a fallback chat model, an API key.

## Tested how

- Unit tests for the API, agent, rules and Scryfall servers. CI also runs the whole stack
  with stand-in models, which proves the wiring and not the answers.
- `server/scripts/ask_judge.py` checks real answers. Results depend on the model.

## Known gaps

- Conversations are kept until deleted; nothing expires them.
- No published images: `docker compose` builds them on your machine.
- Small local models still misread some rules. Gemma 4 E4B (4-bit, 8 GB graphics card) passed 81 of
  100 answer checks in version 2, with a median of 4 seconds an answer; on the 98 that version 1
  could also run it was 81 against 65 (2026-12-25, 50 checks run twice). As its own classifier it
  refused no real question in the checks, but made answers no better (79 of 100).
