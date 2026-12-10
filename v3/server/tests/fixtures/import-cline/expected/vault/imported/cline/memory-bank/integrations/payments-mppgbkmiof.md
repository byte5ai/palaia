---
title: Payment provider integration
permalink: imported/cline/memory-bank/integrations/payments-mppgbkmiof
type: note
created: '2026-01-01T00:00:00Z'
modified: '2026-01-01T00:00:00Z'
origin: {client: palaia-import}
import: {source: cline, source_path: memory-bank/integrations/payments.md, created_from: mtime, updated_from: mtime, content_digest: 1a0658a3a980d8b2}
---

# Payment provider integration

Webhooks arrive at `/hooks/payments`; every handler must be idempotent.
