---
paths:
  - "src/**/*.test.ts"
---

# Testing rules

- Every new endpoint gets an integration test.
- Mock the payment provider, never call it from tests.
