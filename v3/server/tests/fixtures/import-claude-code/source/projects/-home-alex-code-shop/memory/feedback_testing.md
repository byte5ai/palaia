---
name: Testing feedback
description: Integration tests must hit a real database, not mocks
metadata:
  node_type: memory
  type: feedback
  originSessionId: 00000000-0000-4000-8000-000000000001
  modified: 2026-11-21T08:00:00.000Z
---

Integration tests must hit a real database, not mocks.

**Why:** a mocked test passed while the real migration failed.
**How to apply:** use the test container from `docker-compose.test.yml`.
