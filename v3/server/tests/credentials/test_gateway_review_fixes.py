"""Gateway findings of the SPEC-705 review rated Minor (issues #936-#938, #955, #965).

* #936: only the hub's own refusal of a device key counts against the
  SPEC-205 failure limit; a provider's ``401`` passes through uncounted, and
  a provider's ``X-Palaia-*`` response headers are dropped.
* #937: two Higgsfield credentials on one host are told apart in both SDK
  forms, field by field.
* #938: headers the request's ``Connection`` names are not forwarded; only
  plain methods carry a credential. #1045: nor are those the answer's names.
* #955: a framing header the mask would change is dropped, never sent as
  stars.
* #965: a binding prefix or rule path the gateway could never match (``//``,
  dot segments, an encoded slash) is refused when saved; one saved before
  still loads.
"""

from __future__ import annotations

import json
import sqlite3

import httpx
import pytest
from signed_in_owner import SignedInOwner

from palaia_hub.credentials.engine import Caller, Refusal
from palaia_hub.credentials.models import Binding, Grant, HeaderForm, Rule
from palaia_hub.modes.rate_limit import AuthRateLimitMiddleware

from .conftest import API_HOST, CANARY_ID, CANARY_SECRET, Hub

pytestmark = pytest.mark.anyio

URL = f"https://{API_HOST}"
LIMIT = 3


def _refused(response: httpx.Response, code: str) -> None:
    assert response.status_code >= 400, response.text
    assert response.headers.get("x-palaia-gateway") in ("refused", "error"), response.headers
    assert response.json()["error"] == code, response.text


# ------------------------------------------------------------ #936


def _limited(hub: Hub) -> httpx.AsyncClient:
    """The hub's gateway behind the SPEC-205 limiter, as in Cloud and Open mode."""
    app = AuthRateLimitMiddleware(SignedInOwner(hub.app), limit=LIMIT, admin_prefix=None)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://hub.test")


async def _forward(client: httpx.AsyncClient, url: str, key: str) -> httpx.Response:
    return await client.get(
        "/gateway/v1/forward", headers={"X-Palaia-Device": key, "X-Palaia-Target": url}
    )


async def test_a_providers_401_never_locks_out_the_devices(hub: Hub) -> None:
    await hub.higgsfield()
    async with _limited(hub) as client:
        for _ in range(LIMIT * 3):
            response = await _forward(client, f"{URL}/unauthorized", "pld_" + "A" * 43)
            # The provider's answer, as it came: not the limiter's 429.
            assert response.status_code == 401
            assert response.json() == {"error": "invalid_api_key"}
            # The provider's palaia-shaped headers do not come along.
            assert "x-palaia-gateway" not in response.headers
            assert "x-palaia-failed-attempt" not in response.headers
        assert (await _forward(client, f"{URL}/v1/jobs", "pld_" + "A" * 43)).status_code == 200


async def test_a_refused_device_key_still_counts(hub: Hub) -> None:
    await hub.higgsfield()
    async with _limited(hub) as client:
        for _ in range(LIMIT):
            refused = await _forward(client, f"{URL}/v1/jobs", "pld_" + "Z" * 43)
            _refused(refused, "unauthenticated")
            # The marker is for the limiter only.
            assert "x-palaia-failed-attempt" not in refused.headers
        assert (await _forward(client, f"{URL}/v1/jobs", "pld_" + "Z" * 43)).status_code == 429


async def test_without_a_limiter_the_marker_never_reaches_a_client(hub: Hub) -> None:
    """Locked mode mounts no limiter; ``create_app`` turns marking off there."""
    from fastapi import FastAPI

    from palaia_hub.credentials.http import build_gateway_router

    app = FastAPI()
    app.include_router(build_gateway_router(hub.service, mark_failures=False))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://hub.test") as client:
        refused = await _forward(client, f"{URL}/v1/jobs", "pld_" + "Z" * 43)
    assert refused.status_code == 401
    assert "x-palaia-failed-attempt" not in refused.headers


# ------------------------------------------------------------ #937


async def _two_higgsfields(hub: Hub) -> None:
    for name, (key_id, secret) in (
        ("hf", ("id-plain", "secret-plain")),
        ("hf-2", ("id-second", "secret-second")),
    ):
        hub.service.create(name=name, preset="higgsfield", hosts=[API_HOST])
        hub.service.set_values(name, {"key_id": key_id, "secret": secret})
        await hub.service.set_grants(name, [Grant(kind="device", id="dev_laptop")])


async def test_the_javascript_sdk_form_names_its_credential(hub: Hub) -> None:
    await _two_higgsfields(hub)
    for name, key_id, secret in (
        ("hf", "id-plain", "secret-plain"),
        ("hf-2", "id-second", "secret-second"),
    ):
        response = await hub.forward(
            f"{URL}/echo", headers={"hf-api-key": f"palaia-{name}", "hf-secret": "palaia"}
        )
        assert response.status_code == 200, response.text
        seen = hub.api.last().headers
        assert (seen["hf-api-key"], seen["hf-secret"]) == (key_id, secret)


async def test_the_python_sdk_form_names_its_credential(hub: Hub) -> None:
    await _two_higgsfields(hub)
    response = await hub.forward(f"{URL}/echo", headers={"Authorization": "Key palaia-hf-2:palaia"})
    assert response.status_code == 200, response.text
    assert hub.api.last().headers["authorization"] == "Key id-second:secret-second"


@pytest.mark.parametrize(
    "headers",
    [
        # The secret's placeholder alone is every Higgsfield credential's.
        {"hf-secret": "palaia"},
        # Two forms naming two different credentials.
        {"hf-api-key": "palaia-hf", "Authorization": "Key palaia-hf-2:palaia"},
        # A form that is not exactly the placeholder.
        {"hf-api-key": "palaia-hf-2x", "hf-secret": "palaia"},
    ],
)
async def test_forms_that_do_not_name_one_credential_are_ambiguous(
    hub: Hub, headers: dict[str, str]
) -> None:
    await _two_higgsfields(hub)
    _refused(await hub.forward(f"{URL}/echo", headers=headers), "ambiguous")
    assert hub.api.seen == []


# ------------------------------------------------------------ #938


async def test_headers_named_in_connection_stay_behind(hub: Hub) -> None:
    await hub.higgsfield()
    response = await hub.forward(
        f"{URL}/echo",
        headers={
            "Connection": "keep-alive, X-Hop-Token",
            "X-Hop-Token": "for-the-hub-only",
            "X-Kept": "yes",
        },
    )
    assert response.status_code == 200
    seen = hub.api.last().headers
    assert "x-hop-token" not in seen
    assert seen["x-kept"] == "yes"


async def test_headers_the_service_names_in_connection_stay_behind(hub: Hub) -> None:
    """Issue #1045: the way back drops them too, from every ``Connection`` line."""
    await hub.higgsfield()
    response = await hub.forward(f"{URL}/connection-named")
    assert response.status_code == 200, response.text
    assert "x-hop-back" not in response.headers
    assert "x-hop-second" not in response.headers
    assert response.headers["x-kept"] == "yes"


@pytest.mark.parametrize("method", ["TRACE", "CONNECT", "PROPFIND", "FOO"])
async def test_only_plain_methods_carry_a_credential(hub: Hub, method: str) -> None:
    await hub.higgsfield()
    caller = Caller(kind="device", id="dev_laptop", name="laptop", via="device")
    with pytest.raises(Refusal) as refused:
        await hub.service.engine.forward(caller, method, f"{URL}/echo", [], b"")
    assert refused.value.code == "no_binding"
    assert hub.api.seen == []


# ------------------------------------------------------------ #955


async def test_a_masked_content_length_is_dropped_not_starred(hub: Hub) -> None:
    hub.service.create(name="short", preset="bearer", hosts=[API_HOST])
    hub.service.set_values("short", {"token": "12"})  # a short numeric value
    await hub.service.set_grants("short", [Grant(kind="device", id="dev_laptop")])
    response = await hub.forward(f"{URL}/big/12")
    assert response.status_code == 200
    assert "**" not in response.headers.get("content-length", "")
    assert response.content == b"x" * 12


# ------------------------------------------------------------ #965


@pytest.mark.parametrize("prefix", ["/v1//jobs", "/v1/%2Fjobs", "/v1/%2fjobs", "/v1/%5Cjobs"])
def test_a_prefix_the_gateway_could_never_match_is_refused(prefix: str) -> None:
    with pytest.raises(ValueError, match="could never match"):
        Binding(
            hosts=[API_HOST],
            path_prefixes=[prefix],
            headers=[HeaderForm(name="X-Api-Key", template="{key}")],
        )
    with pytest.raises(ValueError, match="could never match"):
        Rule(id="r1", method="*", path_prefix=prefix, action="block")


async def test_a_prefix_saved_before_the_check_still_loads(hub: Hub) -> None:
    """rc16 accepted such prefixes: the hub keeps working with them."""
    await hub.higgsfield()
    path = hub.service.store._path  # noqa: SLF001
    with sqlite3.connect(path) as conn:
        (spec,) = conn.execute("SELECT spec FROM credentials WHERE name = 'hf'").fetchone()
        data = json.loads(spec)
        data["binding"]["path_prefixes"] = ["/v1//jobs"]
        data["rules"] = [
            {"id": "r1", "method": "*", "path_prefix": "/v2//x", "action": "block", "per_day": None}
        ]
        conn.execute("UPDATE credentials SET spec = ? WHERE name = 'hf'", (json.dumps(data),))
    assert [c.name for c in hub.service.store.all()] == ["hf"]
    # Pausing re-saves the whole shape; it must not fail on the old prefix.
    paused = await hub.client.put("/api/credentials/hf/paused", json={"paused": True})
    assert paused.status_code == 200, paused.text
    assert hub.service.store.require("hf").binding.path_prefixes == ["/v1//jobs"]
    # And it still matches nothing the gateway sends.
    _refused(await hub.forward(f"{URL}/v1//jobs"), "no_binding")
    assert all(CANARY_ID not in s.headers.get("authorization", "") for s in hub.api.seen)
    assert CANARY_SECRET  # the canary is set, so a forward would have carried it
