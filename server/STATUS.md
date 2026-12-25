# STATUS: server/

_Where this stands right now. Update it when that changes._

Version 2.1.0, for one person hosting on their own server. See [`README.md`](README.md) for the layout.

## Works

- `/chat` and `/chat/stream`, with follow-ups, plain text, message splitting, fixed error
  codes and "start over": see the [API reference](../docs/API.md).
- Any OpenAI-compatible server for each of the three models (chat, embedding, classifier).
- Rule numbers checked against the rules, links checked against search results, and
  known model misbehaviour cleaned up after the answer.
- Rules downloaded, indexed, and refreshed daily.
- Published images for x86-64 and ARM64, built by `.github/workflows/images.yml` on each release.
- Optional: web search (SearXNG, Brave), a classifier, a fallback chat model, an API key.

## Tested how

- Unit tests: 175 for the API and agent, 38 for the rules server, 164 for the Scryfall server. CI also runs the whole stack
  with stand-in models, which proves the wiring and not the answers.
- `server/scripts/ask_judge.py` checks real answers; results depend on the model. With
  Gemma 4 E4B (4-bit, 8 GB graphics card) version 2 passed 81 of 100 (50 checks run twice), with a
  median of 4 seconds an answer. On the 98 that version 1 could also run: 81 against 65.
- Gemma as its own classifier refused no real question in the checks, but made answers no
  better (79 of 100).

## Known gaps

- Conversations are kept until deleted; nothing expires them.
- Small local models still misread some of the harder rules questions.
- OpenRouter has had one live question, answered correctly (Claude Haiku 5.5, with Jev as classifier).
  Its embeddings are only unit-tested.
- The chat app examples were run with stand-ins for Discord and Telegram, not the real services.
- Dependabot lists open alerts for `chromadb` and `orjson` with no fixed version yet. They are in Chroma's
  HTTP server and in tracing, and this project uses neither (checked 2026-12-25).
