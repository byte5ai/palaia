---
title: Testing feedback
permalink: imported/claude-code/projects/home-alex-code-shop/memory/feedback-testing-molfibjjlf
type: rule
created: '2026-01-01T00:00:00Z'
modified: '2026-11-21T08:00:00Z'
origin: {client: palaia-import}
description: Integration tests must hit a real database, not mocks
import: {source: claude-code, source_path: projects/-home-alex-code-shop/memory/feedback_testing.md, created_from: mtime, content_digest: dc002c4f5c25ad9c}
memory_type: feedback
metadata: {node_type: memory, type: feedback, originSessionId: 00000000-0000-4000-8000-000000000001, modified: '2026-11-21T08:00:00Z'}
---

Integration tests must hit a real database, not mocks.

**Why:** a mocked test passed while the real migration failed.
**How to apply:** use the test container from `docker-compose.test.yml`.
