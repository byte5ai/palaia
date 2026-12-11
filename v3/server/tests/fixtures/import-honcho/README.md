# Honcho fixture (synthetic)

Built by hand from Honcho's OpenAPI `docs/v3/openapi.json` (API 3.8.0,
plastic-labs/honcho commit `c67c1eb`, 2026-12-11): `hermes/conclusions-001.json`
is a `Page[Conclusion]` of `POST /v3/workspaces/{workspace_id}/conclusions/list`
and `hermes/card-hermes-alex.json` a `PeerCardResponse` of `GET
/v3/workspaces/{workspace_id}/peers/{peer_id}/card`, each with the keys the
export script in `docs/import-mappings.md` ("Honcho") adds (`workspace`;
`observer`, `target`). A real Honcho needs Postgres and a model to derive
conclusions. Every conclusion is invented.

The conclusions cover the levels `explicit`, `inductive` and `contradiction`,
one with an observer other than the observed peer.
