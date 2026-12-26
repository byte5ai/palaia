---
title: Rate limit chosen deliberately
permalink: imported/v2/notes/rate-limit-chosen-deliberately-a1111111-111
type: note
tags: [infra, gateway]
created: '2026-12-08T00:00:00Z'
modified: '2026-12-08T00:00:00Z'
scope: project
origin: {client: palaia-import}
import: {source: palaia-v2, source_id: a1111111-1111-4111-8111-111111111111, tier: hot, decay_seed: 1.0, source_decay_score: 0.91, source_access_count: 3, source_created: !!timestamp '2026-01-05 10:00:00+00:00', source_project: gateway, content_digest: 82aa5ffff4e84b9e}
---

We capped ingest at 100 req/min because the embed queue saturates above that; raising it requires batching first.
