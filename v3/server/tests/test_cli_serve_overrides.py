"""Issue #327: ``palaia serve --host/--port`` obey the operating-mode policy.

``model_copy(update=...)`` skips pydantic validators, so a ``mode: cloud``
config could be started on a wildcard bind through the CLI flag — the path
``deploy/entrypoint.sh`` actually takes. These tests never start a server:
``_serve_async`` is replaced so reaching it is itself the failure.

The flags change only what they name: a setting the file left out stays
unset after them (rc16 review).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import BaseModel

from palaia_hub import cli
from palaia_hub.aitools.client import SOCKET_ENV, HelperClient
from palaia_hub.aitools.runner import ModelSelection, build_curator_model_runner
from palaia_hub.config import HubConfig, apply_config_overrides, load_config


def _home_with(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    (home / "config.yaml").write_text(body, encoding="utf-8")
    monkeypatch.setenv("PALAIA_HOME", str(home))
    return home


def test_cloud_mode_refuses_a_wildcard_host_from_the_command_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _home_with(tmp_path, monkeypatch, "mode: cloud\nhost: 127.0.0.1\nauth_enabled: true\n")

    async def _must_not_start(config: HubConfig) -> None:
        raise AssertionError("the hub started although the policy should have refused")

    monkeypatch.setattr(cli, "_serve_async", _must_not_start)

    with pytest.raises(SystemExit) as excinfo:
        cli.main(["serve", "--host", "0.0.0.0"])

    assert excinfo.value.code == 1
    err = capsys.readouterr().err
    assert "configuration error" in err
    assert "private/VPN bind address" in err
    assert "Fix:" in err


def test_a_valid_override_is_applied_and_validated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _home_with(tmp_path, monkeypatch, "mode: locked\n")
    seen: list[HubConfig] = []

    async def _record(config: HubConfig) -> None:
        seen.append(config)

    monkeypatch.setattr(cli, "_serve_async", _record)

    cli.main(["serve", "--host", "0.0.0.0", "--port", "9999"])

    assert len(seen) == 1
    assert seen[0].host == "0.0.0.0"
    assert seen[0].port == 9999


def test_apply_config_overrides_reports_out_of_range_values_as_config_errors() -> None:
    from palaia_hub.config import ConfigError

    config = HubConfig(mode="locked")
    with pytest.raises(ConfigError) as excinfo:
        apply_config_overrides(config, {"port": "not-a-port"})
    assert "port" in str(excinfo.value)
    assert apply_config_overrides(config, {}) is config


def _set_fields(model: BaseModel, path: str = "<root>") -> dict[str, frozenset[str]]:
    """Which fields each model in ``model``'s tree was given, by path."""
    tree = {path: frozenset(model.model_fields_set)}
    for name in type(model).model_fields:
        value = getattr(model, name)
        if isinstance(value, BaseModel):
            tree.update(_set_fields(value, f"{path}.{name}"))
            continue
        if isinstance(value, dict):
            children = list(value.items())
        elif isinstance(value, (list, tuple)):
            children = list(enumerate(value))
        else:
            continue
        for index, child in children:
            if isinstance(child, BaseModel):
                tree.update(_set_fields(child, f"{path}.{name}[{index}]"))
    return tree


#: The flags ``deploy/entrypoint.sh`` starts every container's hub with.
_ENTRYPOINT_ARGS = ["serve", "--host", "127.0.0.1", "--port", "8421"]


@pytest.mark.parametrize(
    ("body", "resolution"),
    [
        # No model ever chosen: an enabled curator runs the old default
        # command, as in rc15.
        ("curator:\n  enabled: true\n", "default"),
        # "No model" saved in Settings > Model stays no model.
        ("curator:\n  enabled: true\nmodel:\n  choice: none\n", "idle"),
    ],
)
def test_the_entrypoint_flags_keep_the_curator_as_the_file_has_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str, resolution: str
) -> None:
    """rc16 review Blocker: ``--host``/``--port`` rebuilt the config from a
    full dump, so the default ``model.choice: none`` came back as a saved
    "No model" and the enabled curator went idle on every container."""
    _home_with(tmp_path, monkeypatch, body)
    monkeypatch.delenv(SOCKET_ENV, raising=False)
    seen: list[HubConfig] = []

    async def _record(config: HubConfig) -> None:
        seen.append(config)

    monkeypatch.setattr(cli, "_serve_async", _record)

    cli.main(_ENTRYPOINT_ARGS)

    [config] = seen
    runner = build_curator_model_runner(
        config,
        selection=ModelSelection(config.model),
        client=HelperClient.from_env(),
        key_provider=None,
        ledger=None,
        tokens=None,
        scopes=list,
    )
    assert runner.resolve() == resolution


_RICH_CONFIG = """\
mode: locked
curator:
  enabled: true
oauth:
  access_token_ttl: 600
backup:
  targets:
    - name: nas
      path: /mnt/nas
gateway:
  vaults:
    - key: work
      purpose: Work notes.
  profiles:
    - path: default
      vaults: [work]
"""


def test_overrides_leave_every_unset_setting_unset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whatever the file and environment did not set stays unset after the
    command-line overrides, at every level: the hub reads "was this set"
    (``ModelSettings.declined``, ``runner_override``)."""
    home = _home_with(tmp_path, monkeypatch, _RICH_CONFIG)
    loaded = load_config(home=home)

    overridden = apply_config_overrides(loaded, {"host": "0.0.0.0", "port": 9999})

    expected = _set_fields(loaded)
    expected["<root>"] = expected["<root>"] | {"host", "port"}
    assert _set_fields(overridden) == expected
    assert overridden.model.declined is False
    assert overridden.model_dump() == {
        **loaded.model_dump(),
        "host": "0.0.0.0",
        "port": 9999,
    }
