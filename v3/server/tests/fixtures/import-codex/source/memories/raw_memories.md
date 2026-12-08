# Raw Memories

Merged stage-1 raw memories (stable ascending thread-id order):

## Thread `019a3c5e-7d10-7a2b-9c11-aa5500000001`
updated_at: 2026-11-20T09:30:00+00:00
cwd: /home/alex/code/shop
rollout_path: /home/alex/.codex/sessions/2026/11/20/rollout-1.jsonl
rollout_summary_file: 2026-11-20T09-30-00-aB3x-fix_login_bug.md

---
description: Fixed the login redirect loop in the shop frontend
task: fix-login-redirect
task_group: /home/alex/code/shop
task_outcome: success
cwd: /home/alex/code/shop
keywords: login, redirect, cookies
---
### Task 1: Fix the login redirect loop
task: fix-login-redirect
task_group: /home/alex/code/shop
task_outcome: success
Preference signals:
- The user wants the root cause named before any patch.
Reusable knowledge:
- The session cookie needs `SameSite=Lax` behind the proxy.

## Thread `019a3c5e-7d10-7a2b-9c11-aa5500000002`
updated_at: 2026-11-21T14:05:00+00:00
cwd: /home/alex/code/shop
rollout_path: /home/alex/.codex/sessions/2026/11/21/rollout-2.jsonl
rollout_summary_file: 2026-11-21T14-05-00-Qz9k.md

---
description: Added retries to the payment webhook handler
task: webhook-retries
task_group: /home/alex/code/shop
task_outcome: partial
cwd: /home/alex/code/shop
keywords: webhooks, retries
---
### Task 1: Retry failed payment webhooks
Failures and how to do differently:
- Idempotency keys were missing; add them before retrying.

