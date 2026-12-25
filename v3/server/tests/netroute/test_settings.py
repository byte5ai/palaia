"""SPEC-709: the ``network:`` settings and their validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from palaia_hub.config import HubConfig
from palaia_hub.netroute.settings import (
    NetworkSettings,
    normalize_proxy_url,
    render_network_section,
    unusable_proxy_port,
)


@pytest.mark.parametrize(
    ("given", "stored"),
    [
        ("socks5://proxy.example.net:1080", "socks5://proxy.example.net:1080"),
        ("SOCKS5H://Proxy.Example.NET:1080/", "socks5://proxy.example.net:1080"),
        ("http://10.0.0.5:3128", "http://10.0.0.5:3128"),
        ("http://[2001:db8::1]:8080", "http://[2001:db8::1]:8080"),
    ],
)
def test_proxy_urls_are_normalised(given: str, stored: str) -> None:
    assert normalize_proxy_url(given) == stored


@pytest.mark.parametrize(
    "given",
    [
        "https://proxy.example.net:443",
        "ftp://proxy.example.net:21",
        "proxy.example.net:1080",
        "http://proxy.example.net",
        "http://proxy.example.net:3128/path",
        "http://proxy.example.net:3128?x=1",
        "http://bad_host!:3128",
        "http://192.0.2.1:65536",
    ],
)
def test_bad_proxy_urls_are_refused(given: str) -> None:
    with pytest.raises(ValueError):
        normalize_proxy_url(given)


def test_a_hub_with_a_saved_port_0_still_starts() -> None:
    """rc23 saved port 0 (#1259): refusing it when the config is read would
    keep the whole hub from starting after the update."""
    settings = HubConfig.model_validate(
        {"network": {"route": "proxy", "proxy_url": "http://192.0.2.1:0"}}
    ).network
    assert settings.proxy_url == "http://192.0.2.1:0"
    assert unusable_proxy_port(settings) is not None


def test_credentials_in_the_proxy_url_are_refused_without_echoing_them() -> None:
    with pytest.raises(ValueError) as caught:
        normalize_proxy_url("http://alice:s3cret-pw@proxy.example.net:3128")
    assert "s3cret-pw" not in str(caught.value)
    assert "user name and password fields" in str(caught.value)


def test_default_is_direct_everywhere() -> None:
    settings = HubConfig().network
    assert settings.route == "direct"
    assert settings.kind_for("hub") == "direct"
    assert settings.kind_for("aitool:agy") == "direct"


def test_override_beats_the_server_wide_route() -> None:
    settings = NetworkSettings(
        route="proxy",
        proxy_url="http://proxy.example.net:3128",
        tailscale_exit_node="home-router",
        overrides={"aitool:agy": "tailscale", "hub": "direct"},
    )
    assert settings.kind_for("addon:browser") == "proxy"
    assert settings.kind_for("aitool:agy") == "tailscale"
    assert settings.kind_for("hub") == "direct"
    assert settings.kinds_in_use() == {"proxy", "tailscale", "direct"}


def test_a_route_in_use_needs_its_fields() -> None:
    with pytest.raises(ValidationError, match="proxy address is empty"):
        NetworkSettings(route="proxy")
    with pytest.raises(ValidationError, match="no exit node"):
        NetworkSettings(overrides={"aitool:agy": "tailscale"})
    # Fields of a route nobody uses are kept, not required.
    NetworkSettings(route="direct", proxy_url="http://proxy.example.net:3128")


@pytest.mark.parametrize("component", ["addon:Browser", "aitool:gemini", "hubs", "addon:"])
def test_unknown_components_are_refused(component: str) -> None:
    with pytest.raises(ValidationError, match="is not a component"):
        NetworkSettings(overrides={component: "direct"})


def test_username_and_exit_node_rules() -> None:
    with pytest.raises(ValidationError):
        NetworkSettings(proxy_username="ali:ce")
    with pytest.raises(ValidationError):
        NetworkSettings(tailscale_exit_node="home router!")
    settings = NetworkSettings(proxy_username=" alice ", tailscale_exit_node=" 100.101.1.2 ")
    assert settings.proxy_username == "alice"
    assert settings.tailscale_exit_node == "100.101.1.2"


def test_an_exit_node_may_be_a_tailscale_ipv6_address() -> None:
    """The gateway takes a Tailscale IPv6 address as the exit node; the
    settings do too, as ``ipaddress`` writes it."""
    settings = NetworkSettings(tailscale_exit_node=" fd7a:115c:a1e0:0::1234 ")
    assert settings.tailscale_exit_node == "fd7a:115c:a1e0::1234"
    for wrong in ("fd7a::115c::1", "home:router", ":::"):
        with pytest.raises(ValidationError):
            NetworkSettings(tailscale_exit_node=wrong)


def test_the_ids_of_a_test_build_are_read_past_and_never_written() -> None:
    """#1271 item 3: rc23 refuses a section with a field it does not know
    and does not start; these are all it knows."""
    settings = NetworkSettings.model_validate(
        {
            "route": "proxy",
            "proxy_url": "http://proxy.example.net:3128",
            "proxy_username": "alice",
            "tailscale_exit_node": "home-router",
            "overrides": {"hub": "direct"},
            "proxy_password_id": "a" * 32,
            "tailscale_auth_key_id": "-" + "b" * 32,
        }
    )
    import yaml

    written = yaml.safe_load("network:\n" + render_network_section(settings))["network"]
    assert set(written) == {
        "route",
        "proxy_url",
        "proxy_username",
        "tailscale_exit_node",
        "overrides",
    }
    with pytest.raises(ValidationError):
        NetworkSettings.model_validate({"proxy_pasword_id": "a typo is still refused"})


def test_rendered_section_round_trips_and_holds_no_secret_field() -> None:
    settings = NetworkSettings(
        route="tailscale",
        tailscale_exit_node="home-router",
        overrides={"hub": "direct"},
    )
    body = render_network_section(settings)
    assert "password" not in body and "auth_key" not in body
    import yaml

    parsed = yaml.safe_load("network:\n" + body)["network"]
    assert NetworkSettings.model_validate(parsed) == settings
