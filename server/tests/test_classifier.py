"""llm_agent/classifier.py: the request it builds, how it reads the answer
with each model's calibrated thresholds, and that every failure leaves the
question to the agent."""

import asyncio
import json
from typing import Any

import httpx
import pytest

from llm_agent.classifier import (
    CLASSIFIER_MODELS,
    DEFAULT_CLASSIFIER_MODEL,
    QuestionClassifier,
    TurnPlan,
    card_name_candidates,
)

JEV = CLASSIFIER_MODELS["typesafe/jev-1.14"]
SPAN = CLASSIFIER_MODELS["respan/span-02"]


def test_candidates_drop_sentence_start_words() -> None:
    assert card_name_candidates("With Doubling Season out, are loyalty abilities doubled?") == [
        "Doubling Season"
    ]
    assert "Rest in Peace" in card_name_candidates("If Rest in Peace is out, does it trigger?")


def test_candidates_split_two_names_joined_by_and() -> None:
    found = card_name_candidates("If Blood Moon and Urborg are both out, what types?")
    assert "Blood Moon" in found and "Urborg" in found


def test_candidates_keep_bracketed_and_misspelled_names() -> None:
    assert card_name_candidates("Does [[sol ring]] work here?")[0] == "sol ring"
    found = card_name_candidates("If Superior Spiderman is cast as a Uldaros Theorix")
    assert found[:2] == ["Superior Spiderman", "Uldaros Theorix"]


def test_candidates_ignore_a_bare_sentence_start() -> None:
    assert card_name_candidates("What happens? I control two copies.") == []


def test_default_is_jev_with_zero_data_retention() -> None:
    body = QuestionClassifier.build_request("Does Giant Growth beat Turn to Frog?")
    assert DEFAULT_CLASSIFIER_MODEL == "typesafe/jev-1.14"
    assert body["model"] == "typesafe/jev-1.14"
    assert body["provider"] == {"zdr": True, "data_collection": "deny"}
    assert body["reasoning"] == {"mode": "off"}
    assert body["state"] == {"latest_message": "Does Giant Growth beat Turn to Frog?"}
    assert set(body["questions"]) == {"in_scope", "chapter"}
    assert "none" in body["questions"]["chapter"]["criteria"]


def test_span_never_allows_training() -> None:
    assert QuestionClassifier.build_request("q", SPAN)["provider"] == {"data_collection": "deny"}


def _answer(scope: float, chapter: dict[str, float]) -> dict[str, Any]:
    answers: dict[str, Any] = {
        "in_scope": {"type": "noul", "noul": scope},
        "chapter": {"type": "choice", "probabilities": chapter},
    }
    return {"answers": answers, "usage": {"input_tokens": 700, "cost": 0.000007}}


def test_parse_takes_the_top_chapter_only_when_likely_enough() -> None:
    parse = QuestionClassifier.parse_response
    assert parse(_answer(0.99, {"cr_613": 0.88, "none": 0.1}), "q", SPAN).chapter == "613"
    assert parse(_answer(0.99, {"cr_604": 0.49, "none": 0.3}), "q", SPAN).chapter is None
    assert parse(_answer(0.99, {"none": 0.9}), "q", SPAN).chapter is None
    # Jev's choices are flatter, so its bar is lower (calibrated separately).
    assert parse(_answer(0.99, {"cr_614": 0.34, "none": 0.21}), "q", JEV).chapter == "614"


def test_parse_carries_card_candidates_usage_and_model() -> None:
    plan = QuestionClassifier.parse_response(
        _answer(0.99, {"none": 1.0}), "What does Glissa Sunslayer do?", JEV
    )
    assert plan.cards == ["Glissa Sunslayer"]
    assert plan.model == "typesafe/jev-1.14"


def test_each_model_declines_below_its_own_threshold() -> None:
    parse = QuestionClassifier.parse_response
    # A bare "thanks!": Jev 0.16, span-02 0.33. Neither may decline it.
    assert not parse(_answer(0.16, {"none": 1.0}), "thanks!", JEV).declined
    assert not parse(_answer(0.33, {"none": 1.0}), "thanks!", SPAN).declined
    assert parse(_answer(0.04, {"none": 1.0}), "17 x 23?", JEV).declined
    assert parse(_answer(0.06, {"none": 1.0}), "17 x 23?", SPAN).declined
    assert not TurnPlan.unavailable().declined


def test_an_unknown_classifier_model_is_refused() -> None:
    with pytest.raises(ValueError):
        QuestionClassifier("key", model="respan/span-01")


def _classifier(handler: Any) -> QuestionClassifier:
    classifier = QuestionClassifier("key", url="https://decisions.test/")
    classifier._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return classifier


def test_plan_posts_the_request_and_reads_the_answer() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(200, json=_answer(0.004, {"none": 0.99}))

    plan = asyncio.run(_classifier(handler).plan("What's 17 times 23?"))
    assert seen["state"]["latest_message"] == "What's 17 times 23?"
    assert plan.declined


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(429, json={"error": "rate limited"}),
        httpx.Response(200, json={"unexpected": True}),
        httpx.Response(200, content=b"not json"),
    ],
)
def test_plan_fails_open(response: httpx.Response) -> None:
    plan = asyncio.run(_classifier(lambda _request: response).plan("Does trample work?"))
    assert plan == TurnPlan.unavailable()


def test_plan_fails_open_on_a_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    assert not asyncio.run(_classifier(handler).plan("Does trample work?")).available


_CARDS = [
    {"name": "Soul Warden", "oracle_text": "Whenever another creature enters, you gain 1 life."},
]


def test_triggers_together_passes_at_the_models_threshold() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={
            "answers": {"together": {"noul": 0.33}},
            "usage": {"input_tokens": 410, "cost": 0.00002},
        })

    decision = asyncio.run(_classifier(handler).triggers_together("Who gains first?", _CARDS))
    assert seen["state"] == {"question": "Who gains first?", "cards": _CARDS}
    assert seen["provider"] == {"zdr": True, "data_collection": "deny"}
    assert decision is not None and decision.passed


@pytest.mark.parametrize(
    "response",
    [httpx.Response(500, json={}), httpx.Response(200, json={"answers": {}})],
)
def test_triggers_together_fails_open(response: httpx.Response) -> None:
    classifier = _classifier(lambda _request: response)
    assert asyncio.run(classifier.triggers_together("q", _CARDS)) is None
