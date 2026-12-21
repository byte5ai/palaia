"""The fix a helper message names fits how palaia was installed (#1237).

The helper's messages ended in "update palaia with its installer" or
"reinstall palaia with its installer" everywhere. The Raspberry Pi appliance
has no installer: its own update in Settings › Updates brings the helper to
the hub's version, and a restart brings back one that stopped. On a Pi the
messages say so, in every language the dashboard speaks; on an installer
install they still name the installer.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from palaia_hub.aitools.client import (
    HelperClient,
    HelperError,
    HelperProtocolError,
    HelperUnavailable,
    describe_failure,
)
from palaia_hub.aitools.doctor_check import ModelAccessCheck
from palaia_hub.config import HubConfig
from palaia_hub.doctor.context import DoctorContext
from palaia_hub.i18n import use_locale

LOCALES = ("en", "de", "es", "fr", "it")
#: How each language names the installer, and the Pi's own update.
INSTALLER = {
    "en": "installer",
    "de": "Installer",
    "es": "instalador",
    "fr": "installateur",
    "it": "installer",
}
PI_UPDATE = {
    "en": "Settings › Updates",
    "de": "Einstellungen › Updates",
    "es": "Ajustes › Actualizaciones",
    "fr": "Réglages › Mises à jour",
    "it": "Impostazioni › Aggiornamenti",
}

#: The messages that name a fix, each made the way the hub makes it.
MESSAGES: dict[str, Callable[[], str]] = {
    "bad_request": lambda: describe_failure(HelperError("bad_request", "x")).detail,
    "unknown_code": lambda: describe_failure(HelperError("from_a_newer_helper", "x")).detail,
    "garbled": lambda: describe_failure(HelperProtocolError("x")).detail,
    "no_helper": lambda: HelperClient(None).unavailable_reason() or "",
}
#: The ones whose fix is an update (the others restart or reinstall).
UPDATES = ("bad_request", "unknown_code", "garbled")


@pytest.mark.parametrize("locale", LOCALES)
@pytest.mark.parametrize("name", list(MESSAGES))
def test_on_a_pi_no_message_sends_the_owner_to_an_installer(
    monkeypatch: pytest.MonkeyPatch, locale: str, name: str
) -> None:
    monkeypatch.setenv("PALAIA_INSTALL", "pi")
    with use_locale(locale):  # type: ignore[arg-type]
        text = MESSAGES[name]()
    assert INSTALLER[locale] not in text and "get-palaia" not in text, text
    assert PI_UPDATE[locale] in text, text
    if name not in UPDATES:
        assert "Raspberry Pi" in text, text


@pytest.mark.parametrize("locale", LOCALES)
@pytest.mark.parametrize("name", list(MESSAGES))
def test_an_installer_install_keeps_the_installer(
    monkeypatch: pytest.MonkeyPatch, locale: str, name: str
) -> None:
    monkeypatch.setenv("PALAIA_INSTALL", "installer")
    with use_locale(locale):  # type: ignore[arg-type]
        text = MESSAGES[name]()
    assert INSTALLER[locale] in text, text
    assert PI_UPDATE[locale] not in text, text


@pytest.mark.anyio
async def test_a_helper_that_does_not_answer_on_a_pi_is_restarted_not_reinstalled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("PALAIA_INSTALL", "pi")
    import socket

    path = tmp_path / "helper.sock"
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.bind(str(path))  # a socket file nobody listens on
    try:
        with pytest.raises(HelperUnavailable) as caught:
            await HelperClient(path).detect(refresh=False)
    finally:
        sock.close()
    assert "restart the Raspberry Pi" in str(caught.value)
    assert "installer" not in str(caught.value)


@pytest.mark.anyio
@pytest.mark.parametrize("deployment", ["pi", "installer"])
async def test_the_doctor_names_the_fix_for_how_palaia_was_installed(
    tmp_path: Path, deployment: str
) -> None:
    config = HubConfig(model={"choice": "tool", "tool": "claude"}, deployment=deployment)
    check = ModelAccessCheck(lambda: HelperClient(None))
    (finding,) = await check.run(DoctorContext(config=config, home=tmp_path))
    assert finding.code == "ai-tools-helper-missing"
    if deployment == "pi":
        assert "installer" not in finding.fix and "Settings › Updates" in finding.fix
    else:
        assert "installer" in finding.fix


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
