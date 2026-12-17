"""The hub's source archive (sdist) rebuilds the same wheel as the
repository (issue #1091).

The wheel carries the docs site's page sources and the client skills
(``palaia_hub/help_docs``, ``palaia_hub/shipped_skills``) from folders
outside the server package; the sdist once left both out, so a wheel built
from it failed. Builds with ``uv build`` (which fetches the build backend),
so it runs in the CI batch.
"""

from __future__ import annotations

import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parents[1]
V3 = SERVER.parent

pytestmark = pytest.mark.integration


def _uv_build(*args: str) -> None:
    uv = shutil.which("uv")
    if uv is None:
        pytest.fail("`uv` is not on the PATH")
    subprocess.run([uv, "build", *args], check=True, timeout=600)


def _wheel_files(out: Path) -> set[str]:
    (wheel,) = out.glob("*.whl")
    with zipfile.ZipFile(wheel) as archive:
        return {name for name in archive.namelist() if ".dist-info/" not in name}


def test_the_source_archive_builds_the_same_wheel_as_the_repository(tmp_path: Path) -> None:
    sdist_out = tmp_path / "sdist"
    _uv_build("--sdist", "--out-dir", str(sdist_out), str(SERVER))
    (sdist,) = sdist_out.glob("*.tar.gz")
    with tarfile.open(sdist) as archive:
        names = archive.getnames()
    assert any(name.endswith("src/palaia_hub/help_docs/install.md") for name in names)
    assert any(
        name.endswith("src/palaia_hub/shipped_skills/palaia-memory/SKILL.md") for name in names
    )

    from_sdist = tmp_path / "from-sdist"
    _uv_build("--wheel", "--out-dir", str(from_sdist), str(sdist))
    from_repo = tmp_path / "from-repo"
    _uv_build("--wheel", "--out-dir", str(from_repo), str(SERVER))

    files = _wheel_files(from_sdist)
    assert files == _wheel_files(from_repo)
    docs = V3 / "site" / "docs" / "src" / "content" / "docs"
    skills = V3 / "clients" / "skills"
    assert {
        f"palaia_hub/help_docs/{p.relative_to(docs).as_posix()}"
        for p in docs.rglob("*")
        if p.is_file()
    } <= files
    assert {
        f"palaia_hub/shipped_skills/{p.relative_to(skills).as_posix()}"
        for p in skills.rglob("*")
        if p.is_file()
    } <= files
