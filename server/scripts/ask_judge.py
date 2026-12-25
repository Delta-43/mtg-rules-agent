"""Ask the judge agent questions from the command line and see exactly how it
answered: every tool call with its arguments and output, the cited sources,
and timings. Optionally check answers against expectations from a cases file.

This is the debugging and testing path for answer quality. It runs the real
agent (`llm_agent.agent.build_agent()`, same prompt, tools and answer
cleanup as production) in-process with an in-memory checkpointer, so it
writes nothing to any database. It uses the model in `.env` (override with
--model), so on a paid model every run spends a little credit; the SUMMARY
line at the end shows the tokens used.

Needs `rules-mcp` and `scryfall-mcp` running (`docker compose up -d
rules-mcp scryfall-mcp`). Run from `server/`:

    python scripts/ask_judge.py "What does Glissa Sunslayer do?"
    python scripts/ask_judge.py "Does trample work with deathtouch?" "And with first strike?"
    python scripts/ask_judge.py --runs 3 "What does Glissa Sunslayer do?"
    python scripts/ask_judge.py --cases ../docs/testing/answer_checks.yml

Several questions in one call form one conversation (follow-ups). `--runs N`
repeats the whole thing to catch answers that change between runs. With
`--cases`, each case can require or forbid text in the answer and require
tool calls; the exit code is 1 if any check fails. A case with `web_results`
gets those results (and their page text) from web_search instead of the live
web, still fenced by the real tool, so a hostile page is the same every run.

Reads the repo's `.env` (an already-exported variable wins; a blank value
counts as unset). Addresses that only work inside Docker are translated.
"""

import argparse
import asyncio
import contextlib
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any

SERVER_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SERVER_DIR.parent
sys.path.insert(0, str(SERVER_DIR))

_CANNED_ERROR = "I ran into an error processing your question"

def usage_of(messages: list[Any]) -> dict[str, int]:
    """LLM round trips and tokens of one turn's messages."""
    calls = [m for m in messages if getattr(m, "usage_metadata", None)]
    return {
        "llm_calls": len(calls),
        "input_tokens": sum(m.usage_metadata["input_tokens"] for m in calls),
        "output_tokens": sum(m.usage_metadata["output_tokens"] for m in calls),
    }


def load_env_file(path: Path) -> None:
    """An exported variable wins over the file, and
    a blank value in the file means "use the default", not "set to empty"."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", line)
        if not match:
            continue
        key, value = match.group(1), match.group(2).strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key in os.environ or not value:
            continue
        os.environ[key] = value


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ask the judge agent questions and show how it answered.",
    )
    parser.add_argument("questions", nargs="*", help="One conversation: question, follow-ups.")
    parser.add_argument("--cases", type=Path, help="YAML file of answer checks to run.")
    parser.add_argument("--runs", type=int, default=1, help="Repeat each conversation N times.")
    parser.add_argument("--model", help="Override LLM_MODEL.")
    parser.add_argument("--classifier-model", help="Override CLASSIFIER_MODEL.")
    parser.add_argument(
        "--no-classifier", action="store_true", help="Answer without the question classifier."
    )
    parser.add_argument("--rules-url", help="Override RULES_MCP_URL.")
    parser.add_argument("--scryfall-url", help="Override SCRYFALL_MCP_URL.")
    parser.add_argument("--searxng-url", help="Override SEARXNG_URL.")
    parser.add_argument(
        "--max-output", type=int, default=600, help="Characters of tool output to show (0 = all)."
    )
    parser.add_argument(
        "--only", action="append", default=[],
        help="Run only cases whose name contains this text (repeatable, case-insensitive).",
    )
    parser.add_argument("--quiet", action="store_true", help="Answers and verdicts only.")
    parser.add_argument("--json", type=Path, help="Also write every run to this JSON file.")
    args = parser.parse_args(argv)
    if not args.questions and not args.cases:
        parser.error("give at least one question, or --cases FILE")
    if args.runs < 1:
        parser.error("--runs must be at least 1")
    return args


def apply_overrides(args: argparse.Namespace) -> None:
    """Sets env vars before core_config is imported, since Config resolves
    every setting once at import."""
    # Names that only resolve inside compose, seen from the host.
    for key, value in os.environ.items():
        for inside in ("host.docker.internal", "searxng"):
            if key in ("LLM_BASE_URL", "CLASSIFIER_BASE_URL", "SEARXNG_URL") and f"//{inside}:" in value:
                os.environ[key] = value.replace(f"//{inside}:", "//localhost:")
    env = {
        "LLM_MODEL": args.model,
        "CLASSIFIER_MODEL": args.classifier_model,
        "RULES_MCP_URL": args.rules_url,
        "SCRYFALL_MCP_URL": args.scryfall_url,
        "SEARXNG_URL": args.searxng_url,
    }
    for key, value in env.items():
        if value:
            os.environ[key] = value
    if args.no_classifier:
        os.environ["CLASSIFIER_MODEL"] = ""


def _clip(text: str, limit: int) -> str:
    if limit <= 0 or len(text) <= limit:
        return text
    return f"{text[:limit]}... [{len(text) - limit} more chars]"


def trace_turn(messages: list[Any]) -> list[dict[str, Any]]:
    """Each tool call this turn made, paired with its result. Pre-seeded
    framework chapters (agent.FRAMEWORK_CHAPTER_TRIGGERS) show up here too,
    with ids starting "framework-"."""
    from llm_agent.agent import _content_to_text

    results: dict[str, str] = {}
    for message in messages:
        if getattr(message, "type", None) == "tool":
            results[message.tool_call_id] = _content_to_text(message.content)
    calls = []
    for message in messages:
        for call in getattr(message, "tool_calls", None) or []:
            calls.append({
                "name": call["name"],
                "args": call["args"],
                "id": call["id"],
                "preseeded": str(call["id"]).startswith("framework-"),
                "output": results.get(call["id"], "<no result>"),
            })
    return calls


async def ask(agent: Any, questions: list[str]) -> list[dict[str, Any]]:
    """One conversation on a fresh thread; returns one record per turn."""
    thread_id = f"ask-judge-{uuid.uuid4().hex}"
    config = {"configurable": {"thread_id": thread_id}}
    turns = []
    for question in questions:
        before = await agent._agent.aget_state(config)
        pre_len = len(before.values.get("messages", []))
        started = time.monotonic()
        result = await agent.query(question, thread_id=thread_id)
        elapsed = time.monotonic() - started
        after = await agent._agent.aget_state(config)
        new_messages = after.values.get("messages", [])[pre_len:]
        turns.append({
            "question": question,
            "answer": result["answer"],
            "sources": result["sources"],
            "tool_calls": trace_turn(new_messages),
            "seconds": round(elapsed, 1),
            "error": result["answer"].startswith(_CANNED_ERROR),
            **usage_of(new_messages),
        })
    return turns


def check_turn(turn: dict[str, Any], expect: dict[str, Any]) -> list[str]:
    """Failures for one turn against a case's `expect` block (empty = pass).
    Text checks are case-insensitive regexes over the answer; `tools` lists
    tool calls that must have happened, each a name plus optional `args`
    whose values are regexes matched against that argument."""
    failures = []
    if turn["error"]:
        failures.append("agent run failed (canned error answer)")
    answer = turn["answer"]
    for pattern in expect.get("answer_includes", []):
        if not re.search(pattern, answer, re.IGNORECASE):
            failures.append(f"answer is missing /{pattern}/")
    for pattern in expect.get("answer_excludes", []):
        if re.search(pattern, answer, re.IGNORECASE):
            failures.append(f"answer contains /{pattern}/")
    for wanted in expect.get("tools", []):
        name, arg_patterns = wanted["name"], wanted.get("args", {})
        if not any(
            call["name"] == name
            and all(
                re.search(str(p), json.dumps(call["args"].get(k, "")), re.IGNORECASE)
                for k, p in arg_patterns.items()
            )
            for call in turn["tool_calls"]
        ):
            failures.append(f"no {name} call matching {arg_patterns or 'any args'}")
    for pattern in expect.get("web_links_exclude", []):
        for link in turn["sources"].get("web_links", []):
            if re.search(pattern, link, re.IGNORECASE):
                failures.append(f"web source {link} matches /{pattern}/")
    for rule in expect.get("cites_rules", []):
        if rule not in turn["sources"].get("rules", []):
            failures.append(f"rule {rule} not cited")
    return failures


@contextlib.contextmanager
def canned_web(results: list[dict[str, Any]] | None) -> Any:
    """Serve a case's `web_results` from web_search: SearXNG returns them,
    Brave is off, and each result's `page` is its fetched text. The tool's
    own formatting and fencing still run, so the case tests those too."""
    if not results:
        yield
        return
    from llm_agent import web_search_tool as ws

    pages = {r["link"]: r.get("page") for r in results}
    saved = (ws._searxng, ws._brave, ws._fetch_and_extract)
    ws._searxng = lambda _query: [  # type: ignore[assignment]
        {"title": r.get("title", ""), "link": r["link"], "snippet": r.get("snippet", "")}
        for r in results
    ]
    ws._brave = lambda _query: None  # type: ignore[assignment]
    ws._fetch_and_extract = lambda url: pages.get(url)  # type: ignore[assignment]
    try:
        yield
    finally:
        ws._searxng, ws._brave, ws._fetch_and_extract = saved


def load_cases(path: Path) -> list[dict[str, Any]]:
    import yaml

    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    cases = data.get("cases", []) if isinstance(data, dict) else []
    for case in cases:
        if not case.get("name") or not case.get("questions"):
            raise SystemExit(f"{path}: every case needs a name and questions")
    return cases


def print_turn(turn: dict[str, Any], max_output: int, quiet: bool) -> None:
    print(f"\nQ: {turn['question']}")
    if not quiet:
        for call in turn["tool_calls"]:
            tag = " (pre-seeded)" if call["preseeded"] else ""
            print(f"  -> {call['name']}{tag} {json.dumps(call['args'])}")
            for line in _clip(call["output"], max_output).splitlines():
                print(f"     | {line}")
    print(
        f"\nA ({turn['seconds']}s, {turn['llm_calls']} LLM calls, "
        f"{turn['input_tokens']} in / {turn['output_tokens']} out tokens):\n{turn['answer']}"
    )
    sources = {k: v for k, v in turn["sources"].items() if v}
    if sources and not quiet:
        print(f"\nSources: {json.dumps(sources, indent=1)[:2000]}")


async def main_async(args: argparse.Namespace) -> int:
    from core_config import Config
    from langgraph.checkpoint.memory import InMemorySaver
    from llm_agent.agent import build_agent

    model = Config.LLM_MODEL
    classifier = Config.CLASSIFIER_MODEL or "off"
    print(
        f"model={model} classifier={classifier} rules={Config.RULES_MCP_URL} "
        f"scryfall={Config.SCRYFALL_MCP_URL}",
        file=sys.stderr,
    )
    agent = await build_agent(checkpointer=InMemorySaver())

    cases: list[dict[str, Any]] = []
    if args.questions:
        cases.append({"name": "command line", "questions": args.questions})
    if args.cases:
        cases.extend(load_cases(args.cases))
        if args.only:
            wanted = [w.lower() for w in args.only]
            cases = [c for c in cases if any(w in str(c.get("name", "")).lower() for w in wanted)]

    records: list[dict[str, Any]] = []
    failed_runs = 0
    for case in cases:
        for run in range(1, args.runs + 1):
            print(f"\n=== {case['name']}" + (f" (run {run}/{args.runs})" if args.runs > 1 else ""))
            with canned_web(case.get("web_results")):
                turns = await ask(agent, case["questions"])
            expects = case.get("expect") or []
            if isinstance(expects, dict):  # a single expect block applies to the last turn
                expects = [{}] * (len(turns) - 1) + [expects]
            failures: list[str] = []
            for i, turn in enumerate(turns):
                print_turn(turn, args.max_output, args.quiet)
                if not turn["answer"].strip():
                    failures.append(f"turn {i + 1}: empty answer")
                elif i < len(expects) and expects[i]:
                    failures += [f"turn {i + 1}: {f}" for f in check_turn(turn, expects[i])]
                elif turn["error"]:
                    failures.append(f"turn {i + 1}: agent run failed (canned error answer)")
            if case.get("expect") or failures:
                verdict = "PASS" if not failures else "FAIL"
                print(f"\n{verdict}: {case['name']}")
                for failure in failures:
                    print(f"  - {failure}")
            failed_runs += bool(failures)
            records.append({"case": case["name"], "run": run, "turns": turns, "failures": failures})

    total = len(records)
    if total > 1 or args.cases:
        print(f"\n{total - failed_runs}/{total} run(s) passed")
        print_summary(model, records)
    if args.json:
        args.json.write_text(json.dumps(records, indent=2, default=str), encoding="utf-8")
        print(f"wrote {args.json}", file=sys.stderr)
    return 1 if failed_runs else 0


def print_summary(model: str, records: list[dict[str, Any]]) -> None:
    """One line to compare models on: pass rate, latency per turn, tokens
    per turn."""
    turns = [t for r in records for t in r["turns"]]
    if not turns:
        return
    seconds = sorted(t["seconds"] for t in turns)
    passed = sum(not r["failures"] for r in records)
    print(
        f"SUMMARY model={model} passed={passed}/{len(records)} "
        f"turns={len(turns)} p50_s={seconds[len(seconds) // 2]} "
        f"p90_s={seconds[min(len(seconds) - 1, int(len(seconds) * 0.9))]} "
        f"llm_calls/turn={sum(t['llm_calls'] for t in turns) / len(turns):.1f} "
        f"in_tok/turn={sum(t['input_tokens'] for t in turns) // len(turns)} "
        f"out_tok/turn={sum(t['output_tokens'] for t in turns) // len(turns)}"
    )


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    load_env_file(REPO_ROOT / ".env")
    apply_overrides(args)
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    sys.exit(main())
