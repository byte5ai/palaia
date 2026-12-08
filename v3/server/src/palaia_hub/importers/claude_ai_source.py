"""claude.ai's memory, pasted as text (issue #741); the parser is :mod:`.chat_memory`.

claude.ai keeps its memory as topics (Settings > Your Claude > Manage next
to "Your memory"), each project with a memory of its own. The prompt asks
Claude to write the memory out topic by topic; run it once outside any
project and once inside each project whose memory should come along
(``docs/import-mappings.md``).
"""

from __future__ import annotations

from .chat_memory import ChatMemorySource

SOURCE = ChatMemorySource(
    "claude-ai",
    label="claude.ai memory",
    app="claude.ai",
    scope=(
        "Write out every memory you have about me verbatim, exactly as it appears "
        "in your memory, topic by topic, including the lines kept under a History "
        "heading, plus every instruction I have given you about how to respond."
    ),
    grouping=(
        "Use the name of each memory topic as a heading on its own line starting "
        'with "## ". Put the lines a topic keeps under History below a line '
        '"### History" under that topic.'
    ),
)

__all__ = ["SOURCE"]
