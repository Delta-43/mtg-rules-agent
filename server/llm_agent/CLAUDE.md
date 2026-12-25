# The agent, its citations and its models

Why the judge agent works the way it does, and what breaks easily. The project's map, commands and shared rules are in [`../../CLAUDE.md`](../../CLAUDE.md).

## The agent and its citations

- **Citations are verified, not just requested.** The prompt tells the model to cite only
  rules it just looked up; that isn't reliable alone. After the answer,
  `_check_rule_citations()` confirms every rule number the prose names against the rules
  text (this turn's tool results, else `get_rule_by_id`), **including the subrule letter**
  (`702.11z` once passed as `702.11`), marks each unconfirmed number ` (unverified)` in the
  answer itself, and sets `sources["rules"]` to the confirmed rules the prose names
  (`search_rules` returns k=5 chunks, most unrelated). **Verify with `get_rule_by_id` (an
  exact metadata lookup), never `search_rules`**: semantic search for the literal `"502.3"`
  surfaces 502.1, 502.2 and 502.4 first. `sources["rules_effective"]` carries the edition, and
  `sources["rule_texts"]` each confirmed rule's whole text (rules-mcp's `get_rule_text`, from the
  parsed JSON, not the overlapping index chunks) so a client can show it with no second request.
- **Links come only from results.** `web_search` marks each result's own line
  (`[web result] title (url)`) and ends with a reminder to link pages used.
  `_check_web_citations()` unlinks any link no tool result supplied (a URL inside a fetched
  page is content, not a result), and `sources["web_links"]` is only the results the answer
  links or names by site or title: listing every result once showed Xbox pages and home
  pages beside an answer that said the web had nothing relevant.
- **Fetched pages are untrusted and fenced.** Page text and snippets sit between
  `FENCE_OPEN`/`FENCE_CLOSE` markers, cut to `_MAX_PAGE_CHARS`, with `<<<`/`>>>` and
  `[web result]` defused so a page can't close the fence or forge a result line. **Fetches
  reach public addresses only**: each hop's name is resolved and checked (redirects are
  followed by hand, at most 3), and `_PublicOnly` checks the socket's peer at connect time,
  before a byte is sent, which also stops DNS rebinding (a peer check after the response
  failed: servers that close the connection leave no socket). Default ports only, text types
  only, at most `_MAX_PAGE_BYTES` read. The `Injected web page` answer check feeds a hostile
  page through `web_results` (canned results in `ask_judge.py`).
- **A failed turn is undone.** `_undo_turn()` removes its messages: a tool call left without its
  result makes model APIs refuse every later question in that conversation, and a chat app keeps
  one id for months. `_expired_history()` trims to the last `HISTORY_TURNS` questions for the same reason.
- **Prompt-only compliance is not trusted; each misbehaviour has a deterministic backstop**
  in `agent.py`, because every one was seen live: `_strip_model_citation_block()` removes a
  model-written trailing `Citations:`/`Rulings:` block (the app renders its own);
  `_delatex()` and the heading-to-bold substitution fix LaTeX and `###` headings;
  `_truncate_repetition()` cuts a run of 12+ repeated characters 3+ times; and
  `_truncate_self_correction()` keeps only text after the last paragraph that *opens* with
  "Wait," / "Actually," or a "Correction:" heading (deliberately not a substring match:
  both words are common in legitimate rules prose). The stream sends tokens before these can
  run, so `stream_tokens()` follows with a `replace` event when cleaning changed the answer. A scope section at the top of
  `JUDGE_SYSTEM_PROMPT` makes the agent decline non-Magic questions.
- **Abstract framework rules are pre-seeded, not searched for.** Some governing rules have no
  card or keyword vocabulary (Doubling Season on a planeswalker turns on 122.6, which ranked
  974th of 1,172 by embedding similarity), so answers flipped between runs.
  `FRAMEWORK_CHAPTER_TRIGGERS` maps keywords (single words, or tuples that must *all* appear) to
  ten CR chapters (122, 614, 615, 616, 613, 704, 604, 605, 117, 101); on a match the whole chapter is
  injected as a completed `get_rules_chapter` call before the model reasons. Deterministic, no
  extra LLM calls. An LLM "is this enough context?" verifier was tried and rejected (slow and unreliable).
  Grow the map from real misses, not guesses. "Counter" the verb (`_COUNTER_VERB`) doesn't load 122.
  Two prompt rules stop hopeless searching: missed triggers, takebacks and penalties are tournament
  policy, which no rules tool holds (one web search), and after two fruitless rounds the agent says
  which part it found no rule for.
- **An optional classifier runs before the agent** (`classifier.py`, on when `CLASSIFIER_MODEL` is set).
  It judges scope (off-topic gets `OFF_TOPIC_ANSWER`, with no agent run) and picks at most one
  framework chapter. `build_classifier()` chooses by model name: `ChatClassifier` asks any chat model for
  JSON; `QuestionClassifier` uses OpenRouter's Decisions API, where each model has its own calibrated
  thresholds (`CLASSIFIER_MODELS`), because probabilities aren't comparable across models. Neither is
  asked about card names, since models don't know recent cards: capitalised phrases go straight to
  Scryfall, and `card_names.py` finds names typed in lowercase in Scryfall's name list (two or more real
  words only, because "The End" and "Sacrifice" are cards too). A message that names a card from that
  list is never declined: Gemma refused "What does The One Ring do?" whatever the prompt said.
- **Lookups the question clearly needs are pre-loaded**, with or without a classifier:
  `_build_initial_messages()` seeds `search_rules(question)`, `get_rule_by_id` for the
  exact rules the question's **Glossary terms** cite (rules-mcp's `match_rule_terms`: keyword
  abilities and actions first, rule-level refs only, at most `_MAX_TERM_RULES`; a glossary term
  is never looked up as a card), and `get_card` + `get_card_rulings` for each card **Scryfall confirms** (`_card_matches()`: a fuzzy lookup of
  "Glissa" returns some other Glissa). **Trigger rules come from the cards' text**: a reflexive
  trigger ("When you do") pre-loads 603.12 with no model call; two or more triggered abilities ask
  the classifier a second, follow-up question (`triggers_together()`, 0.3 s, fetched alongside
  603.3 and dropped on a no). Each comes with a note quoting the abilities and saying why it was
  loaded: without the note the model had 603.12 in front of it and still misread the card.
  The classifier **fails open** on purpose, unlike the rule below: an error or an odd reply means the
  question is answered without it. The Scryfall server exposes only the 3 tools a judge needs: every
  tool schema rides on every LLM call.
- **`query()` and `stream_tokens()` extract sources from `messages[pre_len:]`** (this turn
  only). Using the whole checkpointed history leaks earlier turns' citations into the
  current answer.
- **A turn is bounded.** `_MAX_AGENT_STEPS` caps LangGraph steps (`create_agent` defaults to
  9,999), each model request has a timeout, and `TURN_DEADLINE_SECONDS` caps the whole turn
  (pre-loads included); past it the answer fails. The stream applies the deadline per step with
  `wait_for`, never an `asyncio.timeout()` held across its yields (that would cancel the consumer).
- **A failing chat model falls back** to `LLM_FALLBACK_MODEL` (`ModelFallbackMiddleware`, same server). With a fallback set the primary gets no
  retries of its own, so a hung primary can't use the deadline up alone. A fallback that takes over
  mid-stream is fixed by a `replace`: the stream's final text comes from the saved state, not the
  streamed tokens.
- **Fail loudly.** `query()` once caught a connection error and returned a canned `200`, hiding an outage. Catch only what you can recover from or must alert on;
  prefer a narrow guard over a
  broad `try/except`.

## Models

- **Any OpenAI-compatible server.** `build_chat_model()` returns `ChatOpenAI` for `LLM_BASE_URL`. No key
  is needed for a local server. Only OpenRouter gets provider routing: zero data retention, on unless
  `OPENROUTER_ZERO_RETENTION=false`. A model with no such host fails with a 404 naming the data policy.
- **Servers differ in small ways.** Local ones know `max_tokens`, OpenAI wants
  `max_completion_tokens`; some refuse JSON schemas, so `ChatClassifier` asks again without one.
- Compare models with `ask_judge.py --cases ... --model <id>` and its `SUMMARY` line.
- **CI uses keyless stand-ins**: `LLM_MODEL=test/scripted` (`test_models.py`: calls `search_rules`
  and quotes the rule it gets) and `EMBEDDING_MODEL=test/hash`. They prove wiring, not quality.
