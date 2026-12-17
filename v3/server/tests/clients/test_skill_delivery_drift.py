"""Every shipped copy of palaia's skills is the one source (issues #1074, #655).

The skills live once, in ``v3/clients/skills/<name>/SKILL.md``. palaia ships
them in more places than that folder, and each place is checked here against
the files, so an edit to a skill can never reach one client and miss
another:

- the hub's MCP prompt and resource for the usage skill, on every memory
  connection (not the curator's);
- the hub's ZIP download, and the release's ZIPs, made by the same builder;
- the Claude Desktop extension's manifest prompt (the hub's per-download
  bundle here; the CI-built one in ``tools/build-mcpb/test/manifest.test.mjs``);
- the Claude Code plugin, whose marketplace sits at the repository's root
  and whose source is ``v3/clients`` itself;
- the built hub, which must carry the folder (wheel and image);
- get.palaia.ai/skill, which serves ``palaia-install``'s file
  (``test_install_skill_drift.py``'s ``_CLEAN_URLS``);
- the dashboard, which imports the files with ``?raw`` (``web/src/lib/skills.ts``).
"""

from __future__ import annotations

import io
import json
import re
import tomllib
import zipfile
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastmcp import Client

from palaia_hub import client_skills
from palaia_hub.client_skills import (
    USAGE_SKILL,
    SkillNotFoundError,
    load_skill,
    skill_names,
    skill_zip,
    skills_root,
)
from palaia_hub.client_skills_api import build_client_skills_router
from palaia_hub.gateway.build import build_gateway
from palaia_hub.gateway.config import (
    CURATOR_PROFILE_PATH,
    GatewayConfig,
    ProfileConfig,
    VaultMountConfig,
)
from palaia_hub.gateway.fake_vault import FakeVaultService
from palaia_hub.gateway.skill_prompt import SKILL_RESOURCE_URI
from palaia_hub.mcpb.builder import BundleRequest, _personalize_manifest

V3_ROOT = Path(__file__).resolve().parents[3]
REPO_ROOT = V3_ROOT.parent
SKILLS = V3_ROOT / "clients" / "skills"


def _source(name: str) -> str:
    return (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")


def _body(name: str) -> str:
    match = re.match(r"\A---\n.*?\n---\n(.*)\Z", _source(name), re.DOTALL)
    assert match is not None
    return match[1].strip() + "\n"


def _description(name: str) -> str:
    line = next(x for x in _source(name).splitlines() if x.startswith("description:"))
    return line.removeprefix("description:").strip()


# --- the source -------------------------------------------------------------


def test_a_checkout_reads_the_repository_skills() -> None:
    assert skills_root() == SKILLS
    assert skill_names() == sorted(p.parent.name for p in SKILLS.glob("*/SKILL.md"))
    assert USAGE_SKILL in skill_names()


def test_a_name_that_is_no_skill_is_refused_also_a_path() -> None:
    for name in ("nope", "../skills/palaia-memory", "palaia-memory/../palaia-install", ""):
        with pytest.raises(SkillNotFoundError):
            load_skill(name)


# --- the hub: MCP prompt and resource ---------------------------------------


def _gateway() -> object:
    config = GatewayConfig(
        vaults=[VaultMountConfig(key="work", name="work", purpose="Work knowledge.")],
        profiles=[
            ProfileConfig(path="default", vaults=["work"]),
            ProfileConfig(path="router", vaults=["work"], semantic_routing=True),
            ProfileConfig(path=CURATOR_PROFILE_PATH, vaults=["work"]),
        ],
    )
    return build_gateway(config, {"work": FakeVaultService()})


@pytest.mark.anyio
@pytest.mark.parametrize("profile", ["default", "router"])
async def test_every_memory_connection_serves_the_usage_skill(profile: str) -> None:
    gateway = _gateway()
    async with Client(gateway.profile_servers[profile]) as client:  # type: ignore[attr-defined]
        prompts = {p.name: p for p in await client.list_prompts()}
        prompt = await client.get_prompt(USAGE_SKILL)
        resources = {str(r.uri): r for r in await client.list_resources()}
        file = await client.read_resource(SKILL_RESOURCE_URI)

    assert prompts[USAGE_SKILL].description == _description(USAGE_SKILL)
    [message] = prompt.messages
    assert message.role == "user"
    assert message.content.text == _body(USAGE_SKILL)  # type: ignore[union-attr]
    assert resources[SKILL_RESOURCE_URI].mimeType == "text/markdown"
    assert file[0].text == _source(USAGE_SKILL)  # type: ignore[union-attr]


@pytest.mark.anyio
async def test_the_curators_connection_serves_no_skill() -> None:
    gateway = _gateway()
    server = gateway.profile_servers[CURATOR_PROFILE_PATH]  # type: ignore[attr-defined]
    async with Client(server) as client:
        assert USAGE_SKILL not in {p.name for p in await client.list_prompts()}
        assert SKILL_RESOURCE_URI not in {str(r.uri) for r in await client.list_resources()}


# --- the ZIPs: the hub's download and the release's -------------------------


@pytest.mark.parametrize("name", sorted(p.parent.name for p in SKILLS.glob("*/SKILL.md")))
def test_each_skill_zip_holds_its_folder_with_the_file_byte_for_byte(name: str) -> None:
    data = skill_zip(name)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert archive.namelist() == [f"{name}/SKILL.md"]
        assert archive.read(f"{name}/SKILL.md") == (SKILLS / name / "SKILL.md").read_bytes()
    # The same bytes on every hub and in every release.
    assert skill_zip(name) == data


def test_the_dashboard_route_hands_out_the_zip_and_refuses_anything_else() -> None:
    app = FastAPI()
    app.include_router(build_client_skills_router())
    client = TestClient(app)

    response = client.get(f"/api/connect/skills/{USAGE_SKILL}.zip")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["content-disposition"] == f'attachment; filename="{USAGE_SKILL}.zip"'
    assert response.content == skill_zip(USAGE_SKILL)

    for name in ("nope", "..%2Fpalaia-memory", "palaia-memory%2F..%2Fpalaia-install"):
        assert client.get(f"/api/connect/skills/{name}.zip").status_code == 404


def test_the_release_attaches_the_zips_from_the_same_builder(tmp_path: Path) -> None:
    workflow = (REPO_ROOT / ".github" / "workflows" / "v3-cut-release.yml").read_text(
        encoding="utf-8"
    )
    # Built from the release's tag (issue #1091); test_release_workflow.py
    # runs the step itself.
    assert 'python3 -I "${at_tag}/v3/server/src/palaia_hub/client_skills.py" zip' in workflow
    assert '--skills "${at_tag}/v3/clients/skills"' in workflow
    # What that command writes: one ZIP per skill, the same bytes as the hub's.
    assert client_skills.main(["zip", "--skills", str(SKILLS), "--out", str(tmp_path)]) == 0
    written = sorted(p.name for p in tmp_path.iterdir())
    assert written == [f"{name}.zip" for name in skill_names()]
    for name in skill_names():
        assert (tmp_path / f"{name}.zip").read_bytes() == skill_zip(name)


# --- the Claude Desktop extension -------------------------------------------


@pytest.mark.parametrize("variant", ["token", "oauth"])
def test_the_extension_declares_the_prompt_the_hub_serves(variant: str) -> None:
    template = json.loads(
        (V3_ROOT / "tools" / "build-mcpb" / "manifest.template.json").read_text(encoding="utf-8")
    )
    manifest = _personalize_manifest(
        template,
        BundleRequest(
            hub_url="https://hub.test/mcp/default",
            profile="default",
            variant=variant,  # type: ignore[arg-type]
            version="9.9.9",
            token="plt_x.y" if variant == "token" else None,
            issuer="https://hub.test" if variant == "oauth" else None,
        ),
    )
    assert manifest["prompts"] == [
        {"name": USAGE_SKILL, "description": _description(USAGE_SKILL), "text": _body(USAGE_SKILL)}
    ]
    assert manifest["prompts_generated"] is True
    # MCPB fills `${arguments.…}` into a prompt's text; the skill must hold none.
    assert "${" not in manifest["prompts"][0]["text"]
    # The template itself carries no copy to drift.
    assert "prompts" not in template


# --- the built hub carries the folder ---------------------------------------


def test_the_built_hub_packs_the_skills_where_client_skills_reads_them() -> None:
    pyproject = tomllib.loads((V3_ROOT / "server" / "pyproject.toml").read_text(encoding="utf-8"))
    # The sdist packs it into the package; hatch_build.py gives the wheel
    # that copy, or in the repository this folder (issue #1091).
    force = pyproject["tool"]["hatch"]["build"]["targets"]["sdist"]["force-include"]
    assert force["../clients/skills"] == "src/palaia_hub/shipped_skills"
    assert client_skills._PACKAGED.name == "shipped_skills"  # noqa: SLF001
    dockerfile = (V3_ROOT / "deploy" / "Dockerfile").read_text(encoding="utf-8")
    hub_build = dockerfile[dockerfile.index("AS hub-build") : dockerfile.index("AS mcpb-build")]
    copy = hub_build.index("COPY v3/clients/skills/ ./clients/skills/")
    assert hub_build.index("COPY v3/server/ ./server/") < copy
    # Before the sync that builds the wheel, after the one that only resolves.
    assert copy < hub_build.rindex("RUN uv sync")


# --- the Claude Code plugin -------------------------------------------------


def test_the_plugin_marketplace_is_at_the_repository_root_and_ships_v3_clients() -> None:
    """`/plugin marketplace add byte5ai/palaia` reads exactly
    `.claude-plugin/marketplace.json` at the repository's root, and resolves a
    relative source from there (Claude Code's marketplace reference)."""
    market = json.loads((REPO_ROOT / ".claude-plugin" / "marketplace.json").read_text("utf-8"))
    plugin = json.loads((V3_ROOT / "clients" / ".claude-plugin" / "plugin.json").read_text("utf-8"))
    # The skills plugin; the second entry is the Telegram channel plugin
    # (issue #494, `test_channel_plugin_files.py`).
    [entry] = [p for p in market["plugins"] if p["name"] == "palaia"]
    assert [p["name"] for p in market["plugins"]] == ["palaia", "palaia-channel"]
    assert entry["source"] == "./v3/clients"
    assert entry["name"] == plugin["name"] == market["name"] == "palaia"
    shipped = REPO_ROOT / entry["source"] / "skills"
    assert shipped.resolve() == SKILLS.resolve()
    assert {"palaia-memory", "palaia-install"} <= {
        p.parent.name for p in shipped.glob("*/SKILL.md")
    }
    # The old place is gone, so nobody adds a marketplace Claude Code cannot find.
    assert not (V3_ROOT / "clients" / ".claude-plugin" / "marketplace.json").exists()


# --- the dashboard ----------------------------------------------------------


def test_the_dashboard_imports_the_files_themselves() -> None:
    skills_ts = (V3_ROOT / "web" / "src" / "lib" / "skills.ts").read_text(encoding="utf-8")
    for name in ("palaia-memory", "palaia-capture", "palaia-messenger", "palaia-migrate"):
        assert f'"../../../clients/skills/{name}/SKILL.md?raw"' in skills_ts
    assert "/api/connect/skills/" in skills_ts
