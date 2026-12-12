# Hindsight fixture (synthetic)

`source/hermes/memories-0.json` is built by hand from the
`ListMemoryUnitsResponse` and `MemoryUnitListItem` schemas of Hindsight's API
1.3.2 (`hindsight-clients/go/api/openapi.yaml`, vectorize-io/hindsight commit
`fe2a6dd`, 2026-12-11), the response `hindsight memory list <bank> -o json`
prints. Its first item is the schema's own example. The folder `hermes/` is
the bank, as the export loop in `docs/import-mappings.md` ("Hindsight") names
it. Retaining real memories needs a model key.

It holds a `world` fact, an `experience` with a start time, an `invalidated`
fact and an `observation` consolidated from two facts.
