"""The contract chat apps build on: fields, codes, ids, formats, and access."""

import asyncio
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_api import main
from app_api.text_format import split_text, to_plain
from core_config import Config

SOURCES = {
    "rules": ["702.19"], "rulings": [], "web_links": [], "images": [], "citations": [],
    "rules_effective": "2026-08-07",
}


class FakeJudge:
    def __init__(self) -> None:
        self.answer = "**Trample** (702.19) lets you assign the rest."
        self.failed = False
        self.forgotten: list[str] = []
        self.running = self.most_at_once = 0

    async def query(self, query: str, thread_id: str) -> dict[str, Any]:
        self.running += 1
        self.most_at_once = max(self.most_at_once, self.running)
        await asyncio.sleep(0.01)
        self.running -= 1
        result: dict[str, Any] = {"answer": self.answer, "sources": SOURCES}
        return {**result, "failed": True} if self.failed else result

    async def stream_tokens(self, query: str, thread_id: str) -> Any:
        yield "token", "### Tram"
        if self.failed:
            yield "error", "Sorry."
            return
        yield "replace", self.answer
        yield "sources", SOURCES

    async def forget_thread(self, thread_id: str) -> None:
        self.forgotten.append(thread_id)


@pytest.fixture
def judge(monkeypatch: pytest.MonkeyPatch) -> FakeJudge:
    fake = FakeJudge()
    monkeypatch.setattr(main, "judge_agent", fake)
    return fake


@pytest.fixture
def client() -> TestClient:
    return TestClient(main.app)


def _events(body: str) -> list[tuple[str, Any]]:
    blocks = [block.split("\n") for block in body.strip().split("\n\n")]
    return [(b[0].removeprefix("event: "), json.loads(b[1].removeprefix("data: "))) for b in blocks]


def test_chat_response_fields(client: TestClient, judge: FakeJudge) -> None:
    body = client.post("/chat", json={"query": "?", "conversation_id": "telegram-42"}).json()
    assert body["answer"] == judge.answer
    assert body["conversation_id"] == "telegram-42"
    assert body["sources"]["rules"] == ["702.19"]
    assert body["sources"]["rules_effective"] == "2026-08-07"
    assert "parts" not in body
    assert client.post("/chat", json={"query": "?"}).json()["conversation_id"]


def test_plain_format_and_parts(client: TestClient, judge: FakeJudge) -> None:
    judge.answer = "**Bold** word. " * 40
    body = client.post("/chat", json={"query": "?", "format": "plain", "max_length": 200}).json()
    assert "*" not in body["answer"]
    assert len(body["parts"]) > 1 and all(len(part) <= 200 for part in body["parts"])


@pytest.mark.parametrize("bad", ["", "a b", "a/b", "x" * 129])
def test_bad_conversation_ids_are_refused(client: TestClient, judge: FakeJudge, bad: str) -> None:
    response = client.post("/chat", json={"query": "?", "conversation_id": bad})
    assert response.status_code == 422 and response.json()["code"] == "invalid_request"


def test_error_codes(client: TestClient, judge: FakeJudge, monkeypatch: Any) -> None:
    empty = client.post("/chat", json={"query": "  "})
    assert (empty.status_code, empty.json()["code"]) == (400, "empty_query")
    judge.failed = True
    failed = client.post("/chat", json={"query": "?"})
    assert (failed.status_code, failed.json()["code"]) == (502, "answer_failed")
    events = _events(client.post("/chat/stream", json={"query": "?"}).text)
    assert events[-1] == ("error", {"code": "answer_failed", "message": "Sorry."})
    monkeypatch.setattr(main, "judge_agent", None)
    starting = client.post("/chat", json={"query": "?"})
    assert (starting.status_code, starting.json()["code"]) == (503, "not_ready")


def test_stream_events(client: TestClient, judge: FakeJudge) -> None:
    events = _events(client.post("/chat/stream", json={"query": "?", "conversation_id": "d-1"}).text)
    assert [name for name, _ in events] == ["token", "replace", "sources", "done"]
    assert events[1][1] == {"text": judge.answer}
    assert events[-1][1] == {"conversation_id": "d-1"}
    plain = _events(client.post("/chat/stream", json={"query": "?", "format": "plain"}).text)
    assert [p["text"] for n, p in plain if n == "replace"] == [to_plain(judge.answer)]


def test_start_over(client: TestClient, judge: FakeJudge) -> None:
    assert client.delete("/conversations/telegram-42").status_code == 204
    assert judge.forgotten == ["telegram-42"]


def test_one_chat_is_answered_one_question_at_a_time(judge: FakeJudge) -> None:
    async def ask(*ids: str) -> None:
        await asyncio.gather(
            *(main.chat(main.ChatRequest(query="?", conversation_id=i)) for i in ids)
        )

    asyncio.run(ask("a", "a", "a"))
    assert judge.most_at_once == 1
    asyncio.run(ask("a", "b"))
    assert judge.most_at_once == 2


def test_the_key_guards_everything_that_spends_or_deletes(
    client: TestClient, judge: FakeJudge, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Config, "API_KEY", "right")
    calls = [("POST", "/chat"), ("POST", "/chat/stream"), ("DELETE", "/conversations/x")]
    for method, path in calls:
        for headers in ({}, {"X-API-Key": "wrong"}, {"X-API-Key": "kéy".encode()}):
            response = client.request(method, path, json={"query": "?"}, headers=headers)
            assert (response.status_code, response.json()["code"]) == (401, "unauthorized")
        ok = client.request(method, path, json={"query": "?"}, headers={"X-API-Key": "right"})
        assert ok.status_code in (200, 204)
    assert client.get("/health").status_code == 200


@pytest.mark.parametrize("address,key,ok", [
    ("127.0.0.1", "", True), ("::1", "", True), ("localhost", "", True),
    ("0.0.0.0", "", False), ("192.168.1.5", "", False), ("myhost", "", False),
    ("0.0.0.0", "k", True),
])
def test_no_key_means_this_machine_only(monkeypatch: Any, address: str, key: str, ok: bool) -> None:
    monkeypatch.setattr(Config, "BIND_ADDRESS", address)
    monkeypatch.setattr(Config, "API_KEY", key)
    if ok:
        main.check_exposure()
    else:
        with pytest.raises(RuntimeError, match="API_KEY"):
            main.check_exposure()


def test_to_plain() -> None:
    text = (
        "## Answer\n**Yes.** See [Gatherer](https://g.example/a_b) and `603.3`, *not* 2 * 3 * 4.\n\n"
        "| Card | Power | Note |\n|---|---|---|\n| Bear | 2 | |\n| Wurm | 6 | big |\n\n- one\n- two"
    )
    assert to_plain(text) == (
        "Answer\nYes. See Gatherer (https://g.example/a_b) and 603.3, not 2 * 3 * 4.\n\n"
        "• Bear (Power: 2)\n• Wurm (Power: 6; Note: big)\n\n• one\n• two"
    )


def test_split_text_keeps_every_word_within_the_limit() -> None:
    text = "\n\n".join("Sentence number %d is here. " % i * 5 for i in range(20)).strip()
    parts = split_text(text, 200)
    assert all(0 < len(part) <= 200 for part in parts)
    assert "".join("".join(parts).split()) == "".join(text.split())
    assert [len(part) for part in split_text("x" * 450, 200)] == [200, 200, 50]
    assert split_text("short", 200) == ["short"]
