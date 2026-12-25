<h1 align="center">
  <img src="assets/MTG-Azor-Icon.png" height="90" alt="MTG Azor icon">
  <img src="assets/MTG-Azor-Logo.png" height="90" alt="MTG Azor">
</h1>

<p align="center">
  <i>An AI Magic: The Gathering rules judge — every rule it cites is checked, and any it can't confirm is marked.</i>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-AGPL%203.0-blue.svg" alt="License"></a>
  <a href="https://github.com/Delta-43/mtg-rules-agent/releases/latest"><img src="https://img.shields.io/github/v/release/Delta-43/mtg-rules-agent" alt="Latest release"></a>
  <a href="https://github.com/Delta-43/mtg-rules-agent/commits/main"><img src="https://img.shields.io/github/last-commit/Delta-43/mtg-rules-agent" alt="Last commit"></a>
  <a href="https://github.com/Delta-43/mtg-rules-agent/graphs/contributors"><img src="https://img.shields.io/github/contributors-anon/Delta-43/mtg-rules-agent?color=yellow" alt="Contributors"></a>
</p>

<p align="center">
  <a href="https://github.com/Delta-43/mtg-rules-agent/actions/workflows/server-ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/Delta-43/mtg-rules-agent/server-ci.yml?branch=main&label=server" alt="server CI"></a>
  <a href="https://github.com/Delta-43/mtg-rules-agent/actions/workflows/scryfall-mcp-ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/Delta-43/mtg-rules-agent/scryfall-mcp-ci.yml?branch=main&label=scryfall-mcp" alt="scryfall-mcp CI"></a>
  <a href="https://github.com/Delta-43/mtg-rules-agent/actions/workflows/compose-validate.yml"><img src="https://img.shields.io/github/actions/workflow/status/Delta-43/mtg-rules-agent/compose-validate.yml?branch=main&label=package" alt="package CI"></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white" alt="Python 3.14">
  <img src="https://img.shields.io/badge/TypeScript-5.9-3178C6?logo=typescript&logoColor=white" alt="TypeScript 5.9">
  <img src="https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white" alt="Docker Compose">
</p>

<p align="center">
  <a href="#-what-it-does">What it does</a> •
  <a href="#-architecture">Architecture</a> •
  <a href="#-project-status">Project Status</a> •
  <a href="#-quick-start">Quick Start</a> •
  <a href="#-choose-your-models">Models</a> •
  <a href="#-use-it">Use it</a> •
  <a href="#-tech-stack">Tech Stack</a> •
  <a href="#-project-structure">Project Structure</a> •
  <a href="#-documentation">Documentation</a>
</p>

> [!TIP]
> This is a server for one person to host, for themselves and their friends. It has no bot of
> its own, but [connecting Discord or Telegram](docs/CONNECT_A_CHAT_APP.md) takes under 40 lines.

---

## 🧠 What it does

Ask a rules question in plain words. The server looks up the rules, cards and rulings the
question needs, gives them to the model you chose, and checks the answer before you get it.

- **Current rules** — downloads the Comprehensive Rules, indexes them, and checks for a new edition every day.
- **Live card data** — reads card text and official rulings from Scryfall.
- **Checked citations** — looks up every rule number in an answer, down to the subrule, and marks any it can't find `(unverified)`.
- **Any model** — chat, embedding and classifier models each run on any OpenAI-compatible server, local or hosted.
- **Follow-ups** — remembers the last 5 questions of each conversation (`HISTORY_TURNS`).
- **Optional web search** — for tournament policy and other things the rules don't cover. Pages it reads are treated as untrusted.
- **Optional classifier** — a small model that turns away off-topic questions before the chat model runs.

Answers are only as good as the model you choose. Check anything that matters with a judge.

## 🏗 Architecture

```mermaid
flowchart LR
    client["💬 Your client"] --> judge["⚖️ mtg-judge"]
    judge --> models["🧠 Your models"]
    judge --> rules["📖 rules-mcp"]
    judge --> cards["🃏 scryfall-mcp"]
    judge -. optional .-> web["🔎 searxng"]
    rules --> models
```

`mtg-judge` is [`server/app_api/`](server/app_api) and [`server/llm_agent/`](server/llm_agent);
the two tool servers are [`server/rules_mcp/`](server/rules_mcp) and
[`server/scryfall_mcp/`](server/scryfall_mcp). [`docs/DESCRIPTION.md`](docs/DESCRIPTION.md)
follows one question from start to finish.

## 📊 Project Status

| Component | Status | Detail |
|---|---|---|
| [API and agent](server/README.md) | ![Live](https://img.shields.io/badge/-Live-brightgreen) | Streaming, follow-ups, plain text, message splitting |
| [Rules server](server/rules_mcp/README.md) | ![Live](https://img.shields.io/badge/-Live-brightgreen) | Search, exact lookup, whole chapters, daily refresh |
| [Scryfall server](server/scryfall_mcp/README.md) | ![Live](https://img.shields.io/badge/-Live-brightgreen) | Card search, card text, rulings |
| Web search, classifier | ![Optional](https://img.shields.io/badge/-Optional-blue) | Off until you turn them on |

With Gemma 4 E4B on an 8 GB graphics card, version 2 passed 81 of 98 answer checks, and version 1
passed 65. [`server/STATUS.md`](server/STATUS.md) has the details and the known gaps.

## 🚀 Quick Start

You need [Docker](https://docs.docker.com/get-docker/) with Compose, and a model (see below).

```bash
git clone https://github.com/Delta-43/mtg-rules-agent.git
cd mtg-rules-agent
./setup.sh                      # asks a few questions, writes .env
docker compose up -d            # downloads the images and starts
```

The first start downloads and indexes the rules, which takes a few minutes. Then
open <http://localhost:8000>, or run `./scripts/chat_cli.py` (it needs Python and `requests`).

**`.env` is the only settings file.** Run `./setup.sh` again or edit it by hand
([`.env.example`](.env.example) explains every setting), then `docker compose up -d`.

The images are on GitHub's registry, for x86-64 and ARM64. To update to the newest version 2:

```bash
git pull
docker compose pull
docker compose up -d
```

To run your own changes instead, use `docker compose up -d --build`.

## 🤖 Choose your models

There are three, each set by name. Each can run on its own server; by default they
all use the chat model's.

| Model | Settings | What it needs |
|---|---|---|
| **Chat** (required) | `LLM_MODEL`, `LLM_BASE_URL`, `LLM_API_KEY` | Tool calling, and a context of 16k tokens or more |
| **Embedding** (required) | `EMBEDDING_MODEL`, `EMBEDDING_BASE_URL`, `EMBEDDING_API_KEY` | An `/embeddings` endpoint. Changing it rebuilds the index |
| **Classifier** (optional) | `CLASSIFIER_MODEL`, `CLASSIFIER_BASE_URL`, `CLASSIFIER_API_KEY` | Any small chat model, or `typesafe/jev-1.14` on OpenRouter |

You can mix them: for example a hosted chat model with a local classifier and local embeddings.

### Ollama

Containers reach Ollama over the network, and its default context is too small for the
rules this judge loads. Start it with both settings:

```bash
OLLAMA_HOST=0.0.0.0 OLLAMA_CONTEXT_LENGTH=16384 ollama serve
```

If Ollama runs as a systemd service, set the same two with `sudo systemctl edit ollama`.
`0.0.0.0` also opens Ollama to your network, so keep its port behind your firewall
(and allow Docker's networks through it). Pull your models, then:

```ini
LLM_BASE_URL=http://host.docker.internal:11434/v1
LLM_MODEL=<a model with tool calling>
EMBEDDING_MODEL=mxbai-embed-large
CLASSIFIER_MODEL=<a small model, or blank>
```

Gemma 4 E4B is a good place to start: it fits an 8 GB graphics card and answers in a few
seconds, but still gets some harder rules questions wrong.

On a slow machine, raise `LLM_TIMEOUT_SECONDS`, `TURN_DEADLINE_SECONDS` and
`CLASSIFIER_TIMEOUT_SECONDS`. `LLM_REASONING_EFFORT=none` stops
a thinking model from thinking first. Without a graphics card, expect answers to take minutes, and
leave the classifier off: it can add 10 seconds or more to each question.

### OpenRouter

```ini
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_API_KEY=<your key>
LLM_MODEL=anthropic/claude-haiku-5.5
EMBEDDING_MODEL=baai/bge-base-en-v1.5
CLASSIFIER_MODEL=typesafe/jev-1.14
```

By default only hosts that keep no data are used. `:free` models have none, so they
need `OPENROUTER_ZERO_RETENTION=false`.

## 💬 Use it

```bash
curl http://localhost:8000/chat -H 'Content-Type: application/json' \
  -d '{"query": "What happens during the untap step?", "conversation_id": "me"}'
```

Send the same `conversation_id` to ask a follow-up. Streaming, plain text, message
splitting and errors are in the [API reference](docs/API.md).

Only this machine can reach the server by default. To open it up, set `BIND_ADDRESS`
and an `API_KEY`: it refuses to start on a wider address without a key. There are no usage limits:
anyone with the key spends your model credit.

## 🧰 Tech Stack

<table>
  <tr><td><b>API and agent</b></td><td>Python 3.14, FastAPI, LangChain, LangGraph, SQLite</td></tr>
  <tr><td><b>Rules server</b></td><td>Python 3.14, MCP, ChromaDB, pdfminer.six</td></tr>
  <tr><td><b>Scryfall server</b></td><td>Node.js 26, TypeScript 5.9, MCP, Vitest</td></tr>
  <tr><td><b>Web search</b></td><td>SearXNG, Brave Search API, trafilatura</td></tr>
  <tr><td><b>Running it</b></td><td>Docker Compose, GitHub Actions</td></tr>
</table>

## 📁 Project Structure

```text
setup.sh               # asks a few questions, writes .env
.env.example           # every setting, explained
docker-compose.yml     # the whole stack
docs/                  # API, chat apps, how it works, upgrading
scripts/               # terminal client, dependency locking, link check
server/
  app_api/             # HTTP API and test page
  llm_agent/           # agent, answer checks, classifier, web search
  core_config/         # settings, from environment variables
  rules_mcp/           # Comprehensive Rules server (self-contained)
  scryfall_mcp/        # card and rulings server (self-contained)
  searxng/             # web search settings
  scripts/             # ask_judge.py: checks real answers
  tests/               # API and agent tests
```

## 📚 Documentation

| Document | What's in it |
|---|---|
| [`docs/API.md`](docs/API.md) | Every endpoint, field, event and error |
| [`docs/CONNECT_A_CHAT_APP.md`](docs/CONNECT_A_CHAT_APP.md) | Complete Discord and Telegram examples |
| [`docs/DESCRIPTION.md`](docs/DESCRIPTION.md) | How it works, and troubleshooting |
| [`docs/UPGRADING.md`](docs/UPGRADING.md) | Moving from version 1 |
| [`server/README.md`](server/README.md) | Development and tests |
| [`server/STATUS.md`](server/STATUS.md) | What works, test results, known gaps |
| [`CLAUDE.md`](CLAUDE.md) | The rules that are easy to break, and why the code is the way it is |

## 🤝 Contributing

Start with [`server/README.md`](server/README.md). The two tool servers
import nothing from the rest of the repo, so each can be worked on alone.
[`.github/CODEOWNERS`](.github/CODEOWNERS) says who reviews.

## 📄 License

[GNU AGPL v3.0](LICENSE)

---

<p align="center">
  <a href="https://github.com/Delta-43/mtg-rules-agent/graphs/contributors">
    <img src="https://contrib.rocks/image?repo=Delta-43/mtg-rules-agent" alt="Contributors">
  </a>
</p>

<p align="center">
  <sub>Licensed under <a href="LICENSE">GNU AGPL v3.0</a>.</sub>
</p>
