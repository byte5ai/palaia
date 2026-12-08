# Mem0 fixtures

`import-mem0/source/` was produced on 2026-12-08 by **mem0ai 2.2.1** itself
(PyPI `mem0ai==2.2.1`, tag `v2.2.1`), installed in a throwaway virtualenv with
`MEM0_TELEMETRY=False`. Every memory is invented for the test.

No model was involved: the memories were added raw (`Memory.add([{"role":
"user", "content": …}], infer=False, …)`), embedded with Mem0's own
`mem0.embeddings.mock.MockEmbeddings` and stored in a local Qdrant folder.
Added, in this order:

| Text | Arguments |
|---|---|
| Prefers dark mode and vim keybindings | `user_id="alex"`, `metadata={"source": "settings page"}` |
| Works from the Lisbon office on Tuesdays | `user_id="alex"` |
| Is planning the team offsite for the third quarter | `user_id="alex"`, `expiration_date="2026-03-31"` |
| Wants a weekly summary every Friday | `user_id="alex"`, `run_id="onboarding"` |
| Release checklist: (three numbered lines) | `user_id="alex"`, `metadata={"category": "process"}` |
| Answers in English unless the customer writes in German | `agent_id="support-bot"` |

Then the documented export step, once per owner:

```python
result = m.get_all(filters={"user_id": "alex"}, top_k=1000, show_expired=True)
json.dump(result, f, indent=2, ensure_ascii=False)   # mem0-alex.json
result = m.get_all(filters={"agent_id": "support-bot"}, top_k=1000, show_expired=True)
json.dump(result, f, indent=2, ensure_ascii=False)   # mem0-support-bot.json
```

`fixture.json` dates the export 2026-12-08T19:36:00Z, so the memory that
expired on 2026-03-31 is skipped; `import-mem0-notes/` imports the same
files with `--as note` and `--option expired=include`.

`import-mem0-platform/source/page-1.json` is the platform's documented
`get_all` answer, copied unchanged from the "Output" example of
`docs/api-reference/memory/get-memories.mdx` (mem0 tag `v2.2.1`); producing a
real one needs a Mem0 platform account.
