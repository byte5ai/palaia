# Letta agent file fixtures

Both files are real agent files from letta-ai/agent-file (Apache-2.0),
downloaded unchanged on 2026-12-11:

- `customer_service.af`: `customer_service_agent/customer_service.af` at commit
  `78212eb` (2026-03-24) — the current `AgentFileSchema` (`agents`, `blocks`,
  block ids local to the file, no block times), and serialized twice: the file
  is a JSON string that holds the JSON;
- `memgpt_agent.af`: `memgpt_agent/memgpt_agent.af` at commit `11b649a`
  (2025-04-01) — the older `AgentSchema` (`core_memory` blocks with
  `created_at` and `updated_at`), from before agent-file moved its examples to
  the new schema (`6b406bf`, 2025-10-31).
