"""ChatGPT's memory, pasted as text (issue #741); the parser is :mod:`.chat_memory`."""

from __future__ import annotations

from .chat_memory import CATEGORY_GROUPING, ChatMemorySource

SOURCE = ChatMemorySource(
    "chatgpt",
    label="ChatGPT memory",
    app="ChatGPT",
    scope=(
        "List every saved memory you have stored about me, everything you have "
        "learned about me from past conversations, and my custom instructions."
    ),
    grouping=CATEGORY_GROUPING,
)

__all__ = ["SOURCE"]
