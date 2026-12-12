"""SPEC-705 Safety 1: the canary credential never appears anywhere palaia writes.

One run through every path a device and the dashboard can take — success,
echo, refusals, upstream failures, a query-form credential, the REST
listing, the journal, the device config — with the HTTP library logging at
DEBUG. Then every response, log line, journal entry, event, error and the
hub's own files are searched for the canary in all its forms.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from palaia_hub.credentials.models import Binding, Credential, Grant, QueryForm, Rule, ValueField

from .conftest import (
    API_HOST,
    CANARY_SECRET,
    DEVICE_KEY,
    OTHER_HOST,
    WRONG_CERT_HOST,
    Hub,
    assert_no_canary,
)

pytestmark = pytest.mark.anyio


async def test_the_canary_never_leaves_the_secret_store(
    hub: Hub, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    seen: list[str] = []

    async def record(response: object) -> None:
        seen.append(f"{response.status_code} {response.headers} {response.text}")  # type: ignore[attr-defined]

    await hub.higgsfield()
    hub.service.store.create(
        Credential(
            name="maps",
            fields=[ValueField(key="key", label="Key")],
            binding=Binding(hosts=[OTHER_HOST], query=QueryForm(param="key", template="{key}")),
            grants=[Grant(kind="device", id="dev_laptop")],
        )
    )
    hub.service.set_values("maps", {"key": CANARY_SECRET})
    hub.service.create(name="wrong", preset="bearer", hosts=[WRONG_CERT_HOST])
    hub.service.set_values("wrong", {"token": CANARY_SECRET})
    await hub.service.set_grants("wrong", [Grant(kind="device", id="dev_laptop")])
    hub.service.set_rules(
        "hf",
        [
            Rule(id="r1", path_prefix="/v1/admin", action="block"),
            Rule(id="r2", path_prefix="/v1/limited", action="limit", per_day=1),
        ],
    )
    url = f"https://{API_HOST}"
    js = {"hf-api-key": "palaia-hf", "hf-secret": "palaia"}
    for response in [
        await hub.forward(f"{url}/echo", headers=js),
        await hub.forward(f"{url}/echo", headers={"Authorization": "Key palaia-hf:palaia"}),
        await hub.forward(f"{url}/split-echo", headers=js),
        await hub.forward(f"{url}/redirect"),
        await hub.forward(f"https://{OTHER_HOST}/echo?key=palaia:maps&q=1"),
        await hub.forward(f"{url}/v1/admin"),
        await hub.forward(f"{url}/v1/limited"),
        await hub.forward(f"{url}/v1/limited"),
        await hub.forward(f"https://{WRONG_CERT_HOST}/x"),
        await hub.forward(f"{url}/x", key="pld_wrong"),
        await hub.forward(f"{url}/../x"),
        await hub.client.get("/gateway/v1/config", headers={"X-Palaia-Device": DEVICE_KEY}),
        await hub.client.get("/api/credentials"),
        await hub.client.get("/api/credentials/hf"),
        await hub.client.get("/api/credentials/journal"),
        await hub.client.get("/api/credentials/hf/journal"),
        await hub.client.put(
            "/api/credentials/hf/value", json={"values": {"key_id": "x", "nope": "y"}}
        ),
        await hub.client.put(
            "/api/credentials/hf/value",
            json={"values": {"key_id": "a\nb", "secret": CANARY_SECRET}},
        ),
    ]:
        await record(response)
    # The query-form request did reach its host with the value...
    assert any(CANARY_SECRET in s.path for s in hub.api.seen)
    # ...and nothing palaia wrote carries it.
    for text in seen:
        assert_no_canary(text, "a response")
    assert_no_canary(
        "\n".join(f"{r.name} {r.getMessage()} {r.exc_text or ''}" for r in caplog.records),
        "the logs",
    )
    assert_no_canary(json.dumps([e.as_dict() for e in hub.service.store.journal()]), "the journal")
    assert_no_canary(json.dumps(hub.events), "the events")
    home: Path = hub.service.home
    for path in home.iterdir():
        if path.is_file():
            assert_no_canary(path.read_bytes().decode("latin-1"), f"the file {path.name}")


async def test_the_log_filter_lets_other_http_logging_through(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The filter mutes the gateway's own traffic only, not the hub's other calls."""
    import palaia_hub.credentials.engine  # noqa: F401 - installs the filter

    caplog.set_level(logging.INFO)
    logging.getLogger("httpx").info("HTTP Request: GET https://example.org/ 200")
    assert any("example.org" in r.getMessage() for r in caplog.records)
