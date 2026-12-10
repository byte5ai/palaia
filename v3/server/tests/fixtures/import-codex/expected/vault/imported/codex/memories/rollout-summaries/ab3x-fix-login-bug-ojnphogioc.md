---
title: Fixed the login redirect loop by correcting the session cookie flags
permalink: imported/codex/memories/rollout-summaries/ab3x-fix-login-bug-ojnphogioc
type: note
created: '2026-11-20T09:30:00Z'
modified: '2026-11-20T09:30:00Z'
origin: {client: palaia-import}
codex_cwd: /home/alex/code/shop
codex_git_branch: fix/login-loop
codex_rollout_path: /home/alex/.codex/sessions/2026/11/20/rollout-1.jsonl
codex_thread_id: 019a3c5e-7d10-7a2b-9c11-aa5500000001
import: {source: codex, source_path: memories/rollout_summaries/2026-11-20T09-30-00-aB3x-fix_login_bug.md, content_digest: eb73f7032ee6dff9}
---

# Fixed the login redirect loop by correcting the session cookie flags

Rollout context: the shop frontend behind the staging proxy.

## Task 1: Fix the login redirect loop

Outcome: success

Preference signals:
- The user asked for the root cause first.
