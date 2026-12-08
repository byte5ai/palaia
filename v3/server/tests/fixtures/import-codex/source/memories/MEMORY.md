# Task Group: shop frontend

scope: the shop frontend repository
applies_to: cwd=/home/alex/code/shop; reuse_rule=same repository

## Task 1: Fix the login redirect loop, success

### rollout_summary_files

- rollout_summaries/2026-11-20T09-30-00-aB3x-fix_login_bug.md (cwd=/home/alex/code/shop, thread_id=019a3c5e-7d10-7a2b-9c11-aa5500000001)

### keywords

- login, redirect, cookies

# Task Group: payment webhooks

scope: the webhook handler in the shop backend
applies_to: cwd=/home/alex/code/shop; reuse_rule=webhook work

## User preferences
- when retries come up, the user asked: "make them idempotent first" -> add idempotency keys before retry logic [Task 1]
