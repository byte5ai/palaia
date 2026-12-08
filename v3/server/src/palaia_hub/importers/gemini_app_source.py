"""The Gemini app's memory, pasted as text (issue #741); the parser is :mod:`.chat_memory`."""

from __future__ import annotations

from .chat_memory import CATEGORY_GROUPING, ChatMemorySource

SOURCE = ChatMemorySource(
    "gemini-app",
    label="Gemini app memory",
    app="Gemini",
    scope=(
        "List everything you remember about me: every fact I asked you to remember "
        "or you learned from our past chats, and all of my instructions for Gemini."
    ),
    grouping=CATEGORY_GROUPING,
)

__all__ = ["SOURCE"]
