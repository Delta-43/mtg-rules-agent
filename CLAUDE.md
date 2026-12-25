# CLAUDE.md

Guidance for Claude Code (claude.ai/code) when working in this repository.

## What this is

A Magic: The Gathering rules judge that one person hosts on their own server. Server only: no
client or bot is shipped, but any chat app can use the API. A LangChain agent answers from
the Comprehensive Rules, Scryfall and (optionally) web search, and its citations are verified.

**Keep it small.** Models are plug and play, everything else is optional. Accounts, quotas, billing,
metrics and multi-user features were removed in version 2 on purpose.

- [`README.md`](README.md): setup. [`docs/API.md`](docs/API.md): the contract clients rely on.
- [`server/README.md`](server/README.md): layout and tests.
- [`server/STATUS.md`](server/STATUS.md): **update it when a change shifts what is true there.**
- [`server/llm_agent/CLAUDE.md`](server/llm_agent/CLAUDE.md), [`server/rules_mcp/CLAUDE.md`](server/rules_mcp/CLAUDE.md),
  [`server/scryfall_mcp/CLAUDE.md`](server/scryfall_mcp/CLAUDE.md): read before changing those parts.

## Commands

```bash
./setup.sh                                  # writes .env
docker compose up -d --build                # your code; without --build it runs the published images
python -m pytest server/tests/              # API and agent
(cd server && python -m pytest rules_mcp/tests/)
(cd server/scryfall_mcp && npm test)
scripts/lock_requirements.sh                # after editing a requirements.in
python3 scripts/check_markdown_links.py
```

Unit tests don't show whether answers are right. After changing the prompt, the pre-loading or the
answer checks, run `server/scripts/ask_judge.py` against a real model. Ask first: it can cost money.

## Rules that are easy to break

- **`.env` is the only settings file.** A new setting goes in `server/core_config/settings.py` (or
  `rules_mcp/settings.py`), in `docker-compose.yml`'s `environment:` (otherwise it never reaches
  the container) and in `.env.example`. Compose passes unset values as empty strings, so blank must
  mean unset.
- **Each model has its own address and key.** The chat key is reused only for the same address;
  never send it to a different server.
- **The server refuses to start on a public address without `API_KEY`** (`check_exposure()`). In a
  container the process always listens on `0.0.0.0`, so compose passes `BIND_ADDRESS`, the
  published address, for this check.
- **`/chat` is a contract.** Fields, event names and error codes are used by other people's bots. Add,
  don't rename.
- **`rules_mcp/` and `scryfall_mcp/` stay self-contained**: own settings and requirements, no imports
  from the rest of the repo.
- **Text formats that cross a service boundary** (the Scryfall output the agent parses, tool
  names) have two sides. Change both.
