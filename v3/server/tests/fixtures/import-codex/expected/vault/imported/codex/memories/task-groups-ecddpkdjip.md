---
title: payment webhooks
permalink: imported/codex/memories/task-groups-ecddpkdjip
type: note
created: '2026-01-01T00:00:00Z'
modified: '2026-01-01T00:00:00Z'
origin: {client: palaia-import}
import: {source: codex, source_path: memories/MEMORY.md, source_key: memories/MEMORY.md#task-group-payment webhooks, created_from: mtime, updated_from: mtime, content_digest: e33964a363c6a408}
---

# Task Group: payment webhooks

scope: the webhook handler in the shop backend
applies_to: cwd=/home/alex/code/shop; reuse_rule=webhook work

## User preferences
- when retries come up, the user asked: "make them idempotent first" -> add idempotency keys before retry logic [Task 1]
