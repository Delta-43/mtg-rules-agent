# How it works

## One question, start to finish

1. **Classifier** (optional). One quick call decides whether the question is about Magic
   and which rules chapter matters most. Off-topic questions get a fixed reply. If the
   call fails, the question is answered as if there were no classifier.
2. **Loading.** Before the chat model runs, the server looks up what the question clearly
   needs: a rules search, the rules behind any keyword it names, the cards it names with their
   rulings, and whole rules chapters for topics such as layers or replacement effects.
3. **Agent.** The chat model reads that, and calls more tools if it needs to.
4. **Checks.** Every rule number in the answer is looked up exactly; one that can't be found is
   marked `(unverified)`. Links that no search returned are removed. Repetition, LaTeX and
   self-corrections are cleaned up.

## Services

| Service | Port | Role |
|---|---|---|
| `mtg-judge` | 8000 | API and agent |
| `rules-mcp` | 8100 | Downloads, parses, indexes and searches the Comprehensive Rules |
| `scryfall-mcp` | 3000 | Cards and rulings from Scryfall |
| `searxng` | 8080 | Web search, only with `COMPOSE_PROFILES=search` |

All ports are on `127.0.0.1`; only `mtg-judge` can be opened up, with `BIND_ADDRESS`.
Data lives in `data/`: the rules and their index, which can be rebuilt, and conversations, which can't.

## Where your questions go

To your chat model's server, and to the embedding and classifier servers if you use others.
Card names go to Scryfall. With web search on, search terms go to search engines, and pages
that look useful are fetched; their text is treated as untrusted.

## Troubleshooting

| Problem | Try |
|---|---|
| `mtg-judge` doesn't start | It waits for the rules index. Follow it with `docker compose logs -f rules-mcp` |
| Connection refused to Ollama | It must listen on `0.0.0.0`, and the address must be `host.docker.internal`, not `localhost`. Check the firewall |
| Answers ignore the rules, or lose the question | The context is too small. Ollama: `OLLAMA_CONTEXT_LENGTH=16384` or more |
| `answer_failed` after a long wait | Raise `LLM_TIMEOUT_SECONDS` and `TURN_DEADLINE_SECONDS`, or use a faster model |
| OpenRouter 404 about data policy | No host for that model keeps no data: choose another, or set `OPENROUTER_ZERO_RETENTION=false` |
| Good questions are turned away | The classifier model is too weak. Use another, or leave `CLASSIFIER_MODEL` blank |
| A port is taken | Set `PORT`, `RULES_MCP_PORT`, `SCRYFALL_MCP_PORT` or `SEARXNG_PORT` |
