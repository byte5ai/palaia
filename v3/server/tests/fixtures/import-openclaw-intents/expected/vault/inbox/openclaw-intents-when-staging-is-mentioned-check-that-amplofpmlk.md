---
title: When staging is mentioned, check that the Sunday restart window is still free
permalink: inbox/openclaw-intents-when-staging-is-mentioned-check-that-amplofpmlk
type: capture
tags: [inbox, standing-intent]
created: '2026-12-11T20:49:27Z'
modified: '2026-12-11T20:49:27Z'
origin: {client: palaia-import}
status: uncurated
capture_id: cap-96b4b4f9a6
import: {source: openclaw-intents, source_path: ops.json, source_key: 5c1c69ed-5526-4c1c-ab4e-8116dddf2e0d, exported: '2026-12-11T20:58:00Z', agent: ops, status: armed, triggers: [staging restart], scope: channel, sender: '500100', expires: '2027-03-31T00:00:00Z', content_digest: a4409358ac3e5b58}
---

When staging is mentioned, check that the Sunday restart window is still free.

- [entity] When staging is mentioned, check that the Sunday restart window is still free
- [why] A standing intent the OpenClaw agent ops keeps: something to do when an event comes up. File it where such rules belong, or discard it. It answers only sender 500100, OpenClaw's id for that person: name them in the note.
- [raw] When staging is mentioned, check that the Sunday restart window is still free.

  When: "staging restart" comes up
  Where: the telegram channel
  Who: only when sender 500100 writes
  Limits: fires at most 3 times, cooldown 1 h, expires 2027-03-31T00:00:00Z
- [source] OpenClaw standing intent 5c1c69ed-5526-4c1c-ab4e-8116dddf2e0d (agent ops, armed), ops.json, exported 2026-12-11T20:58:00Z
