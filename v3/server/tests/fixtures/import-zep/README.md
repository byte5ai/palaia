# Zep fixture (synthetic)

`source/alex.json` is built by hand from the types of **zep-cloud 4.2.0**
(getzep/zep-python commit `eb82880`, 2026-11-24: `src/zep_cloud/types/edge.py`,
`node.py`, `observation.py`, `thread_summary.py`, `episode.py`), in the shape
the export script in `docs/import-mappings.md` ("Zep") writes: each record as
`Model.dict()` gives it (API field names, unset fields left out). Producing a
real one needs a Zep account. Every record is invented.

It holds a current fact, a replaced one (`expired_at`), one whose validity
ended (`invalid_at` 2026-04-01), a two-line fact without a validity window,
nodes with and without a summary, an observation, a thread summary and an
episode. `fixture.json` dates the export 2026-12-11.
