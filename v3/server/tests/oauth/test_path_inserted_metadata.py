"""The protected-resource metadata at its RFC 9728 path-inserted address (issue #717).

Every 401 names the document at ``/.well-known/oauth-protected-resource/<p>``,
and a client that follows that pointer finds it there. A client without the
pointer derives the address from the resource itself (RFC 9728 §3.1): the
well-known segment goes between the origin and the path of
``<issuer>/mcp/<p>``. The MCP TypeScript SDK does that whenever ``auth()``
runs without a ``resourceMetadataUrl`` and without stored discovery state,
and Claude Code starts a sign-in from ``/mcp`` that way when it has no
pointer stored. With nothing at that address the SDK took the hub's origin
for the authorization server and asked for a code without a ``resource``,
which a hub with several profiles refuses.

The address is derived here the RFC's way from the ``resource`` the hub
advertises, not copied from the hub's route table.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest

from .cloud_hub import DOORS, MCP_ADDRESS, PROFILE, CloudHub, cloud_hub
from .harness import Harness

BASE_URL = "https://testserver"


def _path_inserted(resource: str) -> str:
    """RFC 9728 §3.1: insert the well-known segment ahead of the resource's path."""
    parts = urlsplit(resource)
    return f"{parts.scheme}://{parts.netloc}/.well-known/oauth-protected-resource{parts.path}"


@pytest.fixture
async def hub(tmp_path: Path) -> AsyncIterator[CloudHub]:
    async with cloud_hub(tmp_path) as running:
        yield running


@pytest.mark.anyio
@pytest.mark.parametrize("door", sorted(DOORS))
async def test_the_path_inserted_address_serves_the_pointer_document(
    hub: CloudHub, door: str
) -> None:
    """The production assembly, through both doors of the packaged image."""
    async with hub.http(headers=DOORS[door]) as http:
        probe = await http.post(f"/mcp/{PROFILE}", json={})
        assert probe.status_code == 401, probe.text
        pointer = probe.headers["www-authenticate"].split('resource_metadata="', 1)[1]
        by_pointer = await http.get(pointer.split('"', 1)[0])
        assert by_pointer.status_code == 200, by_pointer.text
        resource = str(by_pointer.json()["resource"])

        by_path = await http.get(_path_inserted(MCP_ADDRESS))

    assert resource == MCP_ADDRESS
    assert _path_inserted(resource) == _path_inserted(MCP_ADDRESS)
    assert by_path.status_code == 200, by_path.text
    assert "location" not in by_path.headers
    assert by_path.headers["content-type"].startswith("application/json")
    assert by_path.json() == by_pointer.json()
    # RFC 9728 §3.3: the resource the document names is the one the
    # well-known segment was inserted into.
    assert by_path.json()["resource"] == resource


@pytest.mark.anyio
async def test_each_profile_has_its_document_at_its_path_inserted_address(
    harness: Harness,
) -> None:
    async with harness.app.router.lifespan_context(harness.app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=harness.app), base_url=BASE_URL
        ) as http:
            documents = {
                profile: await http.get(_path_inserted(harness.resource_url(profile)))
                for profile in harness.profiles
            }
            unknown = await http.get(_path_inserted(f"{harness.server.issuer}/mcp/nope"))
            hub_wide = await http.get(_path_inserted(f"{harness.server.issuer}/mcp/hub"))

    for profile, response in documents.items():
        assert response.status_code == 200, (profile, response.text)
        assert response.json() == harness.server.protected_resource_metadata(profile)
        assert response.json()["resource"] == harness.resource_url(profile)
    # A profile this hub does not serve, and a hub-wide mount (which has no
    # protected-resource document of its own), stay a plain 404.
    assert unknown.status_code == 404
    assert hub_wide.status_code == 404
