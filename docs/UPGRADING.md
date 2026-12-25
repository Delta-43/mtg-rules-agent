# Moving from version 1

Version 2 is for one person hosting on their own server. Start with a fresh `.env`:
move the old one aside, run `./setup.sh`, then `docker compose up -d --build --remove-orphans`.
The rules index is rebuilt once. Old conversations are not carried over.

| Version 1 | Version 2 |
|---|---|
| `LLM_PROVIDER`, `OLLAMA_*`, `OPENROUTER_*` | `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` |
| `EMBEDDING_PROVIDER` and its settings | `EMBEDDING_MODEL`, and optionally its own address and key |
| `server/project_config.yml` | `.env` only |
| `run_bot.sh`, `stop_bot.sh` | `docker compose up -d`, `docker compose down` |
| A dedicated Ollama on port 11435 | Your own Ollama, see the [README](../README.md#ollama) |
| `API_KEYS`, daily quotas, per-minute limits | One optional `API_KEY` |
| Caddy | Your own reverse proxy, if you want one |
| `/metrics` | Removed |
| Web search always on | Optional: `./setup.sh` asks |
| 16 Scryfall tools | The 3 a judge needs |

`POST /chat` and `POST /chat/stream` still take `query` and `conversation_id`. New in the
stream: handle the `replace` event. See the [API reference](API.md).
