"""Offline test doubles (used by pytest and by clearly-labelled scripted failure demos).

ScriptedChatModel replays a fixed list of AIMessages (optionally with tool_calls),
so tool-routing safeguards can be demonstrated deterministically without an API call.
"""

from __future__ import annotations

from typing import Any

from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage


class ScriptedChatModel(FakeMessagesListChatModel):
    """FakeMessagesListChatModel whose bind_tools returns itself (the base class raises)."""

    def bind_tools(self, tools: Any, **kwargs: Any):  # type: ignore[override]
        return self


def ai_tool_call(name: str, args: dict, call_id: str = "call_1", content: str = "") -> AIMessage:
    return AIMessage(content=content, tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}])


def ai_text(text: str) -> AIMessage:
    return AIMessage(content=text)


def fake_embeddings(size: int = 64) -> DeterministicFakeEmbedding:
    return DeterministicFakeEmbedding(size=size)


class RaisingChatModel(ScriptedChatModel):
    """Raises the given exception on every call (graceful-failure tests)."""

    exc: Any = None

    def invoke(self, *args: Any, **kwargs: Any):  # type: ignore[override]
        raise self.exc
