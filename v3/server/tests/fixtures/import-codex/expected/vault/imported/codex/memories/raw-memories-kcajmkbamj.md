---
title: Fixed the login redirect loop in the shop frontend
permalink: imported/codex/memories/raw-memories-kcajmkbamj
type: note
created: '2026-11-20T09:30:00Z'
modified: '2026-11-20T09:30:00Z'
origin: {client: palaia-import}
codex_cwd: /home/alex/code/shop
codex_rollout_path: /home/alex/.codex/sessions/2026/11/20/rollout-1.jsonl
codex_rollout_summary_file: 2026-11-20T09-30-00-aB3x-fix_login_bug.md
codex_thread_id: 019a3c5e-7d10-7a2b-9c11-aa5500000001
cwd: /home/alex/code/shop
description: Fixed the login redirect loop in the shop frontend
import: {source: codex, source_path: memories/raw_memories.md, source_key: memories/raw_memories.md#thread-019a3c5e-7d10-7a2b-9c11-aa5500000001, content_digest: e784c822c4b73f56}
keywords: login, redirect, cookies
task: fix-login-redirect
task_group: /home/alex/code/shop
task_outcome: success
---

### Task 1: Fix the login redirect loop
task: fix-login-redirect
task_group: /home/alex/code/shop
task_outcome: success
Preference signals:
- The user wants the root cause named before any patch.
Reusable knowledge:
- The session cookie needs `SameSite=Lax` behind the proxy.
