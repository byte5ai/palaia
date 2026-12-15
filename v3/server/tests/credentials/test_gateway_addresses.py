"""Issue #933: a bound host name never takes a credential into the private network.

Whoever controls a bound name's DNS chooses its address. The gateway checks
every address a name resolves to and connects to exactly the one it checked;
a private one only for a credential the owner allowed there. Numeric
spellings of an address are no host names, and an explicit port 0 is not
the default port.

The fake DNS answers here (``TestSeam.resolve``) go through the same check
as the system resolver's; only the seam's ``host_overrides`` stand-ins are
exempt, and these tests use none.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from palaia_hub.credentials import TestSeam as Seam
from palaia_hub.credentials.addresses import (
    CheckedBackend,
    PrivateAddress,
    is_address_literal,
    is_public,
)
from palaia_hub.credentials.engine import parse_target
from palaia_hub.credentials.models import Binding, HeaderForm

from .conftest import API_HOST, CANARY_SECRET, FakeApi, Hub, TlsFiles, make_hub

pytestmark = pytest.mark.anyio

URL = f"https://{API_HOST}"
PUBLIC = "93.184.215.14"


@pytest.fixture
def answers() -> dict[str, list[tuple[str, int]]]:
    """The fake DNS: host → addresses, changed by each test."""
    return {}


@pytest.fixture
async def dns_hub(
    tmp_path: Path, fake_api: FakeApi, test_ca: TlsFiles, answers: dict[str, list[tuple[str, int]]]
) -> AsyncIterator[Hub]:
    seam = Seam(resolve=answers, extra_ca_file=test_ca.ca_file)
    async with make_hub(tmp_path / "home", fake_api, seam) as made:
        yield made


def _refused(response: httpx.Response, code: str) -> dict[str, str]:
    assert response.status_code >= 400, response.text
    assert response.headers.get("x-palaia-gateway") in ("refused", "error"), response.headers
    body: dict[str, str] = response.json()
    assert body["error"] == code, response.text
    return body


async def test_a_name_resolving_to_a_private_address_gets_no_credential(
    dns_hub: Hub, answers: dict[str, list[tuple[str, int]]]
) -> None:
    answers[API_HOST] = [("127.0.0.1", dns_hub.api.port)]
    await dns_hub.higgsfield()
    body = _refused(await dns_hub.forward(f"{URL}/echo"), "no_binding")
    assert "private network" in body["message"]
    assert "127.0.0.1" not in body["message"]  # the inner address is not told
    assert dns_hub.api.seen == [], "the private service was reached"


@pytest.mark.parametrize(
    "addresses",
    [
        ["10.1.2.3"],
        ["192.168.1.20"],
        ["100.100.1.1"],  # shared address space: tailnets
        ["169.254.169.254"],  # cloud metadata
        ["::1"],
        ["fd00::5"],
        ["::ffff:127.0.0.1"],  # IPv4 in IPv6 clothing
        ["2002:7f00:1::"],  # 6to4 around 127.0.0.1
        ["64:ff9b::a00:1"],  # NAT64 around 10.0.0.1
        [PUBLIC, "127.0.0.1"],  # one bad answer among good ones
    ],
)
async def test_every_private_answer_is_refused(
    dns_hub: Hub, answers: dict[str, list[tuple[str, int]]], addresses: list[str]
) -> None:
    answers[API_HOST] = [(a, dns_hub.api.port) for a in addresses]
    await dns_hub.higgsfield()
    _refused(await dns_hub.forward(f"{URL}/echo"), "no_binding")
    assert dns_hub.api.seen == []


async def test_the_owner_can_allow_their_own_service(
    dns_hub: Hub, answers: dict[str, list[tuple[str, int]]]
) -> None:
    answers[API_HOST] = [("127.0.0.1", dns_hub.api.port)]
    await dns_hub.higgsfield()
    dns_hub.service.update("hf", private_network=True)
    response = await dns_hub.forward(f"{URL}/echo")
    assert response.status_code == 200, response.text
    assert CANARY_SECRET in dns_hub.api.last().headers["authorization"]


async def test_a_connection_allowed_for_one_credential_is_not_reused_by_another(
    dns_hub: Hub, answers: dict[str, list[tuple[str, int]]]
) -> None:
    """Two credentials on one host: only the one allowed there reaches it."""
    answers[API_HOST] = [("127.0.0.1", dns_hub.api.port)]
    await dns_hub.higgsfield("own", path_prefixes=["/v1/"])
    dns_hub.service.update("own", private_network=True)
    await dns_hub.higgsfield("strict", path_prefixes=["/v2/"])
    assert (await dns_hub.forward(f"{URL}/v1/echo")).status_code == 200
    _refused(await dns_hub.forward(f"{URL}/v2/echo"), "no_binding")
    assert [s.path for s in dns_hub.api.seen] == ["/v1/echo"]


async def test_the_address_checked_is_the_address_connected_to() -> None:
    """One lookup per connection, and the connection goes to its answer.

    A resolver that answers differently the second time (DNS rebinding)
    never gets asked twice for one connection.
    """
    calls: list[str] = []

    async def resolve(host: str, port: int) -> list[tuple[str, int]]:
        calls.append(host)
        return [(PUBLIC, port)] if len(calls) == 1 else [("127.0.0.1", port)]

    backend = CheckedBackend(allow_private=False, resolve=resolve)
    assert await backend.addresses("api.example.com", 443) == [(PUBLIC, 443)]
    with pytest.raises(PrivateAddress):
        await backend.addresses("api.example.com", 443)
    assert len(calls) == 2


async def test_an_explicit_port_zero_is_not_the_default_port(hub: Hub) -> None:
    await hub.higgsfield()
    _refused(await hub.forward(f"https://{API_HOST}:0/echo"), "no_binding")
    assert hub.api.seen == []
    assert parse_target(f"https://{API_HOST}:0/x").port == 0


@pytest.mark.parametrize(
    "host",
    ["0x7f.0x0.0x0.0x1", "0x7f.1", "0177.0.0.1", "2130706433", "127.1", "0x7f000001"],
)
def test_a_numeric_spelling_of_an_address_is_no_host_name(host: str) -> None:
    assert is_address_literal(host)
    with pytest.raises(ValueError, match="host name"):
        Binding(hosts=[host], headers=[HeaderForm(name="X-Api-Key", template="{key}")])


def test_real_host_names_are_still_host_names() -> None:
    for host in ("api.higgsfield.ai", "0x7f.example.com", "api-2.example.co.uk"):
        assert not is_address_literal(host)
        Binding(hosts=[host], headers=[HeaderForm(name="X-Api-Key", template="{key}")])


@pytest.mark.parametrize(
    ("address", "public"),
    [
        (PUBLIC, True),
        ("2606:4700::1111", True),
        ("127.0.0.1", False),
        ("0.0.0.0", False),
        ("224.0.0.1", False),
        ("255.255.255.255", False),
        ("fe80::1%eth0", False),
        ("::ffff:93.184.215.14", True),
        ("not an address", False),
    ],
)
def test_what_counts_as_public(address: str, public: bool) -> None:
    assert is_public(address) is public
