<h1 align="center">
  <img src="assets/MTG-Azor-Icon.png" height="90" alt="MTG Azor icon">
  <img src="assets/MTG-Azor-Logo.png" height="90" alt="MTG Azor">
</h1>

<p align="center">
  <i>An AI Magic: The Gathering rules judge — grounded, cited, and never guessing.</i>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-AGPL%203.0-blue.svg" alt="License"></a>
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
  <img src="https://img.shields.io/badge/TypeScript-5.8-3178C6?logo=typescript&logoColor=white" alt="TypeScript 5.8">
  <img src="https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white" alt="Docker Compose">
</p>

<p align="center">
  <a href="#-what-it-does">What it does</a> •
  <a href="#-quick-start">Quick Start</a> •
  <a href="#-choose-your-models">Models</a> •
  <a href="#-use-it">Use it</a> •
  <a href="#-architecture">Architecture</a> •
  <a href="#-documentation">Documentation</a>
</p>

A rules judge you host yourself, for you and your friends. It is a server only:
use the small test page, the command line, or
[connect a chat app](docs/CONNECT_A_CHAT_APP.md) such as Discord or Telegram.

## ✨ What it does

- Answers from the current **Comprehensive Rules**, which it downloads, indexes and keeps up to date.
- Reads **card text and official rulings** live from Scryfall.
- **Checks every rule number** in an answer against the rules, and marks any it can't confirm.
- Remembers the last few questions of each conversation.
- Runs on **any OpenAI-compatible model**, local or hosted.
- Optional: **web search**, and a small **classifier** model that turns away off-topic questions.

Answers are only as good as the model you choose. Check anything that matters with a judge.

## 🚀 Quick Start

You need [Docker](https://docs.docker.com/get-docker/) with Compose, and a model (see below).

```bash
git clone https://github.com/Delta-43/mtg-rules-agent.git
cd mtg-rules-agent
./setup.sh                      # asks a few questions, writes .env
docker compose up -d --build
```

The first start downloads and indexes the rules, which takes a few minutes. Then
open <http://localhost:8000>, or run `./scripts/chat_cli.py` (it needs Python and `requests`).

**`.env` is the only settings file.** Run `./setup.sh` again or edit it by hand
([`.env.example`](.env.example) explains every setting), then `docker compose up -d`.

## 🧠 Choose your models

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
and an `API_KEY`; it refuses to start with one and not the other. There are no usage limits:
anyone with the key spends your model credit.

## 🏗 Architecture

```text
your client ──> mtg-judge (FastAPI + LangChain agent) ──> your models
                   ├── rules-mcp      Comprehensive Rules: search, exact lookup
                   ├── scryfall-mcp   cards, rulings
                   └── searxng        web search (optional)
```

More in [`docs/DESCRIPTION.md`](docs/DESCRIPTION.md).

## 📚 Documentation

| Document | What's in it |
|---|---|
| [`docs/API.md`](docs/API.md) | Every endpoint, field, event and error |
| [`docs/CONNECT_A_CHAT_APP.md`](docs/CONNECT_A_CHAT_APP.md) | Discord and Telegram examples |
| [`docs/DESCRIPTION.md`](docs/DESCRIPTION.md) | How it works, and troubleshooting |
| [`docs/UPGRADING.md`](docs/UPGRADING.md) | Moving from version 1 |
| [`server/README.md`](server/README.md) | Development and tests |
| [`server/STATUS.md`](server/STATUS.md) | What works, and what's left |

## 🤝 Contributing

Start with [`server/README.md`](server/README.md). [`CLAUDE.md`](CLAUDE.md) holds the
reasons behind the less obvious code.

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
