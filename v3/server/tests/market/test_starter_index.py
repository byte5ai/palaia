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

from palaia_hub.market.curated import load_starter_index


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
    assert set(properties) == {"site_access", "allowed_sites"}
    assert properties["site_access"]["enum"] == ["all", "listed"]
    assert properties["site_access"]["default"] == "all"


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
