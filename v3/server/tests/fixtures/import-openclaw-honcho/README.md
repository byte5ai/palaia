# Golden fixture: OpenClaw's Honcho memory, end to end

`source/openclaw/` is real output, made on 2026-12-11 in a throwaway VM:

1. A self-hosted Honcho: `ghcr.io/plastic-labs/honcho:latest` (pulled that
   day) with Postgres (pgvector) and Redis, the compose file and settings
   from plastic-labs/honcho at `50cc834`. Its deriver and embeddings ran on
   a local model through Ollama (`qwen2.5:3b`, `nomic-embed-text`); no paid
   key was used.
2. **OpenClaw 2026.12.8** with `@honcho-ai/openclaw-honcho` 1.8.0, pointed
   at that server (workspace `openclaw`). `openclaw honcho setup` uploaded
   the default agent's `USER.md` (to the peer `owner`) and `MEMORY.md` (to
   `agent-main`); the deriver drew five conclusions from them.
3. The Honcho export script from the migration guide, with workspace
   `openclaw` and card `("agent-main", "owner")`. Honcho had written no peer
   card, so `card-agent-main-owner.json` holds `"peer_card": null`.

The two files' text (a release manager in Lisbon, the freight vendor, the
staging restart) is invented for the test; the conclusions are what the
deriver made of it.
