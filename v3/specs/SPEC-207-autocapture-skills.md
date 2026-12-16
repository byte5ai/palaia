---
id: SPEC-207
title: Auto-capture & memory-use skills
phase: 2
depends_on: [SPEC-107, SPEC-106]
model: opus-5
effort: high
status: ready
---

# SPEC-207: Auto-capture & memory-use skills

## Goal
Agents that actually USE the memory without being told — via skills, the
provider-portable mechanism (agentskills SKILL.md format, 40+ adopters).

## Deliverables
1. `v3/clients/skills/` — skill packages:
   - `palaia-memory` (core): when to recall (start of task, before deciding,
     on unfamiliar names), how to use `build_context` for continuity, scope
     etiquette, and the capture discipline: what deserves capture (decisions
     + why, conventions, corrections, hard-won gotchas), the 4-field
     contract, search-before-capture, drop-and-move-on (never curate inline).
   - `palaia-capture` (minimal, for constrained agents): capture only.
   Both carry per-model guidance where behavior differs (the format's
   variant concept applied to skill prose).
2. Skill-format validity: agentskills frontmatter lint in CI; plugin-manifest
   wrapper for Claude Code (`.claude-plugin` style). Since 3.0.0 (issue #655)
   it is installable: the repository root's `.claude-plugin/marketplace.json`
   lists the plugin `palaia` (source `./v3/clients`, every skill), so
   `/plugin marketplace add byte5ai/palaia` and `/plugin install
   palaia@palaia` work; both manifests carry `v3/VERSION`.
3. Connect-a-client page offers the skills per client with install
   instructions (copy-paste or file download), gated to clients that support
   skills. For the Claude apps the download is the ZIP their skill upload
   takes (`GET /api/connect/skills/<name>.zip`); for Claude Code the steps
   are the plugin's.
5. **Delivery without a manual install** (issue #1074): the hub serves
   `palaia-memory` on every memory profile (not the curator's) as the MCP
   prompt `palaia-memory` and the resource `skill://palaia-memory/SKILL.md`;
   the Claude Desktop extension's manifest declares the same prompt; each
   release attaches one ZIP per skill. All of these come from the one file,
   `v3/clients/skills/<name>/SKILL.md`, shipped in the hub's wheel as
   `palaia_hub/shipped_skills`, and
   `server/tests/clients/test_skill_delivery_drift.py` checks every copy
   against it.
4. **Effectiveness harness** (the differentiator): scripted transcript tests
   using the sandbox claude CLI against a seeded hub — given a task prompt
   that SHOULD trigger recall and one that SHOULD trigger capture, assert the
   tools actually get called (behind an env flag; excluded from CI, run
   documented in the PR with results).

## Acceptance criteria
- [ ] skills pass format lint; no jargon in user-facing text
- [ ] effectiveness runs documented: recall-trigger and capture-trigger
      prompts both exercised with the real CLI, results honest (misses
      analyzed, prompt iterated at least once)
- [ ] connect-page integration behind client capability flags
- [ ] captures produced in the effectiveness run pass format-spec §7
- [ ] every shipped copy of a skill (hub prompt and resource, ZIPs, extension
      manifest, plugin) is the file itself, checked by a drift test
