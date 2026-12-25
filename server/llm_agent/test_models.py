"""Keyless stand-in for the chat model, for CI only.

The required `full-app-smoke-test` proves the stack works end to end (API,
MCP services, tool wiring, citation checks) on every PR. It used to run a
small local Ollama model, which skipped tool calls half the time and cost
minutes to install. This model is deterministic instead: on a new question it
calls `search_rules` with the question, and once a tool result is back it
answers by quoting the first rule it was given, so the answer cites a rule
that really came from rules-mcp. Select it with
LLM_MODEL=test/scripted. Answer quality is measured elsewhere
(server/scripts/ask_judge.py).
"""

import json
import re
import uuid
from collections.abc import Callable, Iterator, Sequence
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import LanguageModelInput
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, ToolMessage
from langchain_core.tools import BaseTool
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.runnables import Runnable

SCRIPTED_MODEL = "test/scripted"

_RULE = re.compile(r"\[(\d{3}\.\d+[a-z]?)\]\s*(.*)")


def _text(content: Any) -> str:
    if isinstance(content, list):
        return " ".join(b.get("text", "") for b in content if isinstance(b, dict))
    return str(content)


class ScriptedChatModel(BaseChatModel):
    """See the module docstring."""

    @property
    def _llm_type(self) -> str:
        return "scripted-test"

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        # The script knows which tool it calls; the schemas are irrelevant.
        return self

    @staticmethod
    def _reply(messages: list[BaseMessage]) -> AIMessage:
        last = messages[-1]
        if isinstance(last, ToolMessage):
            match = _RULE.search(_text(last.content))
            if match:
                rule_id, rule_text = match.group(1), match.group(2).strip()
                return AIMessage(content=f"Rule {rule_id} says: {rule_text}")
            return AIMessage(content="The rules search returned nothing I can quote.")
        question = _text(last.content)
        return AIMessage(
            content="",
            tool_calls=[{
                "name": "search_rules",
                "args": {"query": question},
                "id": f"scripted-{uuid.uuid4().hex[:8]}",
            }],
        )

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._reply(messages))])

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        # Streamed in chunks like a real model, so /api/chat/stream's
        # AIMessageChunk filter sees tokens.
        reply = self._reply(messages)
        if reply.tool_calls:
            yield ChatGenerationChunk(message=AIMessageChunk(
                content="",
                tool_call_chunks=[
                    {"name": c["name"], "args": json.dumps(c["args"]),
                     "id": c["id"], "index": i}
                    for i, c in enumerate(reply.tool_calls)
                ],
            ))
            return
        for word in str(reply.content).split(" "):
            yield ChatGenerationChunk(message=AIMessageChunk(content=word + " "))
