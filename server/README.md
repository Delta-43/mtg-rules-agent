# server/

The API, the agent, and the two tool servers it uses. Where things stand: [`STATUS.md`](STATUS.md).
Why the code is the way it is: [`../CLAUDE.md`](../CLAUDE.md).

| Path | What it is |
|---|---|
| `app_api/` | FastAPI app: `/chat`, `/chat/stream`, `/conversations/{id}`, `/health`, a test page |
| `llm_agent/` | The agent, its checks on answers, the model factory, the classifier, web search |
| `core_config/` | Settings, from environment variables only |
| `rules_mcp/` | Self-contained MCP server for the Comprehensive Rules ([README](rules_mcp/README.md)) |
| `scryfall_mcp/` | Self-contained MCP server for cards and rulings ([README](scryfall_mcp/README.md)) |
| `searxng/` | Settings for the optional web search |
| `scripts/ask_judge.py` | Asks a real model questions and checks the answers |

## Tests

From the repo root, with Python 3.11 or newer:

```bash
python3 -m venv .venv
.venv/bin/pip install -r server/requirements.txt
.venv/bin/pip install -r server/requirements-dev.txt
.venv/bin/python -m pytest server/tests/
(cd server/scryfall_mcp && npm ci && npm test)
```

`rules_mcp` has its own requirements and tests: see its README.

These use no model. To judge answers, start the stack, then run the checks in
[`docs/testing/answer_checks.yml`](../docs/testing/answer_checks.yml) with the model in `.env`,
or another with `--model`. On a paid model this spends a little credit.

```bash
.venv/bin/python server/scripts/ask_judge.py --cases docs/testing/answer_checks.yml
```

To check the wiring without a model or key, set `LLM_MODEL=test/scripted` and
`EMBEDDING_MODEL=test/hash`. CI does this.

## Dependencies

Edit `requirements.in`, then run `scripts/lock_requirements.sh` (it needs `uv`).
