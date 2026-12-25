"""The classifier on an ordinary chat model: what it sends, what it accepts,
and that anything odd means "answer without it", never a wrong refusal."""

import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from llm_agent.classifier import ChatClassifier, QuestionClassifier, build_classifier

LOCAL = "http://localhost:11434/v1"


def _classifier(handler: Callable[[httpx.Request], httpx.Response], url: str = LOCAL) -> Any:
    return ChatClassifier(url, "", "small", 5, transport=httpx.MockTransport(handler))


def _says(text: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


def test_the_model_name_picks_the_kind() -> None:
    router = "https://openrouter.ai/api/v1"
    assert isinstance(build_classifier(LOCAL, "", "qwen3:4b", 5), ChatClassifier)
    assert isinstance(build_classifier(router, "k", "some/chat-model", 5), ChatClassifier)
    assert isinstance(build_classifier(router, "k", "typesafe/jev-1.14", 5), QuestionClassifier)
    with pytest.raises(ValueError, match="OpenRouter"):
        build_classifier(LOCAL, "", "typesafe/jev-1.14", 5)


def test_a_plan_from_a_chat_model() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == LOCAL + "/chat/completions"
        sent.append(json.loads(request.content))
        return _says('{"in_scope": true, "chapter": "cr_613"}')

    plan = asyncio.run(_classifier(handler).plan("Does Blood Moon affect Dryad Arbor?"))
    assert plan.available and not plan.declined and plan.chapter == "613"
    assert "Blood Moon" in plan.cards
    assert sent[0]["model"] == "small" and sent[0]["response_format"]["type"] == "json_schema"


def test_off_topic_is_declined_and_thinking_text_is_skipped() -> None:
    reply = '<think>{"in_scope": maybe}</think>\n```json\n{"in_scope": false, "chapter": "none"}\n```'
    plan = asyncio.run(_classifier(lambda _r: _says(reply)).plan("17 x 23?"))
    assert plan.declined and plan.chapter is None


def test_a_server_that_refuses_the_extras_is_asked_again_without_them() -> None:
    schemas: list[bool] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent = json.loads(request.content)
        schemas.append("response_format" in sent)
        assert (sent.get("reasoning_effort") == "none") == schemas[-1]
        return httpx.Response(400) if schemas[-1] else _says('{"in_scope": true, "chapter": "none"}')

    async def twice() -> None:
        classifier = _classifier(handler)
        assert (await classifier.plan("a")).available and (await classifier.plan("b")).available

    asyncio.run(twice())
    assert schemas == [True, False, False]


@pytest.mark.parametrize("response", [
    _says("No idea."), _says('{"in_scope": "no"}'), _says('{"chapter": "none"}'), _says("{broken}"),
    httpx.Response(500), httpx.Response(200, json={"choices": []}), httpx.Response(200, text="hi"),
])
def test_anything_odd_fails_open(response: httpx.Response) -> None:
    classifier = _classifier(lambda _r: response)
    plan = asyncio.run(classifier.plan("q"))
    assert not plan.available and not plan.declined
    assert asyncio.run(classifier.triggers_together("q", [])) is None


def test_triggers_together() -> None:
    decision = asyncio.run(
        _classifier(lambda _r: _says('{"together": true}')).triggers_together("q", [{"name": "A"}])
    )
    assert decision is not None and decision.passed
