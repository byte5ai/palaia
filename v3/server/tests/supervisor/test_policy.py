"""ADR-008 Decision 3: what an add-on container may be."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from palaia_hub.supervisor.policy import (
    EGRESS_NETWORK,
    MEMORY_LABEL,
    AddonSpec,
    PolicyError,
    container_create_body,
    egress_network_create_body,
    is_managed,
    labels,
    network_create_body,
)

DIGEST = "sha256:" + "a" * 64
IMAGE = f"ghcr.io/byte5ai/palaia-browser:0.1.0@{DIGEST}"
#: The fingerprint of `_spec()`, computed with palaia 3.1.0-rc6.
BEFORE_1351 = "28fc0b011da5b1e0e8574e1b118947f7"


def _spec(**overrides: object) -> AddonSpec:
    fields: dict[str, object] = {"image": IMAGE, "port": 8931}
    fields.update(overrides)
    return AddonSpec.model_validate(fields)


@pytest.mark.parametrize(
    "field",
    [
        "privileged",
        "cap_add",
        "binds",
        "mounts",
        "devices",
        "network_mode",
        "pid_mode",
        "ipc_mode",
        "port_bindings",
        "user",
        "security_opt",
        "volumes",
    ],
)
def test_the_spec_cannot_express_anything_beyond_its_fields(field: str) -> None:
    with pytest.raises(ValidationError):
        AddonSpec.model_validate({"image": IMAGE, "port": 8931, field: True})


@pytest.mark.parametrize(
    "image",
    [
        "ghcr.io/byte5ai/palaia-browser:0.1.0",
        "ghcr.io/byte5ai/palaia-browser@sha256:short",
        "ghcr.io/byte5ai/palaia-browser@sha256:" + "A" * 64,
        f"--privileged@{DIGEST}",
        f"bad image@{DIGEST}",
    ],
)
def test_the_image_must_be_pinned_to_a_digest(image: str) -> None:
    with pytest.raises(ValidationError):
        _spec(image=image)


def test_environment_names_are_checked() -> None:
    with pytest.raises(ValidationError):
        _spec(env={"BAD-NAME": "x"})
    with pytest.raises(ValidationError):
        _spec(env={"OK": "a\x00b"})


def test_the_container_body_has_the_fixed_posture() -> None:
    body = container_create_body("browser", _spec(web_port=6080))
    host = body["HostConfig"]
    assert host["Privileged"] is False
    assert host["CapDrop"] == ["ALL"]
    assert host["CapAdd"] == []
    assert host["SecurityOpt"] == ["no-new-privileges:true"]
    assert host["ReadonlyRootfs"] is True
    assert host["PortBindings"] == {}
    assert host["PublishAllPorts"] is False
    assert host["Devices"] == []
    assert host["Binds"] == []
    assert host["IpcMode"] == "private"
    assert "PidMode" not in host and "UsernsMode" not in host
    assert host["NetworkMode"] == "palaia-addon-browser"
    assert host["Mounts"] == [
        {
            "Type": "volume",
            "Source": "palaia-addon-browser-data",
            "Target": "/data",
            "ReadOnly": False,
        }
    ]
    assert host["Memory"] == host["MemorySwap"] == 1024**3
    assert host["PidsLimit"] == 512
    assert set(body["ExposedPorts"]) == {"8931/tcp", "6080/tcp"}
    assert body["Image"] == IMAGE
    assert is_managed(body["Labels"], "browser")


def test_the_filesystem_permission_only_unlocks_the_root_filesystem() -> None:
    locked = container_create_body("x", _spec())
    open_ = container_create_body("x", _spec(writable_root=True))
    assert open_["HostConfig"]["ReadonlyRootfs"] is False
    locked["HostConfig"].pop("ReadonlyRootfs")
    open_["HostConfig"].pop("ReadonlyRootfs")
    assert locked["HostConfig"] == open_["HostConfig"]


def test_secrets_go_to_the_environment_not_the_command() -> None:
    body = container_create_body("x", _spec(env={"API_KEY": "s3cret"}))
    assert body["Env"] == ["API_KEY=s3cret"]
    assert "Cmd" not in body and "Entrypoint" not in body


def test_the_add_on_network_is_internal_and_egress_isolates_add_ons() -> None:
    assert network_create_body("x")["Internal"] is True
    egress = egress_network_create_body()
    assert egress["Name"] == EGRESS_NETWORK
    assert egress["Internal"] is False
    assert egress["Options"]["com.docker.network.bridge.enable_icc"] == "false"


@pytest.mark.parametrize("key", ["", "Browser", "-x", "a" * 49, "../etc", "a b"])
def test_keys_are_checked(key: str) -> None:
    with pytest.raises(PolicyError):
        labels(key)


def test_only_its_own_labels_count_as_managed() -> None:
    assert not is_managed(None)
    assert not is_managed({"ai.palaia.managed-by": "someone-else", "ai.palaia.addon": "x"})
    assert not is_managed(labels("x"), "y")
    assert is_managed(labels("x"), "x")


def test_an_add_on_may_ask_for_its_own_memory_limit() -> None:
    """Issue #1351: within bounds, and never with swap on top."""
    plain = container_create_body("phone", _spec())["HostConfig"]
    assert plain["Memory"] == plain["MemorySwap"] == 1024**3
    more = container_create_body("phone", _spec(memory_mb=2048))["HostConfig"]
    assert more["Memory"] == more["MemorySwap"] == 2 * 1024**3
    for refused in (0, 127, 4097):
        with pytest.raises(ValidationError):
            _spec(memory_mb=refused)


def test_a_limit_leaves_the_fingerprint_alone_and_has_a_label() -> None:
    """Add-ons approved before #1351 carry this very hash, and a palaia from
    before it computes this one for an add-on with a limit."""
    assert _spec().fingerprint() == BEFORE_1351
    assert _spec(memory_mb=2048).fingerprint() == BEFORE_1351
    assert MEMORY_LABEL not in labels("phone", spec=_spec())
    assert labels("phone", spec=_spec(memory_mb=2048))[MEMORY_LABEL] == "2048"
