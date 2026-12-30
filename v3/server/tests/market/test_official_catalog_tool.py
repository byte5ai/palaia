"""Issue #409: the CI step that keeps palaia's official add-on catalog on
``main`` signed (``v3/tools/official_catalog.py`` and the
``official-catalog`` lane of ``.github/workflows/v3-ci.yml``)."""

from __future__ import annotations

import base64
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
import yaml
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

V3 = Path(__file__).resolve().parents[3]
REPO = V3.parent
WORKFLOW = REPO / ".github/workflows/v3-ci.yml"


def _tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "official_catalog", V3 / "tools/official_catalog.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tool = _tool()


def _key() -> tuple[bytes, str]:
    private = Ed25519PrivateKey.generate()
    pem = private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    return pem, base64.b64encode(private.public_key().public_bytes_raw()).decode()


def _catalog(version: str = "0.2.0", generated_at: str = "2026-12-01T00:00:00Z") -> dict:
    return {
        "entries": [
            {
                "id": "palaia.browser",
                "name": "Browser",
                "one_liner": "A browser.",
                "kind": "container",
                "source": {"type": "image", "value": f"ghcr.io/byte5ai/palaia-browser:{version}"},
                "permissions": ["network"],
                "container": {"port": 8931, "path": "/mcp"},
                "maintainer": "palaia",
                "verified": True,
            }
        ],
        "generated_at": generated_at,
        "schema_version": 1,
    }


def test_a_signed_catalog_passes_and_an_unsigned_one_does_not() -> None:
    pem, public = _key()
    assert tool.check(tool.sign(_catalog(), pem, public), None, public) == []
    problems = tool.check(_catalog(), None, public)
    assert problems and "signature" in problems[0]


def test_an_edit_after_signing_fails_the_check() -> None:
    pem, public = _key()
    signed = tool.sign(_catalog(), pem, public)
    signed["entries"][0]["source"]["value"] = "ghcr.io/byte5ai/palaia-browser:0.3.0"
    assert any("does not match" in problem for problem in tool.check(signed, None, public))


def test_a_changed_catalog_must_be_newer_than_mains() -> None:
    pem, public = _key()
    main = tool.sign(_catalog("0.2.0"), pem, public)
    resigned_at_same_time = {
        **tool.sign(_catalog("0.3.0"), pem, public),
        "generated_at": main["generated_at"],
    }

    # Same second as main's, different content: main would not move forward.
    problems = tool.check(resigned_at_same_time, main, public)
    assert any("not later than main's" in problem for problem in problems)

    newer = tool.sign(_catalog("0.3.0"), pem, public)
    newer_main = {**main, "generated_at": "2026-01-01T00:00:00Z"}
    assert tool.check(newer, newer_main, public) == []


def test_an_unchanged_catalog_may_keep_mains_signature() -> None:
    pem, public = _key()
    main = tool.sign(_catalog(), pem, public)
    assert tool.check(json.loads(json.dumps(main)), main, public) == []


def test_signing_refuses_a_key_that_is_not_the_pinned_one() -> None:
    pem, _ = _key()
    _, pinned = _key()
    with pytest.raises(SystemExit, match="does not verify"):
        tool.sign(_catalog(), pem, pinned)


def test_signing_refuses_an_entry_hubs_would_refuse() -> None:
    pem, public = _key()
    catalog = _catalog()
    catalog["entries"][0]["source"]["value"] = "docker.io/someone/browser:1.0.0"
    with pytest.raises(SystemExit, match="ghcr.io/byte5ai/"):
        tool.sign(catalog, pem, public)


def test_sign_reads_the_key_from_the_environment_and_keeps_the_key_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pem, public = _key()
    path = tmp_path / "starter-index.json"
    path.write_text(json.dumps(_catalog(), indent=2) + "\n", encoding="utf-8")
    monkeypatch.setenv("TEST_CATALOG_KEY", pem.decode())

    assert (
        tool.main(
            ["sign", "--file", str(path), "--key-env", "TEST_CATALOG_KEY", "--public-key", public]
        )
        == 0
    )
    signed = json.loads(path.read_text(encoding="utf-8"))
    assert list(signed) == ["entries", "generated_at", "schema_version", "signature"]
    assert signed["generated_at"] > "2026-12-01T00:00:00Z"
    assert tool.main(["check", "--file", str(path), "--public-key", public]) == 0

    monkeypatch.setenv("TEST_CATALOG_KEY", "")
    assert tool.main(["sign", "--file", str(path), "--key-env", "TEST_CATALOG_KEY"]) == 1


def test_signing_refuses_an_entry_this_palaia_cannot_read() -> None:
    """A hub leaves such an entry out; on ``main`` it is a mistake (#1363)."""
    pem, public = _key()
    catalog = _catalog()
    catalog["entries"][0].update(min_hub_version="99.0.0")
    catalog["entries"][0]["container"]["not_a_field"] = 1
    with pytest.raises(SystemExit, match="not_a_field"):
        tool.sign(catalog, pem, public)


def test_only_stable_versions_count_as_published() -> None:
    tags = ["v3.3.10.0", "v3.3.1.0-rc8", "v3.3.0.1", "v2.8.0", "v3.3.0.0", "v3.3.1.0"]
    assert tool.stable_tags(tags) == ["v3.3.0.0", "v3.3.0.1", "v3.3.1.0", "v3.3.10.0"]
    assert tool.published(tool.CATALOG, []) == 1


def test_the_catalog_as_a_published_hub_loads_it(tmp_path: Path) -> None:
    """The script every published version runs (#1363), here with this one:
    it passes today's catalog and names an add-on that would silently stay
    behind."""

    def run(document: dict) -> subprocess.CompletedProcess[str]:
        path = tmp_path / "catalog.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(V3 / "tools/catalog_on_published_hub.py"), str(path)],
            env={**os.environ, "PALAIA_HOME": str(tmp_path / "home")},
            capture_output=True,
            text=True,
            check=False,
        )

    document = json.loads(tool.CATALOG.read_text(encoding="utf-8"))
    assert run(document).returncode == 0
    document["entries"][0]["container"]["not_a_field"] = 1
    refused = run(document)
    assert refused.returncode == 1
    assert f"{document['entries'][0]['id']} is not offered as listed" in refused.stdout


def test_hubs_that_refuse_unknown_fields_can_read_every_entry() -> None:
    """3.0.x refuses the whole catalog for a field it does not know in
    ``container`` (#1363). CI asks those versions themselves before it signs;
    this says it at once."""
    for entry in json.loads(tool.CATALOG.read_text(encoding="utf-8"))["entries"]:
        assert set(entry["container"]) <= {"port", "path", "web_port"}, entry["id"]


def _job() -> tuple[dict, dict]:
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return workflow["jobs"]["official-catalog"], workflow


def test_the_ci_lane_checks_against_main_and_signs_only_with_the_secret() -> None:
    job, workflow = _job()
    assert "official-catalog" in workflow["jobs"]["required"]["needs"]
    assert job["permissions"] == {"contents": "read"}
    steps = {step.get("name", step.get("uses", "")): step for step in job["steps"]}
    check = steps["the catalog is signed and newer than main's"]
    assert "official_catalog.py check --main" in check["run"]
    names = list(steps)
    published = "every published stable version loads the catalog"
    assert "official_catalog.py published" in steps[published]["run"]
    # Before the check: a refusal there skips it, and with it the signature.
    assert names.index(published) < names.index("the catalog is signed and newer than main's")
    sign = steps["sign the catalog for this branch"]
    assert "steps.check.outcome == 'failure'" in sign["if"]
    assert "env.CAN_SIGN == 'true'" in sign["if"]
    assert sign["env"] == {
        "OFFICIAL_CATALOG_SIGNING_KEY": "${{ secrets.OFFICIAL_CATALOG_SIGNING_KEY }}"
    }
    # The secret reaches only the signing step, and nothing pushes.
    text = WORKFLOW.read_text(encoding="utf-8")
    assert text.count("secrets.OFFICIAL_CATALOG_SIGNING_KEY") == 2
    assert all("git push" not in str(step.get("run", "")) for step in job["steps"])
    filters = workflow["jobs"]["changes"]["steps"][1]["with"]["filters"]
    assert "v3/server/src/palaia_hub/market/data/starter-index.json" in filters
