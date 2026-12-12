# Supermemory fixture (synthetic)

`source/user_alex-001.json` is built by hand from the v5 OpenAPI schema of
`POST /ns/{namespace}/list/memories` (`https://api.supermemory.ai/v5/openapi`,
version 5.0.0, fetched 2026-12-11), plus the `namespace` key the export script
in `docs/import-mappings.md` ("Supermemory") adds. Producing a real page needs
a Supermemory account. Every memory is invented.

It holds a profile memory (`isStatic`), an older version (`isLatest: false`)
and its newer one, an inference (`isInference`) and a forgotten memory
(`isForgotten`, listed only when the export asks for forgotten ones).
