"""Issue #656: the setup extension for Claude Desktop reaches people.

``palaia-setup.mcpb`` is built from ``v3/tools/build-mcpb/setup`` and
attached to each v3 release by ``v3-setup-extension-release.yml``, which
``v3-cut-release.yml`` dispatches. The docs' install page and the install
guide send people to that release for it, by its file name. These checks
keep the four in step: a renamed asset, a dropped dispatch or a moved
heading would otherwise leave people with a link to nothing. The extension's
own behaviour is tested by ``node --test`` in that folder.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

_V3 = Path(__file__).resolve().parents[2]
_WORKFLOWS = _V3.parent / ".github" / "workflows"
_SETUP = _V3 / "tools" / "build-mcpb" / "setup"
_INSTALL_PAGE = _V3 / "site" / "docs" / "src" / "content" / "docs" / "install.md"
_SKILL = _V3 / "clients" / "skills" / "palaia-install" / "SKILL.md"

ASSET = "palaia-setup.mcpb"
RELEASE_PAGE = "https://github.com/byte5ai/palaia/releases/tag/v3.<version>"


def _workflow() -> dict:
    return yaml.safe_load((_WORKFLOWS / "v3-setup-extension-release.yml").read_text("utf-8"))


def test_the_workflow_runs_on_release_tags_and_by_hand_never_on_a_pull_request() -> None:
    triggers = _workflow()[True]
    assert set(triggers) == {"workflow_dispatch", "push"}
    assert triggers["push"] == {"tags": ["v3.*"]}


def test_the_workflow_tests_builds_checks_and_attaches_the_asset() -> None:
    steps = _workflow()["jobs"]["build"]["steps"]
    runs = "\n".join(step.get("run", "") for step in steps)
    assert "npm run test:setup" in runs
    # build:setup validates, packs, signs and checks the packed bundle.
    assert "npm run build:setup" in runs
    assert runs.index("npm run test:setup") < runs.index("npm run build:setup")
    assert f'gh release upload "${{tag}}" dist/{ASSET} dist/{ASSET}.sha256' in runs
    package = json.loads((_V3 / "tools" / "build-mcpb" / "package.json").read_text("utf-8"))
    assert package["scripts"]["build:setup"] == "node build.mjs setup"
    build = (_V3 / "tools" / "build-mcpb" / "build.mjs").read_text("utf-8")
    assert f'path.join(HERE, "dist", "{ASSET}")' in build


def test_the_release_cut_dispatches_it_once_the_release_exists() -> None:
    cut = (_WORKFLOWS / "v3-cut-release.yml").read_text("utf-8")
    dispatch = "gh workflow run v3-setup-extension-release.yml --ref"
    assert dispatch in cut
    assert cut.index("gh release create") < cut.index(dispatch)
    releasing = (_V3 / "RELEASING.md").read_text("utf-8")
    assert "v3-setup-extension-release.yml" in releasing


def test_the_batch_builds_and_checks_it_before_any_release() -> None:
    batch = yaml.safe_load((_WORKFLOWS / "v3-ci-batch.yml").read_text("utf-8"))
    runs = "\n".join(step.get("run", "") for step in batch["jobs"]["mcpb"]["steps"])
    assert "npm run test:setup" in runs
    assert "npm run build:setup" in runs


def test_the_install_page_and_the_guide_name_the_asset_and_the_release_page() -> None:
    page = _INSTALL_PAGE.read_text("utf-8")
    skill = _SKILL.read_text("utf-8")
    for text in (page, skill):
        assert f"`{ASSET}`" in text
    assert RELEASE_PAGE in skill
    assert "https://github.com/byte5ai/palaia/releases" in page


def test_the_manifest_points_at_the_install_page_section() -> None:
    manifest = json.loads((_SETUP / "manifest.template.json").read_text("utf-8"))
    doc = manifest["documentation"]
    anchor = doc.split("#", 1)[1]
    headings = re.findall(r"^#{2,4} (.+)$", _INSTALL_PAGE.read_text("utf-8"), re.MULTILINE)
    slugs = {re.sub(r"[^a-z0-9 -]", "", h.lower()).strip().replace(" ", "-") for h in headings}
    assert anchor in slugs, f"install.md has no heading for #{anchor}"
    assert doc.startswith("https://palaia.byte5.ai/docs/install/")


def test_the_password_and_the_passphrase_are_sensitive_settings() -> None:
    """The issue's one hard rule: the SSH credentials live in the system's
    secure storage through a `sensitive` field, never in the chat."""
    config = json.loads((_SETUP / "manifest.template.json").read_text("utf-8"))["user_config"]
    assert config["password"]["sensitive"] is True
    assert config["key_passphrase"]["sensitive"] is True
    assert config["host"]["required"] is True
    for name, field in config.items():
        if field["type"] == "string" and name not in {"password", "key_passphrase"}:
            assert not field.get("sensitive"), name
