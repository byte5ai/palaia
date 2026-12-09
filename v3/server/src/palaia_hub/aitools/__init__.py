"""Model access for the curator and consolidation (SPEC-701).

Two ways to a model, in the owner's order of preference:

1. **An AI tool on the palaia server** (Claude Code, Codex, Antigravity,
   Grok Build), signed in with the user's own subscription. The hub never
   starts it itself and never sees its credentials: a small host helper
   (:mod:`.helper`, stdlib only, copied onto the host by the installer)
   does, over a Unix socket mounted into the hub container.
2. **An API key** for a provider's API, called by the hub directly.

This package's ``__init__`` imports nothing on purpose: :mod:`.helper` is a
stand-alone file that also runs on the host's own Python, outside the hub.
"""
