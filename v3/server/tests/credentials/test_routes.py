"""SPEC-705: the cloud entry's /gateway route, the dashboard's REST surface,
the secret store's reserved names and the test seam's fence."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from palaia_hub.app import create_app
from palaia_hub.config import ConfigError, HubConfig, load_config
from palaia_hub.credentials import CredentialService
from palaia_hub.credentials.models import Grant
from palaia_hub.upstream.secrets import SecretStore

from .conftest import API_HOST, CANARY_ID, CANARY_SECRET, DEVICE_KEY, Hub, assert_no_canary

pytestmark = pytest.mark.anyio

CLOUD = {"X-Palaia-Entry": "cloud"}


@pytest.fixture
async def mode_app(hub: Hub, request: pytest.FixtureRequest) -> AsyncIterator[httpx.AsyncClient]:
    mode = request.param
    config = HubConfig(mode=mode)
    app = create_app(config, credential_service=hub.service, home=hub.service.home)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="https://hub.test") as client:
        yield client


@pytest.mark.parametrize("mode_app", ["locked"], indirect=True)
async def test_in_locked_mode_the_cloud_entry_refuses_the_gateway(
    hub: Hub, mode_app: httpx.AsyncClient
) -> None:
    await hub.higgsfield()
    headers = {**CLOUD, "X-Palaia-Device": DEVICE_KEY, "X-Palaia-Target": f"https://{API_HOST}/x"}
    response = await mode_app.get("/gateway/v1/forward", headers=headers)
    assert response.status_code == 403
    assert response.json()["error"] == "cloud_access_off"
    assert hub.api.seen == []
    # The private door (no cloud mark) still works in Locked mode.
    private = {k: v for k, v in headers.items() if k != "X-Palaia-Entry"}
    assert (await mode_app.get("/gateway/v1/forward", headers=private)).status_code == 200


@pytest.mark.parametrize("mode_app", ["cloud"], indirect=True)
async def test_in_cloud_mode_a_device_outside_uses_its_credential_through_the_cloud_entry(
    hub: Hub, mode_app: httpx.AsyncClient
) -> None:
    await hub.higgsfield()
    headers = {**CLOUD, "X-Palaia-Device": DEVICE_KEY, "X-Palaia-Target": f"https://{API_HOST}/x"}
    response = await mode_app.post("/gateway/v1/forward", headers=headers, content=b"{}")
    assert response.status_code == 200, response.text
    assert hub.api.last().headers["authorization"] == f"Key {CANARY_ID}:{CANARY_SECRET}"
    assert_no_canary(response.text, "the cloud entry's answer")
    config = await mode_app.get(
        "/gateway/v1/config", headers={**CLOUD, "X-Palaia-Device": DEVICE_KEY}
    )
    assert config.status_code == 200


@pytest.mark.parametrize("mode_app", ["cloud"], indirect=True)
async def test_in_cloud_mode_a_request_without_a_device_key_is_refused_before_matching(
    hub: Hub, mode_app: httpx.AsyncClient
) -> None:
    await hub.higgsfield()
    headers = {**CLOUD, "X-Palaia-Target": f"https://{API_HOST}/x"}
    response = await mode_app.get("/gateway/v1/forward", headers=headers)
    assert response.status_code == 401
    assert response.headers["x-palaia-gateway"] == "refused"
    assert response.json()["error"] == "unauthenticated"
    assert hub.api.seen == [] and hub.service.store.journal() == []


@pytest.mark.parametrize("mode_app", ["cloud"], indirect=True)
async def test_the_cloud_entry_still_refuses_the_credentials_admin_surface(
    hub: Hub, mode_app: httpx.AsyncClient
) -> None:
    response = await mode_app.get("/api/credentials", headers=CLOUD)
    assert response.status_code == 404


@pytest.mark.parametrize("mode", ["locked", "cloud", "open"])
def test_the_test_seam_is_refused_from_config_in_every_mode(mode: str, tmp_path: Path) -> None:
    """A test target copied into a real hub's config.yaml must never take effect.

    The seam exists only as a keyword of ``build_production_app``, passed by
    the test entry point (``tests/credentials/seam_hub.py``); ``palaia
    serve`` refuses to start with it in its configuration.
    """
    seam = {"host_overrides": {API_HOST: "127.0.0.1:1"}, "extra_ca_file": "/tmp/ca.pem"}
    with pytest.raises(ValidationError, match="credential_gateway_test"):
        HubConfig(mode=mode, credential_gateway_test=seam)
    (tmp_path / "config.yaml").write_text(
        f"mode: {mode}\ncredential_gateway_test:\n  host_overrides:\n    {API_HOST}: 127.0.0.1:1\n"
    )
    with pytest.raises(ConfigError, match="credential_gateway_test"):
        load_config(tmp_path, create_if_missing=False)


# ------------------------------------------------------------ the dashboard surface


async def test_the_first_credential_needs_a_backup_password(hub: Hub) -> None:
    hub.password[0] = False
    response = await hub.client.post(
        "/api/credentials", json={"name": "github", "preset": "bearer", "hosts": ["api.github.com"]}
    )
    assert response.status_code == 409
    assert "/settings/backups" in response.json()["detail"]
    assert hub.service.store.all() == []
    overview = (await hub.client.get("/api/credentials")).json()
    assert overview["backup_password_set"] is False


async def test_a_value_cannot_be_saved_without_a_backup_password(hub: Hub) -> None:
    await hub.client.post(
        "/api/credentials", json={"name": "github", "preset": "bearer", "hosts": ["api.github.com"]}
    )
    hub.password[0] = False
    response = await hub.client.put(
        "/api/credentials/github/value", json={"values": {"token": CANARY_SECRET}}
    )
    assert response.status_code == 409
    assert hub.service.store.require("github").value_set_at is None


async def test_the_dashboard_creates_sets_the_value_grants_and_never_reads_it_back(
    hub: Hub,
) -> None:
    created = await hub.client.post(
        "/api/credentials",
        json={
            "name": "hf",
            "preset": "higgsfield",
            "purpose": "Video jobs.",
            "hosts": [API_HOST],
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["has_value"] is False and body["grants"] == []
    assert [e["name"] for e in body["env"]] == [
        "HF_KEY",
        "HF_CREDENTIALS",
        "HF_API_KEY",
        "HF_API_SECRET",
    ]
    stored = await hub.client.put(
        "/api/credentials/hf/value", json={"values": {"key_id": CANARY_ID, "secret": CANARY_SECRET}}
    )
    assert stored.status_code == 200 and stored.json()["has_value"] is True
    granted = await hub.client.put(
        "/api/credentials/hf/grants", json={"grants": [{"kind": "device", "id": "dev_laptop"}]}
    )
    assert granted.json()["grants"] == [{"kind": "device", "id": "dev_laptop", "generation": None}]
    unknown = await hub.client.put(
        "/api/credentials/hf/grants", json={"grants": [{"kind": "device", "id": "dev_nobody"}]}
    )
    assert unknown.status_code == 422
    listing = await hub.client.get("/api/credentials")
    assert [d["id"] for d in listing.json()["devices"]] == ["dev_laptop", "dev_server"]
    for response in (created, stored, granted, listing):
        assert_no_canary(response.text, "a REST response")
    # Replacing is the only edit, and it takes every value at once.
    half = await hub.client.put("/api/credentials/hf/value", json={"values": {"key_id": "new"}})
    assert half.status_code == 422
    assert (await hub.forward(f"https://{API_HOST}/x")).status_code == 200
    assert hub.api.last().headers["authorization"] == f"Key {CANARY_ID}:{CANARY_SECRET}"


async def test_rules_paused_and_delete_through_the_dashboard(hub: Hub) -> None:
    await hub.higgsfield()
    rules = await hub.client.put(
        "/api/credentials/hf/rules",
        json={
            "rules": [{"method": "post", "path_prefix": "/v1/", "action": "limit", "per_day": 5}]
        },
    )
    assert rules.status_code == 200, rules.text
    assert rules.json()["rules"][0] | {"used_today": 0} == {
        "id": "r1",
        "method": "POST",
        "path_prefix": "/v1/",
        "action": "limit",
        "per_day": 5,
        "used_today": 0,
    }
    bad = await hub.client.put("/api/credentials/hf/rules", json={"rules": [{"action": "limit"}]})
    assert bad.status_code == 422
    paused = await hub.client.put("/api/credentials/hf/paused", json={"paused": True})
    assert paused.json()["paused"] is True
    assert (await hub.client.delete("/api/credentials/hf")).status_code == 204
    assert hub.service.store.get("hf") is None
    # Its values are gone from the secret store too.
    assert hub.secrets.credential_value_fields("hf") == set()


@pytest.mark.parametrize(
    "body",
    [
        {"name": "Bad Name", "preset": "bearer", "hosts": ["api.github.com"]},
        {"name": "x", "preset": "bearer", "hosts": ["https://api.github.com/"]},
        {"name": "x", "preset": "bearer", "hosts": ["*.github.com"]},
        {"name": "x", "preset": "bearer", "hosts": ["10.0.0.1"]},
        {"name": "x", "preset": "bearer", "hosts": ["api.github.com"], "env": ["PATH"]},
        {"name": "x", "preset": "nope", "hosts": ["api.github.com"]},
        {"name": "x", "preset": "header", "hosts": ["a.b.c"], "header_name": "Host"},
        {"name": "x", "preset": "bearer", "hosts": ["a.b.c"], "path_prefixes": ["/v1/../x"]},
    ],
)
async def test_bad_shapes_are_refused_in_plain_words(hub: Hub, body: dict[str, object]) -> None:
    response = await hub.client.post("/api/credentials", json=body)
    assert response.status_code == 422, response.text
    assert hub.service.store.all() == []


# ------------------------------------------------------------ the secret store's own table


def test_credential_values_are_out_of_reach_of_the_ordinary_secret_api(tmp_path: Path) -> None:
    store = SecretStore(tmp_path)
    try:
        store.put_credential_values("hf", {"key_id": CANARY_ID, "secret": CANARY_SECRET})
        store.put("github-token", "plain")
        assert [s.name for s in store.names()] == ["github-token"]
        # No ordinary name reaches a credential value, whatever it looks like.
        for name in ("hf", "hf.secret", "palaia.credential.hf.secret", "credential_values"):
            assert store.get(name) is None
            assert store.info(name) is None
            assert store.delete(name) is False
        store.put("palaia.credential.hf.secret", "overwrite")
        assert store.get("palaia.credential.hf.secret") == "overwrite"
        assert store.delete("palaia.credential.hf.secret") is True
        assert store.credential_values("hf", ["key_id", "secret"]) == {
            "key_id": CANARY_ID,
            "secret": CANARY_SECRET,
        }
        assert store.credential_values("github-token", ["value"]) is None
    finally:
        store.close()


async def test_granting_a_profile_asks_for_its_rebuild(hub: Hub) -> None:
    rebuilt: list[set[str]] = []

    async def changed(paths: set[str]) -> None:
        rebuilt.append(paths)

    hub.service.on_profiles_changed = changed
    await hub.higgsfield(grant_device=None)
    default = Grant(kind="profile", id="default", generation="gen-default")
    await hub.service.set_grants("hf", [default])
    await hub.service.set_grants("hf", [default])
    await hub.service.set_grants("hf", [Grant(kind="device", id="dev_laptop")])
    assert rebuilt == [{"default"}, {"default"}]
    assert isinstance(hub.service, CredentialService)


async def test_the_real_backup_password_check_gates_the_first_credential(tmp_path: Path) -> None:
    """W1's ``backup_crypto.password_is_set``, not a stand-in."""
    from palaia_hub import backup_crypto

    from .conftest import FakeDevices

    secrets = SecretStore(tmp_path)
    service = CredentialService(tmp_path, secrets, devices=FakeDevices())
    try:
        assert service.backup_password_ready() is False
        with pytest.raises(Exception, match="backup password"):
            service.create(name="github", preset="bearer", hosts=["api.github.com"])
        backup_crypto.set_password(tmp_path, "a long backup password 42")
        assert service.backup_password_ready() is True
        service.create(name="github", preset="bearer", hosts=["api.github.com"])
        service.set_values("github", {"token": CANARY_SECRET})
        assert service.store.require("github").value_set_at is not None
    finally:
        await service.aclose()
        secrets.close()
