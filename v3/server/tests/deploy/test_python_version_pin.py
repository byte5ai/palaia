"""CI and the hub image run the same Python patch release (#912).

``v3/.python-version`` is the one place that names it. The hub image's base
tag and every CI job that installs Python follow it, so the tests no longer
run on a CPython that differs from the shipped one (3.12.11 against 3.12.14
carried a different ``html.parser`` complexity fix).
"""

from __future__ import annotations

import re
from pathlib import Path

V3 = Path(__file__).resolve().parents[3]
PIN = (V3 / ".python-version").read_text().strip()
DOCKERFILE = V3 / "deploy" / "Dockerfile"
WORKFLOWS = [V3.parent / ".github" / "workflows" / n for n in ("v3-ci.yml", "v3-ci-batch.yml")]


def test_the_pin_is_a_full_patch_release() -> None:
    assert re.fullmatch(r"3\.12\.\d+", PIN), PIN


def test_every_python_base_image_carries_the_pinned_patch_release() -> None:
    pattern = r"^FROM python:(\S+?)-slim@sha256:[0-9a-f]{64}"
    tags = re.findall(pattern, DOCKERFILE.read_text(), re.M)
    assert tags, "the Dockerfile has no digest-pinned python base image"
    assert set(tags) == {PIN}, f"Dockerfile python tags {sorted(set(tags))} != {PIN}"


def test_ci_installs_python_from_the_pin_file() -> None:
    for workflow in WORKFLOWS:
        text = workflow.read_text()
        installs = re.findall(r"^\s*run: uv python install (.*)$", text, re.M)
        assert installs, f"{workflow.name} no longer installs Python through uv"
        for command in installs:
            assert "v3/.python-version" in command, f"{workflow.name}: {command}"
