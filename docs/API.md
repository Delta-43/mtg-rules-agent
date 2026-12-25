# API

JSON over HTTP, on port 8000. If `API_KEY` is set, send it as the `X-API-Key` header.
Interactive docs are at `/docs`.

## `POST /chat`

| Field | Default | Meaning |
|---|---|---|
| `query` | required | The question, up to 2,000 characters |
| `conversation_id` | a new one | 1 to 128 of `A-Z a-z 0-9 . _ : -`. The same id continues the conversation |
| `format` | `markdown` | `plain` removes the Markdown |
| `max_length` | off | Also return the answer as `parts`, each at most this long (200 to 100,000) |

```json
{
  "answer": "During the untap step, ... (502.3)",
  "sources": {
    "rules": ["502.3"],
    "rule_texts": {"502.3": "..."},
    "rules_effective": "...",
    "rulings": ["Doubling Season"],
    "web_links": []
  },
  "conversation_id": "me",
  "parts": ["..."]
}
```

`sources.rules` holds only rules the answer names and the server confirmed. A number it
couldn't confirm is marked `(unverified)` in the answer. New fields may be added; ignore
ones you don't know.

Questions in one conversation are answered one at a time. The model sees the last
`HISTORY_TURNS` (5) questions. A question that fails is forgotten, so it can be sent again.

## `POST /chat/stream`

The same request, answered as server-sent events:

| Event | Data | What to do |
|---|---|---|
| `token` | `{"text"}` | Add it to the answer |
| `replace` | `{"text"}` | Show this in place of everything so far (a check changed the answer) |
| `sources` | as above | |
| `done` | `{"conversation_id"}`, and `parts` if asked for | Finished |
| `error` | `{"code", "message"}` | Stopped; nothing follows |

With `format: "plain"` the tokens are still Markdown; the final `replace` is plain.

## `DELETE /conversations/{conversation_id}`

Forgets a conversation ("start over"). Returns 204, for an unknown id too.
Conversations are otherwise kept until you delete them.

## `GET /health`

`ready` is true once questions can be answered. `mcp_servers` shows the two tool servers.
It needs no key.

## Errors

`{"code": "...", "detail": "..."}`. Match on `code`; the text can change.

| Status | `code` | Meaning |
|---|---|---|
| 400 | `empty_query` | |
| 401 | `unauthorized` | Missing or wrong `X-API-Key` |
| 422 | `invalid_request` | `detail` names the field |
| 502 | `answer_failed` | The model failed or ran out of time (`TURN_DEADLINE_SECONDS`, 300). Safe to retry |
| 503 | `not_ready` | Still starting |

Set your client's timeout a little above `TURN_DEADLINE_SECONDS`.
