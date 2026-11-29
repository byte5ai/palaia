"""``/mcp/<name>`` answers exactly like ``/mcp/<name>/`` (issue #705).

The dashboard, the docs and the "Add to Claude" button hand out
``<hub>/mcp/<profile>``, with no trailing slash. The hub answered that address
with a 307 to the slashed form, and Claude's connector check does not follow
it: "Not found · 307", then no connection. These tests run against the
production assembly in Cloud mode (:mod:`.cloud_hub`) and never follow a
redirect, through both doors of the packaged image.

What must hold:

* the bare address of a profile gives the same answer as the slashed one for
  every method — unauthenticated, a 401 whose ``WWW-Authenticate`` names the
  profile's RFC 9728 metadata — and never a redirect;
* the hub-wide mounts (``/mcp/hub``, ``/mcp/stash`` …) behave the same way;
* with a token, an MCP client that dials the bare address and follows no
  redirect initializes and lists tools;
* a path under ``/mcp`` that no mount serves stays a plain 404 — not a
  redirect, not the dashboard shell.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastmcp import Client

from .cloud_hub import DOORS, ISSUER, MCP_ADDRESS, PROFILE, CloudHub, cloud_hub

#: Every hub-wide MCP mount `create_app` registers (issue #313's list).
HUB_MOUNTS = ("stash", "directory", "messenger", "hub", "market", "team")
METHODS = ("GET", "POST", "DELETE", "PUT", "PATCH", "HEAD", "OPTIONS")
RESOURCE_METADATA = f'resource_metadata="{ISSUER}/.well-known/oauth-protected-resource/{PROFILE}"'


@pytest.fixture
async def hub(tmp_path: Path) -> AsyncIterator[CloudHub]:
    async with cloud_hub(tmp_path) as running:
        yield running


def _request_kwargs(method: str) -> dict[str, object]:
    return {"json": {}} if method in ("POST", "PUT", "PATCH") else {}


@pytest.mark.anyio
@pytest.mark.parametrize("door", sorted(DOORS))
async def test_the_profile_address_answers_without_its_slash(hub: CloudHub, door: str) -> None:
    async with hub.http(headers=DOORS[door]) as http:
        for method in METHODS:
            bare = await http.request(method, f"/mcp/{PROFILE}", **_request_kwargs(method))
            slashed = await http.request(method, f"/mcp/{PROFILE}/", **_request_kwargs(method))

            assert "location" not in bare.headers, (method, bare.status_code)
            assert bare.status_code == slashed.status_code, method
            assert bare.headers.get("www-authenticate") == slashed.headers.get(
                "www-authenticate"
            ), method
            if method in ("GET", "POST", "DELETE"):
                assert bare.status_code == 401, (method, bare.text)
                assert RESOURCE_METADATA in bare.headers["www-authenticate"]


@pytest.mark.anyio
@pytest.mark.parametrize("door", sorted(DOORS))
async def test_the_hub_wide_mounts_answer_without_their_slash(hub: CloudHub, door: str) -> None:
    async with hub.http(headers=DOORS[door]) as http:
        for mount in HUB_MOUNTS:
            for method in ("GET", "POST"):
                bare = await http.request(method, f"/mcp/{mount}", **_request_kwargs(method))
                slashed = await http.request(method, f"/mcp/{mount}/", **_request_kwargs(method))

                assert bare.status_code == 401, (mount, method, bare.status_code)
                assert "location" not in bare.headers, (mount, method)
                assert bare.headers["www-authenticate"] == slashed.headers["www-authenticate"]


@pytest.mark.anyio
@pytest.mark.parametrize("door", sorted(DOORS))
@pytest.mark.parametrize("address", [MCP_ADDRESS, f"{ISSUER}/mcp/hub"])
async def test_an_mcp_client_dialling_the_bare_address_connects(
    hub: CloudHub, door: str, address: str
) -> None:
    token = hub.production.token_store.create("connector", PROFILE, ["vault:work:read"])
    seen = []
    transport = hub.mcp_transport(address, token=token.token, headers=DOORS[door], seen=seen)

    async with Client(transport) as client:
        tools = await client.list_tools()

    assert tools
    assert seen, "the client sent nothing"
    assert [r.status_code for r in seen if r.is_redirect] == []
    assert {str(r.request.url) for r in seen} == {address}


@pytest.mark.anyio
@pytest.mark.parametrize("door", sorted(DOORS))
@pytest.mark.parametrize(
    "path",
    [
        "/mcp",
        "/mcp/",
        "/mcp/nope",
        "/mcp/nope/",
        f"/mcp/{PROFILE}x",
        f"/mcp/{PROFILE}/x",
        f"/mcp/{PROFILE}/x/",
        "/mcp/hubx",
        "/mcp/hub/x/",
    ],
)
async def test_an_unserved_path_under_mcp_is_a_plain_404(
    hub: CloudHub, door: str, path: str
) -> None:
    async with hub.http(headers=DOORS[door]) as http:
        for method in ("GET", "POST"):
            response = await http.request(method, path, **_request_kwargs(method))

            assert response.status_code == 404, (method, response.status_code)
            assert "location" not in response.headers
            assert 'id="root"' not in response.text, "the dashboard shell answered"
