# Golden fixture: OpenClaw standing intents

`source/main.json` and `source/ops.json` are the Gateway's answers to the
`intent` tool's list action, made on 2026-12-11 with **OpenClaw 2026.12.8**
(npm `openclaw@2026.12.8`, build `d62c572`) in a throwaway VM, with the
command in `docs/import-mappings.md` ("OpenClaw standing intents"):
`POST /tools/invoke` with the Gateway's token, once per agent.

The intents were created through OpenClaw's own `intent` tool executor
(`createStandingIntentExecutor` from the installed `dist/`) with a channel
and sender identity, as an authenticated chat turn would pass them; a real
chat turn needs a model and a messaging account. One intent of `main` was
then cancelled with the same tool. Every text is invented for the test.
