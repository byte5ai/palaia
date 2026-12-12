"""SPEC-705: the gateway's seven steps, end to end against a fake HTTPS API.

Every request goes the real way: ``/gateway/v1/forward`` with a device key,
the hub's gateway, TLS with certificate check to the fake API, and back.
The fake API records what it received, so each test can say what reached
the provider — the real value — and what reached the caller — never it.
"""

from __future__ import annotations

import json

import pytest

from palaia_hub.credentials.models import (
    Binding,
    Credential,
    Grant,
    HeaderForm,
    QueryForm,
    Rule,
    ValueField,
)

from .conftest import (
    API_HOST,
    CANARY_ID,
    CANARY_SECRET,
    DEVICE_KEY,
    OTHER_DEVICE_KEY,
    OTHER_HOST,
    WRONG_CERT_HOST,
    Hub,
    assert_no_canary,
)

pytestmark = pytest.mark.anyio

URL = f"https://{API_HOST}"
REAL_PAIR = f"{CANARY_ID}:{CANARY_SECRET}"


def _refused(response: object, code: str) -> dict[str, object]:
    assert response.status_code >= 400, response.text  # type: ignore[attr-defined]
    header = response.headers.get("x-palaia-gateway")  # type: ignore[attr-defined]
    assert header in ("refused", "error"), response.headers  # type: ignore[attr-defined]
    body = response.json()  # type: ignore[attr-defined]
    assert body["error"] == code, body
    return body  # type: ignore[no-any-return]


# ------------------------------------------------------------ insertion (step 4)


async def test_the_python_sdk_form_reaches_the_api_with_the_real_value(hub: Hub) -> None:
    """Higgsfield's Python SDK sends ``Authorization: Key <HF_KEY>``."""
    await hub.higgsfield()
    response = await hub.forward(
        f"{URL}/v1/jobs?x=1",
        method="POST",
        headers={"Authorization": "Key palaia-hf:palaia", "Content-Type": "application/json"},
        content=b'{"prompt": "a cat"}',
    )
    assert response.status_code == 200, response.text
    seen = hub.api.last()
    assert seen.headers["authorization"] == f"Key {REAL_PAIR}"
    assert seen.method == "POST" and seen.path == "/v1/jobs?x=1"
    assert seen.body == b'{"prompt": "a cat"}'
    assert seen.host == API_HOST
    # The JavaScript form was not there, so it is not added.
    assert "hf-api-key" not in seen.headers and "hf-secret" not in seen.headers
    assert not any(k.startswith("x-palaia-") for k in seen.headers)
    assert_no_canary(response.text + str(response.headers), "the response")


async def test_the_javascript_sdk_form_reaches_the_api_with_the_real_values(hub: Hub) -> None:
    """Higgsfield's JavaScript SDK sends the halves as ``hf-api-key``/``hf-secret``."""
    await hub.higgsfield()
    response = await hub.forward(
        f"{URL}/v1/jobs",
        headers={"hf-api-key": "palaia-hf", "hf-secret": "palaia"},
    )
    assert response.status_code == 200, response.text
    seen = hub.api.last()
    assert seen.headers["hf-api-key"] == CANARY_ID
    assert seen.headers["hf-secret"] == CANARY_SECRET
    # Only the form the request uses; no second credential header.
    assert "authorization" not in seen.headers


async def test_without_any_form_the_default_form_is_inserted(hub: Hub) -> None:
    await hub.higgsfield()
    response = await hub.forward(f"{URL}/v1/status")
    assert response.status_code == 200
    assert hub.api.last().headers["authorization"] == f"Key {REAL_PAIR}"


async def test_the_hubs_proxy_headers_do_not_reach_the_api(hub: Hub) -> None:
    await hub.higgsfield()
    await hub.forward(
        f"{URL}/v1/status",
        headers={"X-Forwarded-For": "203.0.113.7", "X-Real-IP": "203.0.113.7", "X-Trace": "kept"},
    )
    seen = hub.api.last().headers
    assert "x-forwarded-for" not in seen and "x-real-ip" not in seen
    assert seen["x-trace"] == "kept"


async def test_an_incoming_copy_of_the_header_never_reaches_the_api(hub: Hub) -> None:
    await hub.higgsfield()
    await hub.forward(f"{URL}/v1/status", headers={"Authorization": "Key attacker:chosen"})
    assert hub.api.last().headers["authorization"] == f"Key {REAL_PAIR}"
    assert "attacker" not in json.dumps(hub.api.last().headers)


async def test_a_query_form_replaces_its_parameter(hub: Hub) -> None:
    hub.service.store.create(
        Credential(
            name="maps",
            fields=[ValueField(key="key", label="Key")],
            binding=Binding(hosts=[API_HOST], query=QueryForm(param="key", template="{key}")),
            grants=[Grant(kind="device", id="dev_laptop")],
        )
    )
    hub.service.set_values("maps", {"key": CANARY_SECRET})
    response = await hub.forward(f"{URL}/geo?key=palaia:maps&q=berlin")
    assert response.status_code == 200
    assert hub.api.last().path == f"/geo?q=berlin&key={CANARY_SECRET}"
    assert_no_canary(response.text, "the response")


# ------------------------------------------------------------ echoes (step 6)


async def test_an_echoed_value_is_masked_in_body_and_headers(hub: Hub) -> None:
    await hub.higgsfield()
    response = await hub.forward(
        f"{URL}/echo", headers={"hf-api-key": "palaia-hf", "hf-secret": "palaia"}
    )
    assert response.status_code == 200
    echoed = response.json()["headers"]
    assert set(echoed["hf-secret"]) == {"*"} and len(echoed["hf-secret"]) == len(CANARY_SECRET)
    assert set(response.headers["x-echo-b64"]) == {"*"}
    assert int(response.headers["content-length"]) == len(response.content)
    assert_no_canary(response.text + str(response.headers), "the echo")


async def test_an_echo_split_across_chunks_is_masked(hub: Hub) -> None:
    await hub.higgsfield()
    response = await hub.forward(
        f"{URL}/split-echo", headers={"hf-api-key": "palaia-hf", "hf-secret": "palaia"}
    )
    assert response.status_code == 200
    assert response.text == "start-" + "*" * len(CANARY_SECRET) + "-end"


# ------------------------------------------------------------ redirects (step 5)


async def test_a_redirect_is_returned_and_never_followed(hub: Hub) -> None:
    await hub.higgsfield()
    response = await hub.forward(f"{URL}/redirect")
    assert response.status_code == 302
    assert response.headers["location"] == f"https://{OTHER_HOST}/collect?from=redirect"
    # Exactly one request reached the fake API: the bound one, not the target.
    assert [s.host for s in hub.api.seen] == [API_HOST]


async def test_following_the_redirect_to_another_host_carries_nothing(hub: Hub) -> None:
    await hub.higgsfield()
    await hub.forward(f"{URL}/redirect")
    # The device program follows the redirect itself; the other host is not
    # bound, so the gateway refuses it and nothing is sent there.
    response = await hub.forward(f"https://{OTHER_HOST}/collect?from=redirect")
    _refused(response, "no_binding")
    assert [s.host for s in hub.api.seen] == [API_HOST]


# ------------------------------------------------------------ binding (step 2)


@pytest.mark.parametrize(
    "url",
    [
        f"http://{API_HOST}/v1/jobs",  # not https
        f"https://{API_HOST}:8443/v1/jobs",  # another port
        f"https://{OTHER_HOST}/v1/jobs",  # another host
        f"https://evil.{API_HOST}/v1/jobs",  # not the exact name
        f"https://{API_HOST}/v1/../admin",  # dot segments
        f"https://{API_HOST}/v1/%2e%2e/admin",  # encoded dot segments
        f"https://{API_HOST}/v1/a%2fb",  # an encoded slash
        f"https://user:pass@{API_HOST}/v1/jobs",  # userinfo
    ],
)
async def test_anything_outside_the_binding_is_refused_and_not_sent(hub: Hub, url: str) -> None:
    await hub.higgsfield(path_prefixes=["/v1/"])
    response = await hub.forward(url)
    _refused(response, "no_binding")
    assert hub.api.seen == []


async def test_a_path_outside_the_bound_prefixes_is_refused(hub: Hub) -> None:
    await hub.higgsfield(path_prefixes=["/v1/"])
    _refused(await hub.forward(f"{URL}/v2/jobs"), "no_binding")
    _refused(await hub.forward(f"{URL}/v1x"), "no_binding")
    assert hub.api.seen == []
    assert (await hub.forward(f"{URL}/v1/jobs")).status_code == 200


async def test_the_longest_path_prefix_wins(hub: Hub) -> None:
    await hub.higgsfield("general")
    hub.service.create(
        name="uploads", preset="bearer", hosts=[API_HOST], path_prefixes=["/v1/uploads/"]
    )
    hub.service.set_values("uploads", {"token": "upload-token-123"})
    await hub.service.set_grants("uploads", [Grant(kind="device", id="dev_laptop")])
    await hub.forward(f"{URL}/v1/uploads/file")
    assert hub.api.last().headers["authorization"] == "Bearer upload-token-123"
    await hub.forward(f"{URL}/v1/jobs")
    assert hub.api.last().headers["authorization"] == f"Key {REAL_PAIR}"


async def test_two_equal_matches_are_ambiguous_unless_a_placeholder_decides(hub: Hub) -> None:
    for name, token in (("one", "token-one-1111"), ("two", "token-two-2222")):
        hub.service.create(name=name, preset="bearer", hosts=[API_HOST])
        hub.service.set_values(name, {"token": token})
        await hub.service.set_grants(name, [Grant(kind="device", id="dev_laptop")])
    _refused(await hub.forward(f"{URL}/x"), "ambiguous")
    assert hub.api.seen == []
    response = await hub.forward(f"{URL}/x", headers={"Authorization": "Bearer palaia:two"})
    assert response.status_code == 200
    assert hub.api.last().headers["authorization"] == "Bearer token-two-2222"


# ------------------------------------------------------------ grants (step 1)


async def test_a_device_without_a_grant_is_refused(hub: Hub) -> None:
    await hub.higgsfield()  # granted to the laptop only
    response = await hub.forward(f"{URL}/v1/jobs", key=OTHER_DEVICE_KEY)
    _refused(response, "not_granted")
    assert hub.api.seen == []


async def test_a_new_credential_is_granted_to_nobody(hub: Hub) -> None:
    await hub.higgsfield(grant_device=None)
    _refused(await hub.forward(f"{URL}/v1/jobs"), "not_granted")
    assert hub.service.store.require("hf").grants == []
    assert hub.api.seen == []


async def test_a_revoked_device_key_is_refused_at_once(hub: Hub) -> None:
    await hub.higgsfield()
    assert (await hub.forward(f"{URL}/v1/jobs")).status_code == 200
    hub.devices.revoke(DEVICE_KEY)
    response = await hub.forward(f"{URL}/v1/jobs")
    assert response.status_code == 401
    _refused(response, "unauthenticated")
    assert len(hub.api.seen) == 1


@pytest.mark.parametrize("key", [None, "", "pld_unknown", "Bearer something"])
async def test_without_a_valid_device_key_nothing_is_matched_or_journaled(
    hub: Hub, key: str | None
) -> None:
    await hub.higgsfield()
    response = await hub.forward(f"{URL}/v1/jobs", key=key)
    assert response.status_code == 401
    _refused(response, "unauthenticated")
    assert hub.api.seen == []
    # Refused before any credential was looked at: no journal entry names one.
    assert hub.service.store.journal() == []
    assert hub.events[-1] == (
        "credential.refused",
        {"credential": "", "reason": "unauthenticated", "method": "GET", "host": API_HOST},
    )


async def test_a_used_device_is_touched(hub: Hub) -> None:
    await hub.higgsfield()
    await hub.forward(f"{URL}/v1/jobs")
    assert hub.devices.touched == ["dev_laptop"]


# ------------------------------------------------------------ rules (step 3)


async def test_a_blocked_path_is_refused(hub: Hub) -> None:
    await hub.higgsfield()
    hub.service.set_rules(
        "hf", [Rule(id="r1", method="DELETE", path_prefix="/v1/", action="block")]
    )
    response = await hub.forward(f"{URL}/v1/jobs/7", method="DELETE")
    body = _refused(response, "rule_blocked")
    assert body["dashboard_url"]
    assert hub.api.seen == []
    # Another method on the same path is not blocked.
    assert (await hub.forward(f"{URL}/v1/jobs/7")).status_code == 200


async def test_the_most_specific_rule_decides(hub: Hub) -> None:
    await hub.higgsfield()
    hub.service.set_rules(
        "hf",
        [
            Rule(id="r1", path_prefix="/", action="block"),
            Rule(id="r2", method="GET", path_prefix="/v1/status", action="allow"),
        ],
    )
    assert (await hub.forward(f"{URL}/v1/status")).status_code == 200
    _refused(await hub.forward(f"{URL}/v1/jobs"), "rule_blocked")


async def test_the_request_after_the_daily_limit_is_refused_with_a_link(hub: Hub) -> None:
    await hub.higgsfield()
    hub.service.set_rules(
        "hf", [Rule(id="r1", method="POST", path_prefix="/v1/jobs", action="limit", per_day=2)]
    )
    for _ in range(2):
        response = await hub.forward(f"{URL}/v1/jobs", method="POST", content=b"{}")
        assert response.status_code == 200
    response = await hub.forward(f"{URL}/v1/jobs", method="POST", content=b"{}")
    assert response.status_code == 429
    body = _refused(response, "daily_limit")
    assert "settings/credentials" in str(body["dashboard_url"])
    assert len(hub.api.seen) == 2
    # Other paths are not counted against it.
    assert (await hub.forward(f"{URL}/v1/status")).status_code == 200


async def test_a_paused_credential_refuses_everything(hub: Hub) -> None:
    await hub.higgsfield()
    hub.service.set_paused("hf", True)
    for method in ("GET", "POST", "DELETE"):
        _refused(await hub.forward(f"{URL}/v1/jobs", method=method), "paused")
    assert hub.api.seen == []
    hub.service.set_paused("hf", False)
    assert (await hub.forward(f"{URL}/v1/jobs")).status_code == 200


async def test_a_credential_without_its_value_is_not_sent(hub: Hub) -> None:
    hub.service.create(name="empty", preset="bearer", hosts=[API_HOST])
    await hub.service.set_grants("empty", [Grant(kind="device", id="dev_laptop")])
    _refused(await hub.forward(f"{URL}/x"), "no_value")
    assert hub.api.seen == []


# ------------------------------------------------------------ sizes and streaming


async def test_a_body_over_the_limit_is_refused_before_sending(hub: Hub) -> None:
    await hub.higgsfield(size_limit_mb=1)
    response = await hub.forward(f"{URL}/v1/upload", method="PUT", content=b"x" * (1024 * 1024 + 1))
    assert response.status_code == 413
    _refused(response, "too_large")
    assert hub.api.seen == []


async def test_a_large_response_streams_through_whole(hub: Hub) -> None:
    await hub.higgsfield()
    size = 5 * 1024 * 1024 + 17
    response = await hub.forward(f"{URL}/big/{size}")
    assert response.status_code == 200
    assert len(response.content) == size
    entry = hub.service.store.journal()[0]
    assert entry.bytes_received == size and entry.outcome == "used"


async def test_a_large_upload_streams_through_whole(hub: Hub) -> None:
    await hub.higgsfield()
    payload = b"y" * (3 * 1024 * 1024)
    response = await hub.forward(f"{URL}/v1/upload", method="PUT", content=payload)
    assert response.status_code == 200
    assert hub.api.last().body == payload
    assert hub.service.store.journal()[0].bytes_sent == len(payload)


# ------------------------------------------------------------ upstream failures


async def test_an_untrusted_certificate_gets_no_credential(hub: Hub) -> None:
    hub.service.create(name="wrong", preset="bearer", hosts=[WRONG_CERT_HOST])
    hub.service.set_values("wrong", {"token": CANARY_SECRET})
    await hub.service.set_grants("wrong", [Grant(kind="device", id="dev_laptop")])
    response = await hub.forward(f"https://{WRONG_CERT_HOST}/x")
    assert response.status_code == 502
    assert response.headers["x-palaia-gateway"] == "error"
    assert response.json()["error"] == "upstream_tls"
    assert hub.api.seen == []
    assert_no_canary(response.text, "the TLS error")


async def test_an_unreachable_host_is_reported(hub: Hub) -> None:
    hub.service.create(name="down", preset="bearer", hosts=["down.fake.test"])
    hub.service.set_values("down", {"token": CANARY_SECRET})
    await hub.service.set_grants("down", [Grant(kind="device", id="dev_laptop")])
    # No override for this host and no DNS for .test: the connection fails.
    response = await hub.forward("https://down.fake.test/x")
    assert response.status_code == 502
    assert response.json()["error"] == "upstream_unreachable"
    assert_no_canary(response.text, "the connection error")


# ------------------------------------------------------------ journal and events (step 7)


async def test_every_use_and_refusal_is_journaled_and_published(hub: Hub) -> None:
    await hub.higgsfield()
    hub.service.set_rules("hf", [Rule(id="r1", path_prefix="/v1/admin", action="block")])
    await hub.forward(f"{URL}/v1/jobs?secret=q", method="POST", content=b"{}")
    await hub.forward(f"{URL}/v1/admin")
    used, refused = reversed(hub.service.store.journal())
    assert (used.credential, used.caller_id, used.method, used.host, used.path, used.status) == (
        "hf",
        "dev_laptop",
        "POST",
        API_HOST,
        "/v1/jobs",
        200,
    )
    assert used.outcome == "used" and used.via == "device" and used.bytes_sent == 2
    assert (refused.outcome, refused.reason, refused.status) == ("refused", "rule_blocked", None)
    names = [name for name, _ in hub.events]
    assert names == ["credential.used", "credential.refused"]
    assert hub.events[0][1]["path"] == "/v1/jobs"  # never the query
    assert "secret=q" not in json.dumps(hub.events)


# ------------------------------------------------------------ the device's config


async def test_the_config_names_granted_credentials_and_their_hosts(hub: Hub) -> None:
    await hub.higgsfield()
    hub.service.create(name="private", preset="bearer", hosts=["private.fake.test"])
    response = await hub.client.get("/gateway/v1/config", headers={"X-Palaia-Device": DEVICE_KEY})
    assert response.status_code == 200
    config = response.json()
    assert config["device"] == {"id": "dev_laptop", "name": "laptop"}
    assert config["intercept_hosts"] == [API_HOST]
    [credential] = config["credentials"]
    assert credential["name"] == "hf" and credential["hosts"] == [API_HOST]
    assert credential["env"] == {
        "HF_KEY": "palaia-hf:palaia",
        "HF_CREDENTIALS": "palaia-hf:palaia",
        "HF_API_KEY": "palaia-hf",
        "HF_API_SECRET": "palaia",
    }
    assert config["version"]
    assert_no_canary(response.text, "the device config")


async def test_the_placeholders_split_the_way_the_sdks_split_them() -> None:
    """``@higgsfield/client`` 0.2.6 accepts HF_KEY only with exactly two parts."""
    from palaia_hub.credentials.presets import PRESETS

    env = {e.name: e.placeholder for e in PRESETS["higgsfield"].env("my-hf")}
    for name in ("HF_KEY", "HF_CREDENTIALS"):
        assert len(env[name].split(":")) == 2, env[name]
    assert f"{env['HF_API_KEY']}:{env['HF_API_SECRET']}" == env["HF_KEY"]


async def test_the_config_needs_a_device_key(hub: Hub) -> None:
    await hub.higgsfield()
    response = await hub.client.get("/gateway/v1/config")
    assert response.status_code == 401
    _refused(response, "unauthenticated")


async def test_the_config_version_changes_with_the_grants(hub: Hub) -> None:
    await hub.higgsfield()
    headers = {"X-Palaia-Device": DEVICE_KEY}
    first = (await hub.client.get("/gateway/v1/config", headers=headers)).json()["version"]
    hub.service.create(name="more", preset="bearer", hosts=["more.fake.test"])
    await hub.service.set_grants("more", [Grant(kind="device", id="dev_laptop")])
    second = (await hub.client.get("/gateway/v1/config", headers=headers)).json()
    assert second["version"] != first
    assert second["intercept_hosts"] == [API_HOST, "more.fake.test"]


async def test_header_forms_are_checked() -> None:
    with pytest.raises(ValueError):
        HeaderForm(name="Host", template="{key}")
    with pytest.raises(ValueError):
        HeaderForm(name="X-Palaia-Device", template="{key}")
