import asyncio
import ipaddress
import json
import logging
import secrets
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal
from weakref import WeakValueDictionary

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from pydantic import BaseModel, Field

from app_api.text_format import split_text, to_plain
from core_config import Config
from llm_agent import MTGJudgeAgent, build_agent

logging.basicConfig(level=getattr(logging, Config.LOG_LEVEL))
logger = logging.getLogger(__name__)

INDEX_FILE = Path(__file__).resolve().parent / "static" / "index.html"

# Chat apps pick their own ids ("telegram-12345", "discord-98765").
_CONVERSATION_ID = r"^[A-Za-z0-9._:-]{1,128}$"

judge_agent: MTGJudgeAgent | None = None
# Two quick messages in one chat are answered one after the other: run
# together, each would miss the other's turn and could cite its sources.
_conversation_locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()


def check_exposure() -> None:
    """Refuses to start where other machines can reach a server with no key:
    there are no usage limits, so each question spends the owner's credit."""
    if Config.API_KEY:
        return
    address = Config.BIND_ADDRESS
    try:
        private = address == "localhost" or ipaddress.ip_address(address).is_loopback
    except ValueError:
        private = False
    if not private:
        raise RuntimeError(
            f"Refusing to listen on {address} without an API_KEY: anyone who can reach this "
            "server could spend your model credit. Set API_KEY, or use 127.0.0.1."
        )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    global judge_agent
    check_exposure()
    Path(Config.DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    async with AsyncSqliteSaver.from_conn_string(Config.DB_PATH) as saver:
        judge_agent = await build_agent(checkpointer=saver)
        yield
        judge_agent = None


app = FastAPI(
    title="MTG rules judge",
    description="Answers Magic: The Gathering rules questions, with verified citations.",
    version="2.1.0",
    lifespan=lifespan,
)


class APIError(HTTPException):
    """An error with a fixed `code` a client can match on, beside the text."""

    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(status_code=status, detail=detail)
        self.code = code


@app.exception_handler(APIError)
async def _api_error(_request: Request, exc: APIError) -> JSONResponse:
    return JSONResponse({"code": exc.code, "detail": exc.detail}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def _invalid_request(_request: Request, exc: RequestValidationError) -> JSONResponse:
    problems = "; ".join(
        f"{'.'.join(str(part) for part in e['loc'][1:]) or 'body'}: {e['msg']}" for e in exc.errors()
    )
    return JSONResponse({"code": "invalid_request", "detail": problems}, status_code=422)


def _require_key(request: Request) -> None:
    given = request.headers.get("X-API-Key", "")
    if Config.API_KEY and not secrets.compare_digest(given.encode(), Config.API_KEY.encode()):
        raise APIError(401, "unauthorized", "Missing or wrong X-API-Key.")


def _agent() -> MTGJudgeAgent:
    if judge_agent is None:
        raise APIError(503, "not_ready", "The judge is still starting. Try again shortly.")
    return judge_agent


class ChatRequest(BaseModel):
    query: str = Field(max_length=2000)
    conversation_id: str | None = Field(
        default=None, pattern=_CONVERSATION_ID,
        description="Send the same id again to ask a follow-up. Omit it to start fresh.",
    )
    format: Literal["markdown", "plain"] = "markdown"
    max_length: int | None = Field(
        default=None, ge=200, le=100_000,
        description="Also return the answer as `parts`, each at most this many characters.",
    )


class Sources(BaseModel):
    rules: list[str] = []
    rulings: list[str] = []
    web_links: list[str] = []
    images: list[Any] = []
    citations: list[Any] = []
    rules_effective: str | None = None
    rule_texts: dict[str, Any] = {}


class ChatResponse(BaseModel):
    answer: str
    sources: Sources
    conversation_id: str
    parts: list[str] | None = None


def _checked(chat_request: ChatRequest) -> tuple[MTGJudgeAgent, str]:
    if not chat_request.query.strip():
        raise APIError(400, "empty_query", "Query cannot be empty")
    return _agent(), chat_request.conversation_id or uuid.uuid4().hex


def _lock(conversation_id: str) -> asyncio.Lock:
    return _conversation_locks.setdefault(conversation_id, asyncio.Lock())


def _formatted(answer: str, chat_request: ChatRequest) -> str:
    return to_plain(answer) if chat_request.format == "plain" else answer


@app.post("/chat", dependencies=[Depends(_require_key)], response_model_exclude_none=True)
async def chat(chat_request: ChatRequest) -> ChatResponse:
    agent, conversation_id = _checked(chat_request)
    async with _lock(conversation_id):
        result = await agent.query(chat_request.query, conversation_id)
    if result.get("failed"):
        raise APIError(502, "answer_failed", result["answer"])
    answer = _formatted(result["answer"], chat_request)
    return ChatResponse(
        answer=answer,
        sources=Sources(**result["sources"]),
        conversation_id=conversation_id,
        parts=split_text(answer, chat_request.max_length) if chat_request.max_length else None,
    )


def _event(name: str, data: dict[str, Any]) -> str:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"


async def _chat_events(
    agent: MTGJudgeAgent, chat_request: ChatRequest, conversation_id: str
) -> AsyncIterator[str]:
    answer = ""
    sources: dict[str, Any] = {}
    failed = {"code": "answer_failed", "message": "Something went wrong. Please try again."}
    try:
        async with _lock(conversation_id):
            async for kind, payload in agent.stream_tokens(chat_request.query, conversation_id):
                if kind == "token":
                    answer += payload
                    yield _event("token", {"text": payload})
                elif kind == "replace":
                    answer = payload
                    if chat_request.format == "markdown":
                        yield _event("replace", {"text": payload})
                elif kind == "sources":
                    sources = payload
                elif kind == "error":
                    yield _event("error", {**failed, "message": payload})
                    return
    except Exception:
        logger.exception("Streaming failed (conversation %s)", conversation_id)
        yield _event("error", failed)
        return
    if chat_request.format == "plain":
        # Markdown can only be removed once the whole answer is there.
        answer = to_plain(answer)
        yield _event("replace", {"text": answer})
    yield _event("sources", Sources(**sources).model_dump(exclude_none=True))
    done: dict[str, Any] = {"conversation_id": conversation_id}
    if chat_request.max_length:
        done["parts"] = split_text(answer, chat_request.max_length)
    yield _event("done", done)


@app.post("/chat/stream", dependencies=[Depends(_require_key)])
async def chat_stream(chat_request: ChatRequest) -> StreamingResponse:
    """Server-sent events: `token` {text}, `replace` {text} (show this instead
    of the tokens so far), `sources`, then `done` {conversation_id}; or `error`
    {code, message}."""
    agent, conversation_id = _checked(chat_request)
    return StreamingResponse(
        _chat_events(agent, chat_request, conversation_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.delete(
    "/conversations/{conversation_id}", status_code=204, dependencies=[Depends(_require_key)]
)
async def forget_conversation(
    conversation_id: str = PathParam(pattern=_CONVERSATION_ID),
) -> Response:
    """Forgets a conversation (a chat app's "start over"). Unknown ids are fine."""
    agent = _agent()
    async with _lock(conversation_id):
        await agent.forget_thread(conversation_id)
    return Response(status_code=204)


async def _mcp_healthy(client: httpx.AsyncClient, mcp_url: str) -> bool:
    try:
        response = await client.get(mcp_url.rsplit("/mcp", 1)[0] + "/health")
    except httpx.HTTPError:
        return False
    return response.status_code == 200


@app.get("/health")
async def health() -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=2) as client:
        rules, scryfall = await asyncio.gather(
            _mcp_healthy(client, Config.RULES_MCP_URL),
            _mcp_healthy(client, Config.SCRYFALL_MCP_URL),
        )
    return {
        "status": "healthy",
        "ready": judge_agent is not None,
        "model": Config.LLM_MODEL,
        "mcp_servers": {"rules_mcp": rules, "scryfall_mcp": scryfall},
    }


@app.get("/", include_in_schema=False)
async def serve_index() -> FileResponse:
    """A small page for trying the server from a browser; not a product."""
    if not INDEX_FILE.is_file():
        raise APIError(404, "not_found", "Frontend test UI not found")
    return FileResponse(INDEX_FILE, headers={"Cache-Control": "no-cache, must-revalidate"})
