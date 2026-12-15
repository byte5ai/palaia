"""Issue #942: a credential's environment name never takes over a variable palaia needs.

``palaia run`` sets the proxy and trust variables itself (``SSL_CERT_FILE``,
``CURL_HOME``, ``HTTPS_PROXY`` …). A credential whose placeholder went into
one of them broke the program's TLS or sent its requests past palaia. The
hub refuses such names when the owner saves them, in any case; one saved
before still loads (the device program leaves it out, ``run.Reserved``).
"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import pytest

from palaia_hub.credentials.models import RESERVED_ENV, EnvVar
from palaia_hub.credentials.service import CredentialError

from .conftest import API_HOST, Hub

pytestmark = pytest.mark.anyio

#: The device program's list (``v3/device/internal/run/env.go``).
GO_SOURCE = Path(__file__).parents[3] / "device" / "internal" / "run" / "env.go"


@pytest.mark.parametrize("name", sorted(RESERVED_ENV) + ["ssl_cert_file", "Curl_Home"])
def test_a_reserved_name_is_refused_in_any_case(name: str) -> None:
    with pytest.raises(ValueError, match="needed for something else"):
        EnvVar(name=name, placeholder="palaia:x")


async def test_the_owner_cannot_save_one(hub: Hub) -> None:
    with pytest.raises(CredentialError):
        hub.service.create(name="tok", preset="bearer", hosts=[API_HOST], env=["SSL_CERT_FILE"])
    hub.service.create(name="tok", preset="bearer", hosts=[API_HOST], env=["GITHUB_TOKEN"])
    with pytest.raises(CredentialError):
        hub.service.update("tok", env=["GITHUB_TOKEN", "curl_home"])
    assert [e.name for e in hub.service.store.require("tok").env] == ["GITHUB_TOKEN"]


async def test_one_saved_before_still_loads(hub: Hub) -> None:
    hub.service.create(name="tok", preset="bearer", hosts=[API_HOST], env=["GITHUB_TOKEN"])
    path = hub.service.store._path  # noqa: SLF001
    with sqlite3.connect(path) as conn:
        (spec,) = conn.execute("SELECT spec FROM credentials WHERE name = 'tok'").fetchone()
        data = json.loads(spec)
        data["env"] = [{"name": "SSL_CERT_FILE", "placeholder": "palaia:tok"}]
        conn.execute("UPDATE credentials SET spec = ? WHERE name = 'tok'", (json.dumps(data),))
    assert [c.name for c in hub.service.store.all()] == ["tok"]


def test_the_hub_and_the_device_program_reserve_the_same_names() -> None:
    source = GO_SOURCE.read_text(encoding="utf-8")
    block = re.search(r"var Reserved = \[\]string\{(.*?)\n\}", source, re.S)
    assert block is not None, "run.Reserved not found in env.go"
    go_names = set(re.findall(r'"([A-Z_]+)"', block.group(1)))
    assert go_names == set(RESERVED_ENV)
