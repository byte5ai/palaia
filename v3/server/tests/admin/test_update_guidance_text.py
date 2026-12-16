"""#822: an AI app told "this palaia cannot update itself" also gets the one
command that does it, never the words alone."""

from __future__ import annotations

from palaia_hub.admin.catalog import no_updater_message
from palaia_hub.update import UPDATE_DOCS_URL, update_guidance


def test_without_an_updater_the_app_hears_the_command_and_the_guide() -> None:
    guidance = update_guidance("installer", version="3.0.0", tag="stable")
    check = {
        "guidance": {
            "kind": guidance.kind,
            "message": guidance.message,
            "commands": list(guidance.commands),
            "docs_url": guidance.docs_url,
        }
    }

    text = no_updater_message(check)

    assert guidance.message in text
    assert "curl -fsSL https://get.palaia.ai | sh" in text
    assert UPDATE_DOCS_URL in text


def test_a_check_without_guidance_still_says_where_to_read_on() -> None:
    assert UPDATE_DOCS_URL in no_updater_message({})


def test_a_compose_install_on_windows_hears_its_powershell_command() -> None:
    guidance = update_guidance("compose", version="3.0.0", tag="stable")
    check = {
        "guidance": {
            "message": guidance.message,
            "commands": list(guidance.commands),
            "windows_commands": list(guidance.windows_commands),
        }
    }

    text = no_updater_message(check)

    (windows,) = guidance.windows_commands
    assert f"Command for Windows (PowerShell):\n{windows}" in text
