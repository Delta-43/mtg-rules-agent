"""scripts/ask_judge.py's pure parts: .env loading precedence, the tool-call
trace, and the answer checks. The agent run itself needs live MCP services
and a model, so it is exercised by running the script, not here.

Loaded from its file path (server/scripts/ is deliberately
not a package)."""

import importlib.util
import os
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, ToolMessage

_SPEC = importlib.util.spec_from_file_location(
    "ask_judge_under_test",
    Path(__file__).resolve().parent.parent / "scripts" / "ask_judge.py",
)
assert _SPEC is not None and _SPEC.loader is not None
ask_judge = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(ask_judge)


def _turn(answer: str, tool_calls: list[dict[str, Any]] | None = None, **extra: Any) -> dict:
    return {
        "answer": answer,
        "tool_calls": tool_calls or [],
        "sources": extra.get("sources", {"rules": []}),
        "error": extra.get("error", False),
    }


def test_load_env_file_keeps_exported_values_and_skips_blanks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = tmp_path / ".env"
    env.write_text('ASKJ_A=from-file\nASKJ_B=\nASKJ_C="quoted"\n# ASKJ_D=comment\n')
    monkeypatch.setenv("ASKJ_A", "exported")
    monkeypatch.delenv("ASKJ_B", raising=False)
    monkeypatch.delenv("ASKJ_C", raising=False)

    ask_judge.load_env_file(env)

    assert os.environ["ASKJ_A"] == "exported"
    assert "ASKJ_B" not in os.environ
    assert os.environ["ASKJ_C"] == "quoted"
    assert "ASKJ_D" not in os.environ
    monkeypatch.delenv("ASKJ_C")


def test_trace_turn_pairs_calls_with_results_and_marks_preseeded() -> None:
    messages = [
        AIMessage(
            content="",
            tool_calls=[{"name": "get_rules_chapter", "args": {"chapter": "613"},
                         "id": "framework-613-ab"}],
        ),
        ToolMessage(content=[{"type": "text", "text": "613.1 ..."}],
                    tool_call_id="framework-613-ab"),
        AIMessage(
            content="",
            tool_calls=[{"name": "get_card", "args": {"identifier": "Glissa Sunslayer"},
                         "id": "call-1"}],
        ),
        ToolMessage(content="# Glissa Sunslayer", tool_call_id="call-1"),
    ]

    calls = ask_judge.trace_turn(messages)

    assert [(c["name"], c["preseeded"], c["output"]) for c in calls] == [
        ("get_rules_chapter", True, "613.1 ..."),
        ("get_card", False, "# Glissa Sunslayer"),
    ]


def test_check_turn_passes_a_matching_answer() -> None:
    turn = _turn(
        "First strike and Deathtouch.",
        [{"name": "get_card", "args": {"identifier": "Glissa Sunslayer"}}],
        sources={"rules": ["702.19"]},
    )
    expect = {
        "answer_includes": ["first strike", "deathtouch"],
        "answer_excludes": ["sunseeker"],
        "tools": [{"name": "get_card", "args": {"identifier": "sunslayer"}}],
        "cites_rules": ["702.19"],
    }

    assert ask_judge.check_turn(turn, expect) == []


def test_check_turn_reports_each_failure() -> None:
    turn = _turn(
        "Glissa Sunseeker has first strike.",
        [{"name": "get_card", "args": {"identifier": "Glissa Sunseeker"}}],
    )
    expect = {
        "answer_includes": ["deathtouch"],
        "answer_excludes": ["sunseeker"],
        "tools": [{"name": "get_card", "args": {"identifier": "sunslayer"}}],
        "cites_rules": ["702.2"],
    }

    failures = ask_judge.check_turn(turn, expect)

    assert len(failures) == 4
    assert any("missing /deathtouch/" in f for f in failures)
    assert any("contains /sunseeker/" in f for f in failures)
    assert any("no get_card call" in f for f in failures)
    assert any("702.2" in f for f in failures)


def test_check_turn_fails_a_canned_error_answer() -> None:
    failures = ask_judge.check_turn(_turn("I ran into an error...", error=True), {})
    assert failures == ["agent run failed (canned error answer)"]


def test_load_cases_reads_the_repo_cases_file() -> None:
    path = Path(__file__).resolve().parents[2] / "docs" / "testing" / "answer_checks.yml"
    cases = ask_judge.load_cases(path)
    assert cases and all(c["name"] and c["questions"] for c in cases)


def test_parse_args_requires_a_question_or_cases() -> None:
    with pytest.raises(SystemExit):
        ask_judge.parse_args([])
