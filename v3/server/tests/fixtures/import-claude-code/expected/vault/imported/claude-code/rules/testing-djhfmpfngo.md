---
title: Testing rules
permalink: imported/claude-code/rules/testing-djhfmpfngo
type: rule
created: '2026-01-01T00:00:00Z'
modified: '2026-01-01T00:00:00Z'
origin: {client: palaia-import}
import: {source: claude-code, source_path: rules/testing.md, created_from: mtime, updated_from: mtime, content_digest: ae460667438e8d83}
paths: [src/**/*.test.ts]
---

# Testing rules

- Every new endpoint gets an integration test.
- Mock the payment provider, never call it from tests.
