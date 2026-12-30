"""The bundled starter index offers only what can actually be installed.

Issue #409: the starter index shipped two container entries, "Fetch" and
"Filesystem", whose images (``ghcr.io/palaia/addon-*``) were never
published. The marketplace offered them and every install failed. These
tests keep that from coming back: each container image in the starter index
must resolve in its registry.
"""

from __future__ import annotations

import shutil
import subprocess

import pytest
from pydantic import ValidationError

from palaia_hub.market.curated import index_entries, load_starter_index
from palaia_hub.market.models import MarketEntry


def _container_images() -> list[str]:
    return [
        str(entry["source"]["value"])
        for entry in load_starter_index()["entries"]
        if entry.get("kind") == "container" and entry["source"]["type"] == "image"
    ]


def test_the_starter_index_loads_and_has_its_shape() -> None:
    document = load_starter_index()
    assert isinstance(document["entries"], list)


def test_the_unpublished_starter_add_ons_are_gone() -> None:
    images = _container_images()
    assert not any(image.startswith("ghcr.io/palaia/") for image in images), images


# Asks the registry, so it needs the network: marked `integration` it stays out
# of the required pull-request lane (a registry hiccup must not turn an
# unrelated PR red, #1039) and runs in the CI batch, where a missing image
# still fails it.
@pytest.mark.integration
@pytest.mark.skipif(shutil.which("docker") is None, reason="docker CLI not on PATH")
@pytest.mark.parametrize(
    "image",
    _container_images()
    or [
        pytest.param(
            None, marks=pytest.mark.skip(reason="the starter index bundles no container image")
        )
    ],
)
def test_every_bundled_container_image_exists(image: str) -> None:
    result = subprocess.run(  # noqa: S603, S607 - fixed argv, no shell
        ["docker", "manifest", "inspect", image],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, (
        f"{image} is offered in the marketplace but does not resolve: {result.stderr.strip()}"
    )


def test_the_browser_entry_installs_the_browser_add_on() -> None:
    """The browser entry names the image its own repository publishes, and
    the settings palaia's install form offers for it (#493).

    Whether the port, the screen port and the settings match what the
    add-on's entrypoint uses is checked in that repository
    (byte5ai/palaia-browser), against this file on palaia's main.
    """
    (entry,) = [e for e in load_starter_index()["entries"] if e["id"] == "palaia.browser"]
    assert entry["source"]["value"].startswith("ghcr.io/byte5ai/palaia-browser:")
    assert entry["container"]["path"] == "/mcp"
    assert entry["container"]["web_port"] is not None
    assert entry["permissions"] == ["network"]
    properties = entry["config_schema"]["properties"]
    # The route its traffic takes is palaia's network route (SPEC-709): the
    # entry takes it through the add-on's own route settings, which palaia
    # fills in, so they are no longer part of its form.
    assert set(properties) == {"site_access", "allowed_sites", "private_addresses"}
    assert entry["network_route"] == "settings"
    assert properties["site_access"]["enum"] == ["all", "listed"]
    assert properties["site_access"]["default"] == "all"


def test_an_entry_takes_the_route_through_the_proxy_variables_by_default() -> None:
    """SPEC-709: ``network_route`` is ``env`` unless an entry says otherwise,
    and only the three known ways are accepted."""
    entries = {e.id: e for e in index_entries(load_starter_index())}
    assert entries["palaia.browser"].network_route == "settings"
    assert {e.network_route for i, e in entries.items() if i != "palaia.browser"} == {"env"}
    raw = next(e for e in load_starter_index()["entries"] if e["id"] == "palaia.finance")
    with pytest.raises(ValidationError):
        MarketEntry.model_validate({**raw, "network_route": "sometimes", "provenance": "curated"})


def test_the_finance_entry_installs_the_finance_add_on() -> None:
    """The finance entry names the image its own repository publishes, and
    its API keys are secrets, never plain settings (#902).

    Whether the port, the tools and the settings match what the add-on
    itself uses is checked in that repository (byte5ai/palaia-finance),
    against this file on palaia's main.
    """
    (entry,) = [e for e in load_starter_index()["entries"] if e["id"] == "palaia.finance"]
    assert entry["source"]["value"].startswith("ghcr.io/byte5ai/palaia-finance:")
    assert entry["container"]["port"] == 8940
    assert entry["container"]["path"] == "/mcp"
    assert entry["permissions"] == ["network"]
    properties = entry["config_schema"]["properties"]
    key_fields = {name for name in properties if name.endswith(("_api_key", "_api_secret"))}
    assert key_fields >= {"eodhd_api_key", "massive_api_key", "cointracking_api_secret"}
    assert all(properties[name]["type"] == "secret" for name in key_fields)
    assert {"market_data_tools", "portfolio_tools", "watchlist_tools"} <= set(properties)


def test_phone_beta_offers_a_local_screen_without_account_settings() -> None:
    (entry,) = [e for e in load_starter_index()["entries"] if e["id"] == "palaia.phone"]
    assert entry["source"]["value"].startswith("ghcr.io/byte5ai/palaia-phone:")
    assert entry["container"] == {
        "port": 8000,
        "path": "/mcp",
        "web_port": 6080,
    }
    # A whole browser with ChatGPT in it nearly fills the usual 1 GB.
    (listed,) = [e for e in index_entries(load_starter_index()) if e.id == "palaia.phone"]
    assert listed.container is not None
    assert listed.container.memory_mb == 2048
    assert entry["permissions"] == ["network"]
    assert entry["config_schema"] == {"type": "object", "properties": {}}
    assert "cannot call phone numbers" in entry["one_liner"]


def test_x_keeps_credentials_secret_and_publishing_optional() -> None:
    """The form must keep the four user credentials and app bearer out of plain settings."""
    (entry,) = [e for e in load_starter_index()["entries"] if e["id"] == "palaia.x"]
    assert entry["source"]["value"].startswith("ghcr.io/byte5ai/palaia-x:")
    assert entry["container"] == {"port": 8000, "path": "/mcp"}
    assert entry["permissions"] == ["network"]
    schema = entry["config_schema"]
    fields = schema["properties"]
    for field in ("x_bearer", "x_key", "x_secret", "x_token", "x_token_secret"):
        assert fields[field]["type"] == "secret"
    # The add-on stops at its start without the app's bearer token (#1314).
    assert schema["required"] == ["x_bearer"]
    for field in ("x_approval_key", "x_user_id"):
        assert fields[field]["type"] == "string"
        assert not fields[field].get("default")
        assert field not in schema.get("required", [])
