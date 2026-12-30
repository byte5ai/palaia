"""``v3/deploy/palaia-updater.py``, the host half of the update button
(SPEC-501 amendment 2026-12-09, issue #783), run for real.

Each test runs the shipped program as a subprocess against a temporary data
folder, a fake ``docker`` and ``systemctl`` (driven by one JSON state file)
and a real HTTP server standing in for GHCR and the hub's health check. The
installer it downloads is served from a ``file://`` base, which only the
unit's own environment can set. A real run on a VM is in the PR.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

DEPLOY_ROOT = Path(__file__).resolve().parents[3] / "deploy"
UPDATER = DEPLOY_ROOT / "palaia-updater.py"
INSTALLER = DEPLOY_ROOT / "get-palaia.sh"
SYSTEMD = DEPLOY_ROOT / "pi-image" / "systemd"
REPO = "ghcr.io/byte5ai/palaia"

OLD_ID = "sha256:" + "a" * 64
NEW_ID = "sha256:" + "b" * 64
OLD_DIGEST = "sha256:" + "1" * 64
NEW_DIGEST = "sha256:" + "2" * 64
RID = "6f1c2a4e-8b3d-4c5e-9f00-112233445566"
OTHER_RID = "0a1b2c3d-4e5f-4a6b-8c7d-8e9f00112233"

STATUS_KEYS = {
    "request_id",
    "state",
    "version",
    "from_version",
    "message",
    "log_tail",
    "started_at",
    "finished_at",
}
ISO_UTC = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


# --- a registry and health check that answer over real HTTP ---------------------


class Registry:
    """GHCR's anonymous token + manifest flow. ``published`` maps a tag or
    digest to the version its index annotation carries."""

    def __init__(self) -> None:
        self.published: dict[str, str] = {
            "3.0.0-rc12": "3.0.0-rc12",
            "3.0.0-rc13": "3.0.0-rc13",
            "3.0.0-rc14": "3.0.0-rc14",
            "3.0.0-rc15": "3.0.0-rc15",
            OLD_DIGEST: "3.0.0-rc13",
            NEW_DIGEST: "3.0.0-rc14",
        }
        self.down = False
        self.healthy = True
        self.requests: list[str] = []
        #: Set: the token endpoint answers only once it is cleared (a run
        #: that hangs while it checks the request).
        self.hold = threading.Event()


@pytest.fixture
def registry() -> Iterator[tuple[Registry, str]]:
    state = Registry()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:
            pass

        def _send(self, code: int, body: dict[str, Any] | None = None) -> None:
            data = json.dumps(body or {}).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            state.requests.append(self.path)
            if self.path == "/health":
                self._send(200 if state.healthy else 503, {"status": "ok"})
                return
            if state.down:
                self._send(503)
                return
            if self.path.startswith("/token?"):
                assert "scope=repository:byte5ai/palaia:pull" in self.path
                if state.hold.is_set():
                    for _ in range(300):
                        if not state.hold.is_set():
                            break
                        time.sleep(0.1)
                self._send(200, {"token": "anon"})
                return
            prefix = "/v2/byte5ai/palaia/manifests/"
            if not self.path.startswith(prefix):
                self._send(404)
                return
            if self.headers.get("Authorization") != "Bearer anon":
                self._send(401)
                return
            reference = self.path[len(prefix) :]
            version = state.published.get(reference)
            if version is None:
                self._send(404)
                return
            self._send(
                200,
                {
                    "mediaType": "application/vnd.oci.image.index.v1+json",
                    "annotations": {"org.opencontainers.image.version": version},
                    "manifests": [],
                },
            )

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield state, f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        state.hold.clear()
        server.shutdown()
        server.server_close()


# --- docker and systemctl stand-ins ---------------------------------------------

#: docker: `inspect`, `image inspect`, `pull` and `rm` against state.json;
#: `create <ref>` and `cp <id>:<dir>/. <folder>` hand out the files an image's
#: `tools_helper` lists (the AI tools helper in the image's
#: /usr/share/palaia/tools-helper) and `pi_updater` (the Pi's updater in
#: /usr/share/palaia/pi-updater); `fake-run <name> <ref>` (used by the fake
#: installer and systemctl) starts
#: the container on that image, or leaves it stopped for a `crash` image. An
#: add-on supervisor (`*-addons`) has its own health check: healthy unless
#: the image is `crash_addons` (stopped) or `unhealthy_addons`.
FAKE_DOCKER = r"""
import json, os, sys
path = sys.argv[1]
args = sys.argv[2:]
with open(path) as f:
    s = json.load(f)
s["calls"].append(" ".join(args))

def save():
    with open(path, "w") as f:
        json.dump(s, f)

def resolve(ref):
    if ref in s["images"]:
        return ref
    if ref in s["tags"]:
        return s["tags"][ref]
    for image_id, info in s["images"].items():
        if ref in info.get("RepoDigests", []):
            return image_id
    return None

code = 0
if args[0] == "inspect" and args[1] != "--format":
    print(json.dumps([{"Image": s["containers"][name]["image"]} for name in args[1:]]))
elif args[0] == "ps":
    print("\n".join(s["containers"]))
elif args[:2] == ["image", "ls"]:
    print("\n".join(s["images"]))
elif args[:2] == ["image", "rm"]:
    # As Docker: a tag goes alone while the image has others; without
    # --force an image a container uses or with several tags stays.
    image_id = resolve(args[2])
    info = s["images"].get(image_id)
    tags = info["RepoTags"] if info else []
    used = any(c["image"] == image_id for c in s["containers"].values())
    if info is None or (len(tags) > 1 and args[2] == image_id):
        code = 1
    elif len(tags) > 1:
        tags.remove(args[2]); s["tags"].pop(args[2], None)
    elif used:
        code = 1
    else:
        del s["images"][image_id]
        s["tags"] = {tag: i for tag, i in s["tags"].items() if i != image_id}
elif args[0] == "inspect":
    c = s["containers"].get(args[-1])
    if c is None:
        code = 1
    elif args[2] == "{{.Image}}":
        print(c["image"])
    elif args[2] == "{{.State.Running}}":
        print("true" if c["running"] else "false")
    elif args[2] == "{{if .State.Health}}{{.State.Health.Status}}{{end}}":
        print(c.get("health", ""))
elif args[:2] == ["image", "inspect"]:
    found = [resolve(ref) for ref in args[2:]]
    if None in found:
        print("[]"); code = 1
    else:
        print(json.dumps([s["images"][image_id] for image_id in found]))
elif args[0] == "pull":
    target = s["pullable"].get(args[1])
    if target is None and resolve(args[1]) is not None and "@" in args[1]:
        target = resolve(args[1])
    if target is None:
        print("Error response from daemon: manifest unknown", file=sys.stderr); code = 1
    else:
        s["tags"][args[1]] = target
        print("Status: Downloaded newer image for " + args[1])
elif args[0] == "rm":
    s["containers"].pop(args[-1], None)
    s.setdefault("created", {}).pop(args[-1], None)
elif args[0] == "create":
    image_id = resolve(args[1])
    if image_id is None:
        code = 1
    else:
        s["serial"] = s.get("serial", 0) + 1
        cid = "%064x" % s["serial"]
        s.setdefault("created", {})[cid] = image_id
        print(cid)
elif args[0] == "cp":
    cid, folder = args[1].split(":", 1)
    image_id = s.get("created", {}).get(cid)
    key = {
        "/usr/share/palaia/tools-helper/.": "tools_helper",
        "/usr/share/palaia/pi-updater/.": "pi_updater",
    }.get(folder)
    files = s["images"].get(image_id, {}).get(key) if image_id and key else None
    if not files:
        print("Error: Could not find the file in container", file=sys.stderr); code = 1
    else:
        for name, text in files.items():
            with open(os.path.join(args[2], name), "w") as f:
                f.write(text)
elif args[0] == "fake-run":
    image_id = resolve(args[2])
    info = s["images"].get(image_id, {})
    crash = image_id is None or info.get("crash", False)
    supervisor = args[1].endswith("-addons")
    crash = crash or (supervisor and info.get("crash_addons", False))
    s["containers"][args[1]] = {"image": image_id or "missing", "running": not crash}
    if supervisor:
        unhealthy = crash or info.get("unhealthy_addons", False)
        s["containers"][args[1]]["health"] = "unhealthy" if unhealthy else "healthy"
save()
sys.exit(code)
"""

FAKE_SYSTEMCTL = r"""
import json, os, subprocess, sys
state, docker, env_file, default = sys.argv[1:5]
args = sys.argv[5:]
with open(state) as f:
    s = json.load(f)
s["calls"].append("systemctl " + " ".join(args))
with open(state, "w") as f:
    json.dump(s, f)
if args[:1] == ["is-active"]:
    if s.get("silent"):
        sys.exit(1)
    down = s.get("watcher_down") or args[-1] in s.get("units_down", [])
    sys.exit(3 if down else 0)
# `units_down`: units that are not active (inactive or failed). As systemd has
# it, `restart` and `start` start such a unit and `try-restart` leaves it off.
# `broken_units`: {unit: marker}: a unit whose file holds the marker fails when
# it is started. `failed_units`: units that failed too often; they are not
# started before a `reset-failed`.
down = set(s.get("units_down", []))
failed = set(s.get("failed_units", []))
code = 0
for unit in [a for a in args[1:] if a.startswith(("palaia-tools.", "palaia-updater."))]:
    if args[0] == "stop":
        down.add(unit)
    elif args[0] == "reset-failed":
        failed.discard(unit)
    elif args[0] in ("start", "restart") or (args[0] == "try-restart" and unit not in down):
        marker = s.get("broken_units", {}).get(unit)
        broken = False
        if marker:
            with open(os.path.join(s["unit_dir"], unit)) as f:
                broken = marker in f.read()
        if broken and s.get("start_limit"):
            failed.add(unit)
        if broken or unit in failed:
            down.add(unit)
            code = 1
        else:
            down.discard(unit)
s["units_down"], s["failed_units"] = sorted(down), sorted(failed)
with open(state, "w") as f:
    json.dump(s, f)
if code:
    sys.exit(code)
# Both units read PALAIA_IMAGE from the same environment file.
CONTAINERS = {"palaia.service": "palaia", "palaia-addons.service": "palaia-addons"}
if args[:1] == ["restart"] and args[1] in CONTAINERS:
    image = default
    if os.path.exists(env_file):
        for line in open(env_file):
            if line.startswith("PALAIA_IMAGE="):
                image = line.strip().split("=", 1)[1]
    for unit in args[1:]:
        subprocess.run([docker, "fake-run", CONTAINERS[unit], image], check=True)
"""


def tools_helper_files(version: str, user: str | None = None) -> dict[str, str]:
    """The AI tools helper and its two units of ``version``: as the image
    carries them (``@HELPER_USER@`` in the service), or rendered for
    ``user``."""
    return {
        "palaia-tools-helper.py": f"# the AI tools helper, {version}\n",
        "palaia-tools.socket": f"[Socket]\n# {version}\nListenStream=/run/helper.sock\n",
        "palaia-tools.service": f"[Service]\n# {version}\nUser={user or '@HELPER_USER@'}\n",
    }


UPDATER_FILES = (
    "palaia-updater",
    "updater.conf",
    "palaia-updater.path",
    "palaia-updater.service",
    "palaia-updater-setup.service",
)


def updater_files(version: str, cfg: dict[str, Any]) -> dict[str, str]:
    """The Pi's updater as an image of ``version`` carries it: this program
    (marked with the version), the configuration ``cfg`` and the units (the
    path unit's ``@HOST_DIR@`` not yet filled in)."""
    return {
        "palaia-updater": UPDATER.read_text(encoding="utf-8") + f"# {version}\n",
        "updater.conf": json.dumps({**cfg, "version_note": version}, indent=2) + "\n",
        "palaia-updater.path": "[Path]\nPathExists=@HOST_DIR@/update-request.json\n",
        "palaia-updater.service": f"[Service]\n# {version}\n",
        "palaia-updater-setup.service": f"[Service]\n# setup {version}\n",
    }


class Host:
    """One server: its data folder, configuration and stand-ins."""

    def __init__(self, tmp_path: Path, registry_url: str, kind: str = "installer") -> None:
        self.tmp = tmp_path
        self.registry_url = registry_url
        self.data = tmp_path / "volume" / "_data"
        self.host = self.data / "host"
        self.host.mkdir(parents=True)
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        self.srv = tmp_path / "srv"
        self.srv.mkdir()
        self.work = tmp_path / "work"
        self.work.mkdir()
        self.config = tmp_path / "etc" / "updater.conf"
        self.config.parent.mkdir()
        self.env_file = tmp_path / "etc" / "palaia.env"
        self.state_file = tmp_path / "state.json"
        self.lock = tmp_path / "updater.lock"
        self.write_state(
            {
                "containers": {
                    "palaia": {"image": OLD_ID, "running": True},
                    "palaia-addons": {"image": OLD_ID, "running": True, "health": "healthy"},
                },
                "images": {
                    OLD_ID: {
                        "Id": OLD_ID,
                        "RepoDigests": [f"{REPO}@{OLD_DIGEST}"],
                        "RepoTags": [f"{REPO}:3.0.0-rc13"],
                        "Config": {"Labels": {}},
                    },
                    NEW_ID: {
                        "Id": NEW_ID,
                        "RepoDigests": [f"{REPO}@{NEW_DIGEST}"],
                        "RepoTags": [],
                        "Config": {"Labels": {"org.opencontainers.image.version": "3.0.0-rc14"}},
                    },
                },
                "tags": {f"{REPO}:3.0.0-rc13": OLD_ID},
                "pullable": {f"{REPO}:3.0.0-rc14": NEW_ID},
                "calls": [],
            }
        )
        self._tool("docker", FAKE_DOCKER, str(self.state_file))
        self._tool(
            "systemctl",
            FAKE_SYSTEMCTL,
            str(self.state_file),
            str(self.bin / "docker"),
            str(self.env_file),
            f"{REPO}:beta",
        )
        cfg: dict[str, Any] = {"kind": kind, "host_dir": str(self.host), "container": "palaia"}
        if kind == "installer":
            cfg["install_options"] = {"PALAIA_NO_TAILSCALE": "1", "PALAIA_CLOUD": "0"}
        else:
            cfg.update(
                services=["palaia.service", "palaia-addons.service"],
                addons_container="palaia-addons",
                env_file=str(self.env_file),
                health_url=f"{registry_url}/health",
                tools_helper={
                    "user": "palaia-tools",
                    "helper_file": str(self.helper_file),
                    "unit_dir": str(self.unit_dir),
                },
                updater={"program": str(self.program), "unit_dir": str(self.unit_dir)},
            )
            # The helper and its units as the image this Pi was flashed with
            # wrote them; each image carries its own version of them.
            state = self.state()
            for image_id, version in ((OLD_ID, "rc13"), (NEW_ID, "rc14")):
                state["images"][image_id]["tools_helper"] = tools_helper_files(version)
            self.write_state(state)
            for name, text in tools_helper_files("rc13", user="palaia-tools").items():
                path = self.tools_path(name)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
                path.chmod(0o644)
            # This updater as the flashed image installed it, and the new
            # image's version of it (configured for this test's folders).
            state = self.state()
            state["images"][NEW_ID]["pi_updater"] = updater_files("rc14", cfg)
            self.write_state(state)
            for name, text in updater_files("rc13", cfg).items():
                if name == "updater.conf":
                    continue
                path = self.updater_path(name)
                if name == "palaia-updater.path":
                    text = text.replace("@HOST_DIR@", str(self.host))
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
                path.chmod(0o755 if name == "palaia-updater" else 0o644)
        self.config.write_text(json.dumps(cfg), encoding="utf-8")
        self.config.chmod(0o644)

    @property
    def helper_file(self) -> Path:
        return self.tmp / "usr" / "local" / "lib" / "palaia" / "palaia-tools-helper.py"

    @property
    def unit_dir(self) -> Path:
        return self.tmp / "etc" / "systemd" / "system"

    @property
    def program(self) -> Path:
        return self.tmp / "usr" / "local" / "lib" / "palaia" / "palaia-updater"

    def updater_path(self, name: str) -> Path:
        if name == "palaia-updater":
            return self.program
        if name == "updater.conf":
            return self.config
        return self.unit_dir / name

    def updater_state(self) -> dict[str, str]:
        return {name: self.updater_path(name).read_text(encoding="utf-8") for name in UPDATER_FILES}

    def tools_path(self, name: str) -> Path:
        return self.helper_file if name == "palaia-tools-helper.py" else self.unit_dir / name

    def tools_files(self) -> dict[str, str]:
        return {
            name: self.tools_path(name).read_text(encoding="utf-8")
            for name in ("palaia-tools-helper.py", "palaia-tools.socket", "palaia-tools.service")
        }

    def _tool(self, name: str, source: str, *fixed: str) -> None:
        script = self.tmp / f"{name}.py"
        script.write_text(source, encoding="utf-8")
        quoted = " ".join(f'"{arg}"' for arg in (str(script), *fixed))
        path = self.bin / name
        path.write_text(f'#!/bin/sh\nexec "{sys.executable}" {quoted} "$@"\n', encoding="utf-8")
        path.chmod(0o755)

    def write_state(self, state: dict[str, Any]) -> None:
        self.state_file.write_text(json.dumps(state), encoding="utf-8")

    def state(self) -> dict[str, Any]:
        return json.loads(self.state_file.read_text(encoding="utf-8"))

    def calls(self) -> list[str]:
        return list(self.state()["calls"])

    def env(self, **extra: str) -> dict[str, str]:
        return {
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "HOME": str(self.tmp),
            "PALAIA_UPDATER_CONFIG": str(self.config),
            "PALAIA_UPDATER_LOCK": str(self.lock),
            "PALAIA_UPDATER_WORK": str(self.work),
            "PALAIA_UPDATER_DATA_UID": str(os.getuid()),
            "PALAIA_UPDATER_INSTALLER_BASE": self.srv.as_uri(),
            "PALAIA_UPDATER_REGISTRY": self.registry_url,
            "PALAIA_UPDATER_POLL": "0.05",
            "PALAIA_UPDATER_HEALTH_TIMEOUT": "3",
            **extra,
        }

    def request(self, version: str = "3.0.0-rc14", rid: str = RID, **fields: Any) -> None:
        document: dict[str, Any] = {
            "action": "update",
            "version": version,
            "request_id": rid,
            "requested_at": "2026-12-09T10:00:00Z",
        }
        document.update(fields)
        self.write_request(json.dumps(document).encode())

    def write_request(self, raw: bytes) -> None:
        tmp = self.host / ".update-request.json.tmp"
        tmp.write_bytes(raw)
        tmp.rename(self.host / "update-request.json")

    def run(self, *args: str, **extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-I", str(UPDATER), *(args or ("run",))],
            env=self.env(**extra),
            capture_output=True,
            text=True,
            timeout=60,
            stdin=subprocess.DEVNULL,
            check=False,
        )

    def status(self) -> dict[str, Any]:
        return json.loads((self.host / "update-status.json").read_text(encoding="utf-8"))

    def serve_installer(self, version: str, body: str, *, complete: bool = True) -> None:
        """An installer at <base>/v3.<version>/install that runs ``body``
        (sh, with $DOCKER the fake docker and $OUT a folder for notes)."""
        out = self.tmp / "out"
        out.mkdir(exist_ok=True)
        text = (
            "#!/bin/sh\n"
            f'DOCKER="{self.bin / "docker"}"\n'
            f'OUT="{out}"\n'
            f'HOST="{self.host}"\n'
            'n=$(ls "$OUT" | grep -c "^env-" || true)\n'
            'env | sort > "$OUT/env-$((n + 1))"\n' + body + "\nexit 0\n"
        )
        if complete:
            text += ": <<'PALAIA_INSTALLER'\n# palaia installer: end\nPALAIA_INSTALLER\n"
        target = self.srv / f"v3.{version}" / "install"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def installer_envs(self) -> list[dict[str, str]]:
        out = self.tmp / "out"
        envs = []
        for path in sorted(out.glob("env-*")):
            pairs = (line.split("=", 1) for line in path.read_text().splitlines() if "=" in line)
            envs.append(dict(pairs))
        return envs

    def leftovers(self) -> list[str]:
        return sorted(
            name
            for name in os.listdir(self.host)
            if name not in ("update-status.json", "updater.json")
        )


#: The installer's own update path: pull the pinned image, replace the
#: hub's container and then its add-on supervisor's, start both.
GOOD_INSTALL = (
    '"$DOCKER" pull "$PALAIA_IMAGE" || exit 1\n'
    '"$DOCKER" rm -f "$PALAIA_CONTAINER_NAME"\n'
    '"$DOCKER" fake-run "$PALAIA_CONTAINER_NAME" "$PALAIA_IMAGE"\n'
    '"$DOCKER" rm -f "$PALAIA_CONTAINER_NAME-addons"\n'
    '"$DOCKER" fake-run "$PALAIA_CONTAINER_NAME-addons" "$PALAIA_IMAGE"\n'
)


@pytest.fixture
def host(tmp_path: Path, registry: tuple[Registry, str]) -> Host:
    return Host(tmp_path, registry[1])


@pytest.fixture
def pi(tmp_path: Path, registry: tuple[Registry, str]) -> Host:
    return Host(tmp_path, registry[1], kind="pi")


# --- the shipped files ----------------------------------------------------------


def _heredoc(name: str) -> str:
    text = INSTALLER.read_text(encoding="utf-8")
    match = re.search(rf"<<'{name}'\n(.*?)^{name}$", text, re.S | re.M)
    assert match, f"get-palaia.sh no longer embeds a '{name}' heredoc"
    return match.group(1)


def test_the_installer_embeds_this_exact_program() -> None:
    assert _heredoc("PALAIA_UPDATER") == UPDATER.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("heredoc", "unit"),
    [
        ("PALAIA_UPDATER_PATH", "palaia-updater.path"),
        ("PALAIA_UPDATER_SERVICE", "palaia-updater.service"),
    ],
)
def test_installer_and_pi_install_the_same_units(heredoc: str, unit: str) -> None:
    assert _heredoc(heredoc) == (SYSTEMD / unit).read_text(encoding="utf-8")


def _directives(path: Path) -> list[str]:
    return [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith(("#", ";"))
    ]


def test_the_path_unit_starts_the_updater_when_a_request_appears() -> None:
    lines = _directives(SYSTEMD / "palaia-updater.path")
    assert "PathExists=@HOST_DIR@/update-request.json" in lines
    assert "Unit=palaia-updater.service" in lines
    assert "WantedBy=multi-user.target" in lines


def test_the_service_runs_the_installed_program_once_and_listens_nowhere() -> None:
    lines = _directives(SYSTEMD / "palaia-updater.service")
    assert "Type=oneshot" in lines
    assert "ExecStart=/usr/bin/python3 -I /usr/local/lib/palaia/palaia-updater run" in lines
    # After every end of a run, also a kill or crash: no status stays `running`.
    assert "ExecStopPost=/usr/bin/python3 -I /usr/local/lib/palaia/palaia-updater finish" in lines
    # Once at boot as well, for an update cut off by a power loss.
    assert "WantedBy=multi-user.target" in lines
    assert not any(line.startswith(("Listen", "Sockets=")) for line in lines)
    assert not list(SYSTEMD.glob("*.socket"))


_SYSTEMD_ANALYZE = shutil.which("systemd-analyze")


@pytest.mark.skipif(_SYSTEMD_ANALYZE is None, reason="needs systemd-analyze (a systemd host)")
def test_the_units_pass_systemd_analyze_verify(tmp_path: Path) -> None:
    assert _SYSTEMD_ANALYZE is not None
    program = tmp_path / "palaia-updater"
    shutil.copy(UPDATER, program)
    python = shutil.which("python3") or sys.executable
    service = (SYSTEMD / "palaia-updater.service").read_text(encoding="utf-8")
    service = service.replace("/usr/bin/python3", python).replace(
        "/usr/local/lib/palaia/palaia-updater", str(program)
    )
    (tmp_path / "palaia-updater.service").write_text(service, encoding="utf-8")
    path_unit = (SYSTEMD / "palaia-updater.path").read_text(encoding="utf-8")
    (tmp_path / "palaia-updater.path").write_text(
        path_unit.replace("@HOST_DIR@", str(tmp_path / "host")), encoding="utf-8"
    )
    result = subprocess.run(
        [
            _SYSTEMD_ANALYZE,
            "verify",
            str(tmp_path / "palaia-updater.path"),
            str(tmp_path / "palaia-updater.service"),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    complaints = [
        line for line in (result.stdout + result.stderr).splitlines() if "palaia-updater" in line
    ]
    assert result.returncode == 0 and not complaints, result.stdout + result.stderr


# --- requests it rejects ----------------------------------------------------------

_VALID = {
    "action": "update",
    "version": "3.0.0-rc14",
    "request_id": RID,
    "requested_at": "2026-12-09T10:00:00Z",
}


def _doc(**changes: Any) -> bytes:
    document = {**_VALID, **changes}
    return json.dumps({k: v for k, v in document.items() if v is not None}).encode()


REJECTED = [
    ("not-json", b"{update", None, "not valid JSON"),
    ("not-an-object", b'["update"]', None, "not a JSON object"),
    ("empty", b"", None, "not valid JSON"),
    ("extra-field", _doc(image="evil/image:latest"), RID, "exactly the fields"),
    ("missing-field", _doc(requested_at=None), RID, "exactly the fields"),
    (
        "duplicate-field",
        _doc()[:-1] + b', "version": "9.9.9"}',
        None,
        "not valid JSON",
    ),
    ("wrong-action", _doc(action="downgrade"), RID, "action must be 'update'"),
    ("number-version", _doc(version=3), RID, "text value"),
    ("short-version", _doc(version="3.0"), RID, "not a version number"),
    ("v-prefix", _doc(version="v3.0.0-rc14"), RID, "not a version number"),
    ("trailing-newline", _doc(version="3.0.0-rc14\n"), RID, "not a version number"),
    ("shell", _doc(version="3.0.0;reboot"), RID, "not a version number"),
    ("path", _doc(version="3.0.0-rc14/../../x"), RID, "not a version number"),
    ("bad-request-id", _doc(request_id="42"), None, "request_id is not a UUID"),
    ("not-uuid4", _doc(request_id="6f1c2a4e-8b3d-1c5e-9f00-112233445566"), None, "not a UUID"),
    ("bad-time", _doc(requested_at="yesterday"), RID, "ISO-8601"),
    ("local-time", _doc(requested_at="2026-12-09T10:00:00+01:00"), RID, "ISO-8601"),
    ("too-large", _doc(version="3.0.0-rc14") + b" " * 5000, None, "at most 4 KB"),
    ("unpublished", _doc(version="3.0.0-rc99"), RID, "3.0.0-rc99 is not published"),
    ("older", _doc(version="3.0.0-rc12"), RID, "not newer than the running 3.0.0-rc13"),
    ("same", _doc(version="3.0.0-rc13"), RID, "not newer than the running 3.0.0-rc13"),
]


@pytest.mark.parametrize(
    ("raw", "request_id", "reason"),
    [case[1:] for case in REJECTED],
    ids=[case[0] for case in REJECTED],
)
def test_a_request_that_is_not_an_update_to_a_published_newer_version_is_rejected(
    host: Host, raw: bytes, request_id: str | None, reason: str
) -> None:
    host.serve_installer("3.0.0-rc14", GOOD_INSTALL)
    host.serve_installer("3.0.0-rc99", GOOD_INSTALL)
    host.write_request(raw)
    result = host.run()
    assert result.returncode == 0, result.stdout + result.stderr
    status = host.status()
    assert status["state"] == "rejected", status
    assert reason in status["message"]
    assert status["request_id"] == request_id
    assert status["from_version"] == "3.0.0-rc13"
    # Nothing was downloaded, pulled or replaced; the request is gone.
    assert host.installer_envs() == []
    assert not [call for call in host.calls() if call.startswith(("pull", "rm", "fake-run"))]
    assert host.state()["containers"]["palaia"] == {"image": OLD_ID, "running": True}
    assert host.leftovers() == []


def test_a_registry_it_cannot_reach_rejects_and_changes_nothing(
    host: Host, registry: tuple[Registry, str]
) -> None:
    host.serve_installer("3.0.0-rc14", GOOD_INSTALL)
    # The running version is known from a label, so only the check fails.
    state = host.state()
    state["images"][OLD_ID]["Config"]["Labels"] = {"org.opencontainers.image.version": "3.0.0-rc13"}
    host.write_state(state)
    registry[0].down = True
    host.request()
    host.run()
    status = host.status()
    assert status["state"] == "rejected"
    assert "Could not ask the image registry whether 3.0.0-rc14 exists" in status["message"]
    assert host.installer_envs() == []


def test_without_a_known_running_version_nothing_is_changed(host: Host) -> None:
    state = host.state()
    state["images"][OLD_ID]["RepoDigests"] = []
    host.write_state(state)
    host.serve_installer("3.0.0-rc14", GOOD_INSTALL)
    host.request()
    host.run()
    assert host.status()["state"] == "rejected"
    assert "Could not tell which version" in host.status()["message"]
    assert host.installer_envs() == []


def test_a_request_while_another_runs_is_rejected(host: Host) -> None:
    """A second updater process (the lock is held) consumes the request and
    rejects it instead of waiting or acting."""
    host.serve_installer("3.0.0-rc14", GOOD_INSTALL)
    host.request()
    fd = os.open(host.lock, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        result = host.run()
    finally:
        os.close(fd)
    assert result.returncode == 0, result.stderr
    status = host.status()
    assert status["state"] == "rejected"
    assert status["request_id"] == RID
    assert "Another update" in status["message"]
    assert host.installer_envs() == []
    assert host.leftovers() == []


def test_a_request_that_arrives_during_an_update_is_rejected_at_once(host: Host) -> None:
    """While the installer runs, a new request is consumed and rejected; the
    update itself goes on and ends with its own status."""
    host.serve_installer(
        "3.0.0-rc14",
        'touch "$OUT/started"\n'
        "i=0\n"
        # Wait for the outcome that is checked (the status names the second
        # request), not for a step before it: the updater consumes the
        # request first and writes the rejection a moment later.
        f'until grep -q "{OTHER_RID}" "$HOST/update-status.json" 2>/dev/null; do\n'
        "  i=$((i + 1)); [ $i -lt 400 ] || exit 3; sleep 0.05\n"
        "done\n"
        'cp "$HOST/update-status.json" "$OUT/status-after-second"\n' + GOOD_INSTALL,
    )
    host.request()
    out = host.tmp / "out"

    def second() -> None:
        for _ in range(400):
            if (out / "started").exists():
                break
            time.sleep(0.05)
        host.request(version="3.0.0-rc15", rid=OTHER_RID)
        (out / "second-written").touch()

    writer = threading.Thread(target=second)
    writer.start()
    result = host.run()
    writer.join()
    assert result.returncode == 0, result.stdout + result.stderr
    during = json.loads((out / "status-after-second").read_text(encoding="utf-8"))
    assert during["request_id"] == OTHER_RID
    assert during["state"] == "rejected"
    assert "Another update (to 3.0.0-rc14) is running" in during["message"]
    final = host.status()
    assert (final["request_id"], final["state"]) == (RID, "done")
    assert len(host.installer_envs()) == 1
    assert host.leftovers() == []


@pytest.mark.parametrize("kind", ["symlink", "fifo"])
def test_a_request_that_is_not_a_plain_file_is_never_followed(host: Host, kind: str) -> None:
    """The hub's user owns host/: a link to another file (here a valid
    request elsewhere) or a FIFO is rejected without being read."""
    elsewhere = host.tmp / "elsewhere.json"
    elsewhere.write_bytes(_doc())
    target = host.host / "update-request.json"
    if kind == "symlink":
        target.symlink_to(elsewhere)
    else:
        os.mkfifo(target)
    host.serve_installer("3.0.0-rc14", GOOD_INSTALL)
    result = host.run()
    assert result.returncode == 0, result.stderr
    assert host.status()["state"] == "rejected"
    assert "not a plain file" in host.status()["message"]
    assert elsewhere.read_bytes() == _doc()
    assert host.installer_envs() == []
    assert host.leftovers() == []


def test_a_status_link_planted_by_the_hub_user_is_replaced_not_followed(host: Host) -> None:
    victim = host.tmp / "victim"
    victim.write_text("keep\n", encoding="utf-8")
    (host.host / "update-status.json").symlink_to(victim)
    host.write_request(b"{")
    host.run()
    assert victim.read_text(encoding="utf-8") == "keep\n"
    assert not (host.host / "update-status.json").is_symlink()
    assert host.status()["state"] == "rejected"


def test_a_linked_host_folder_is_refused(host: Host) -> None:
    real = host.tmp / "real-host"
    real.mkdir()
    shutil.rmtree(host.host)
    host.host.symlink_to(real)
    (real / "update-request.json").write_bytes(_doc())
    result = host.run()
    assert result.returncode == 1
    assert "cannot start" in result.stdout
    assert sorted(os.listdir(real)) == ["update-request.json"]


# --- the status file and the request's lifecycle ----------------------------------


def test_the_status_has_the_contract_shape(host: Host) -> None:
    host.serve_installer(
        "3.0.0-rc14",
        'cp "$HOST/update-status.json" "$OUT/status-running"\n'
        'echo "palaia: pulling $PALAIA_IMAGE ..."\n' + GOOD_INSTALL,
    )
    host.request()
    host.run()
    running = json.loads((host.tmp / "out" / "status-running").read_text(encoding="utf-8"))
    final = host.status()
    for status in (running, final):
        assert set(status) == STATUS_KEYS
        assert status["request_id"] == RID
        assert (status["version"], status["from_version"]) == ("3.0.0-rc14", "3.0.0-rc13")
        assert isinstance(status["message"], str) and status["message"]
        assert isinstance(status["log_tail"], list)
        assert all(isinstance(line, str) for line in status["log_tail"])
        assert ISO_UTC.fullmatch(status["started_at"])
    assert running["state"] == "running"
    assert running["finished_at"] is None
    assert final["state"] == "done"
    assert ISO_UTC.fullmatch(final["finished_at"])
    assert final["started_at"] == running["started_at"]
    assert any("pulling ghcr.io/byte5ai/palaia:3.0.0-rc14" in line for line in final["log_tail"])
    mode = stat.S_IMODE((host.host / "update-status.json").stat().st_mode)
    assert mode == 0o644


def test_the_log_tail_is_short_and_masks_keys(host: Host) -> None:
    host.serve_installer(
        "3.0.0-rc14",
        'i=0; while [ $i -lt 50 ]; do echo "line $i"; i=$((i + 1)); done\n'
        'echo "key tskey-auth-abc123XYZ in a line"\n'
        "exit 1\n",
    )
    host.request()
    host.run()
    tail = host.status()["log_tail"]
    assert 0 < len(tail) <= 20
    assert not any("abc123XYZ" in line for line in tail)
    assert any("tskey-…" in line for line in tail)


def test_a_request_taken_by_an_interrupted_run_is_cleared(host: Host) -> None:
    (host.host / "update-request.json.taken").write_bytes(_doc())
    (host.host / "update-status.json").write_text(
        json.dumps({"request_id": RID, "state": "running", "version": "3.0.0-rc14"}),
        encoding="utf-8",
    )
    result = host.run()
    assert result.returncode == 0
    assert host.leftovers() == []
    assert host.status()["state"] == "failed"
    assert "stopped before it finished" in host.status()["message"]
    assert host.installer_envs() == []


def test_without_a_request_it_does_nothing(host: Host) -> None:
    result = host.run()
    assert result.returncode == 0
    assert not (host.host / "update-status.json").exists()
    assert host.calls() == []


# --- an installer install -----------------------------------------------------------


def test_an_update_runs_that_releases_installer_with_the_image_pinned(host: Host) -> None:
    host.serve_installer("3.0.0-rc14", GOOD_INSTALL)
    host.request()
    result = host.run()
    assert result.returncode == 0, result.stdout + result.stderr
    status = host.status()
    assert status["state"] == "done", status
    assert status["message"] == "palaia was updated from 3.0.0-rc13 to 3.0.0-rc14."
    [env] = host.installer_envs()
    assert env["PALAIA_IMAGE"] == f"{REPO}:3.0.0-rc14"
    # The options this install was made with; nothing of the updater's own.
    assert env["PALAIA_CONTAINER_NAME"] == "palaia"
    assert env["PALAIA_NO_TAILSCALE"] == "1"
    assert env["PALAIA_CLOUD"] == "0"
    assert not [key for key in env if key.startswith("PALAIA_UPDATER")]
    assert host.state()["containers"]["palaia"] == {"image": NEW_ID, "running": True}
    assert host.state()["containers"]["palaia-addons"]["image"] == NEW_ID
    assert host.leftovers() == []
    assert os.listdir(host.work) == []


def test_the_installer_url_comes_from_the_unit_never_the_request(host: Host) -> None:
    """Only `v3.<version>/install` under the configured base is fetched; a
    request has no field to name another."""
    elsewhere = host.tmp / "elsewhere"
    elsewhere.mkdir()
    host.serve_installer("3.0.0-rc14", GOOD_INSTALL)
    host.request()
    host.run(PALAIA_UPDATER_INSTALLER_BASE=elsewhere.as_uri())
    assert host.status()["state"] == "failed"
    assert "Could not download the installer of 3.0.0-rc14" in host.status()["message"]
    assert host.installer_envs() == []


def test_a_missing_installer_download_leaves_the_old_version(host: Host) -> None:
    host.request()
    host.run()
    status = host.status()
    assert status["state"] == "failed"
    assert "nothing was changed, palaia still runs 3.0.0-rc13" in status["message"]
    assert host.state()["containers"]["palaia"] == {"image": OLD_ID, "running": True}
    assert not [call for call in host.calls() if call.startswith("pull")]


def test_an_installer_that_arrived_cut_short_never_runs(host: Host) -> None:
    host.serve_installer("3.0.0-rc14", GOOD_INSTALL, complete=False)
    host.request()
    host.run()
    assert host.status()["state"] == "failed"
    assert host.installer_envs() == []
    assert host.state()["containers"]["palaia"] == {"image": OLD_ID, "running": True}


def test_a_failed_pull_leaves_the_old_version_running(host: Host) -> None:
    state = host.state()
    state["pullable"] = {}
    host.write_state(state)
    host.serve_installer("3.0.0-rc14", GOOD_INSTALL)
    host.request()
    host.run()
    status = host.status()
    assert status["state"] == "failed"
    assert (
        status["message"] == "The update to 3.0.0-rc14 did not work; palaia still runs 3.0.0-rc13."
    )
    assert any("manifest unknown" in line for line in status["log_tail"])
    assert host.state()["containers"]["palaia"] == {"image": OLD_ID, "running": True}
    assert len(host.installer_envs()) == 1


def test_a_failed_start_goes_back_to_the_version_before(host: Host) -> None:
    """The new container does not start: the installer runs once more with
    the exact image that ran before (its digest)."""
    state = host.state()
    state["images"][NEW_ID]["crash"] = True
    host.write_state(state)
    host.serve_installer(
        "3.0.0-rc14", GOOD_INSTALL + '[ "$PALAIA_IMAGE" != "' + REPO + ':3.0.0-rc14" ] || exit 1\n'
    )
    host.request()
    host.run()
    status = host.status()
    assert status["state"] == "failed"
    assert (
        status["message"]
        == "The update to 3.0.0-rc14 did not work; palaia went back to 3.0.0-rc13."
    )
    first, second = host.installer_envs()
    assert first["PALAIA_IMAGE"] == f"{REPO}:3.0.0-rc14"
    assert second["PALAIA_IMAGE"] == f"{REPO}@{OLD_DIGEST}"
    assert host.state()["containers"]["palaia"] == {"image": OLD_ID, "running": True}


def test_when_going_back_fails_too_it_says_so(host: Host) -> None:
    state = host.state()
    state["images"][NEW_ID]["crash"] = True
    state["images"][OLD_ID]["crash"] = True
    host.write_state(state)
    host.serve_installer("3.0.0-rc14", GOOD_INSTALL + "exit 1\n")
    host.request()
    host.run()
    assert host.status()["state"] == "failed"
    assert "going back to 3.0.0-rc13 did not work either" in host.status()["message"]


def test_an_installer_that_succeeds_without_the_new_version_is_a_failure(host: Host) -> None:
    host.serve_installer("3.0.0-rc14", "true\n")
    host.request()
    host.run()
    assert host.status()["state"] == "failed"
    assert "palaia still runs 3.0.0-rc13" in host.status()["message"]


@pytest.mark.parametrize("fault", ["crash_addons", "unhealthy_addons"])
def test_an_update_whose_add_on_supervisor_does_not_start_is_rolled_back(
    host: Host, fault: str
) -> None:
    """The new hub answers but its add-on supervisor exits, or never turns
    healthy: no add-on can run, so the update failed, even when the
    installer said it went well, and both go back to the version before."""
    state = host.state()
    state["images"][NEW_ID][fault] = True
    host.write_state(state)
    host.serve_installer("3.0.0-rc14", GOOD_INSTALL)
    host.request()
    host.run()
    status = host.status()
    assert status["state"] == "failed", status
    assert (
        status["message"]
        == "The update to 3.0.0-rc14 did not work; palaia went back to 3.0.0-rc13."
    )
    assert any("palaia-addons, which runs palaia's add-ons" in line for line in status["log_tail"])
    first, second = host.installer_envs()
    assert first["PALAIA_IMAGE"] == f"{REPO}:3.0.0-rc14"
    assert second["PALAIA_IMAGE"] == f"{REPO}@{OLD_DIGEST}"
    containers = host.state()["containers"]
    assert containers["palaia"] == {"image": OLD_ID, "running": True}
    assert containers["palaia-addons"] == {"image": OLD_ID, "running": True, "health": "healthy"}


def test_going_back_needs_the_supervisor_too(host: Host) -> None:
    """The old version's supervisor does not start again either: going
    back did not work, and the status says so."""
    state = host.state()
    state["images"][NEW_ID]["crash_addons"] = True
    state["images"][OLD_ID]["crash_addons"] = True
    host.write_state(state)
    host.serve_installer("3.0.0-rc14", GOOD_INSTALL)
    host.request()
    host.run()
    assert host.status()["state"] == "failed"
    assert "going back to 3.0.0-rc13 did not work either" in host.status()["message"]


def test_going_back_brings_no_supervisor_where_none_ran_before(host: Host) -> None:
    """An install from before the supervisor (ADR-008) went back fine when
    its hub runs again."""
    state = host.state()
    del state["containers"]["palaia-addons"]
    state["images"][NEW_ID]["crash"] = True
    state["images"][OLD_ID]["crash_addons"] = True
    host.write_state(state)
    host.serve_installer(
        "3.0.0-rc14", GOOD_INSTALL + '[ "$PALAIA_IMAGE" != "' + REPO + ':3.0.0-rc14" ] || exit 1\n'
    )
    host.request()
    host.run()
    assert (
        host.status()["message"]
        == "The update to 3.0.0-rc14 did not work; palaia went back to 3.0.0-rc13."
    )


def test_versions_order_like_the_hub(host: Host, registry: tuple[Registry, str]) -> None:
    """rc9 → rc10 is an update (house style, palaia_hub.update), though
    plain ASCII order would call it a downgrade."""
    state = host.state()
    state["images"][OLD_ID]["Config"]["Labels"] = {"org.opencontainers.image.version": "3.0.0-rc9"}
    state["pullable"] = {f"{REPO}:3.0.0-rc10": NEW_ID}
    host.write_state(state)
    registry[0].published["3.0.0-rc10"] = "3.0.0-rc10"
    host.serve_installer("3.0.0-rc10", GOOD_INSTALL)
    host.request(version="3.0.0-rc10")
    host.run()
    assert host.status()["state"] == "done", host.status()
    assert host.status()["from_version"] == "3.0.0-rc9"


# --- a Pi image -------------------------------------------------------------------


RESTART_BOTH = "systemctl restart palaia.service palaia-addons.service"


def test_a_pi_update_pins_the_image_and_restarts_the_service(pi: Host) -> None:
    pi.request()
    result = pi.run()
    assert result.returncode == 0, result.stdout + result.stderr
    status = pi.status()
    assert status["state"] == "done", status
    assert pi.env_file.read_text(encoding="utf-8") == f"PALAIA_IMAGE={REPO}:3.0.0-rc14\n"
    assert stat.S_IMODE(pi.env_file.stat().st_mode) == 0o644
    calls = pi.calls()
    assert f"pull {REPO}:3.0.0-rc14" in calls
    assert RESTART_BOTH in calls
    assert calls.index(f"pull {REPO}:3.0.0-rc14") < calls.index(RESTART_BOTH)
    # The add-on supervisor runs the same image as the hub (ADR-008).
    assert pi.state()["containers"]["palaia"] == {"image": NEW_ID, "running": True}
    assert pi.state()["containers"]["palaia-addons"] == {
        "image": NEW_ID,
        "running": True,
        "health": "healthy",
    }
    assert pi.leftovers() == []


def _image(letter: str, day: int, *tags: str, digests: tuple[str, ...] = ()) -> dict[str, Any]:
    return {
        "Id": "sha256:" + letter * 64,
        "RepoTags": list(tags),
        "RepoDigests": list(digests),
        "Created": f"2026-12-{day:02}T10:00:00.123456789Z",
        "Config": {"Labels": {}},
    }


def _with_older_images(host: Host) -> set[str]:
    """Images on the server beside the old and the new version; returns the
    ids of those an update may delete."""
    state = host.state()
    state["images"][OLD_ID]["Created"] = "2026-12-10T10:00:00Z"
    state["images"][NEW_ID]["Created"] = "2026-12-20T10:00:00Z"
    removable = [
        _image("c", 1, f"{REPO}:3.0.0-rc11", f"{REPO}:beta"),
        # Its tag moved on with the next pull; the digest is what is left.
        _image("d", 2, digests=(f"{REPO}@sha256:{'3' * 64}",)),
    ]
    staying = [
        # Another palaia on this server, stopped at the moment.
        _image("e", 3, f"{REPO}:3.0.0-rc12"),
        # Not palaia's, or not only palaia's.
        _image("f", 4, "ghcr.io/byte5ai/palaia-browser:0.1.0"),
        _image("0", 5, "example.org/palaia:1"),
        _image("7", 6, f"{REPO}:3.0.0-rc10", "example.org/mine:kept"),
        _image("8", 7),
        # Newer than what runs, so nothing an earlier update left.
        _image("9", 28, f"{REPO}:edge"),
    ]
    state["images"].update({image["Id"]: image for image in (*removable, *staying)})
    for image in (*removable, *staying):
        state["tags"].update(dict.fromkeys(image["RepoTags"], image["Id"]))
    state["containers"]["second"] = {"image": "sha256:" + "e" * 64, "running": False}
    host.write_state(state)
    return {image["Id"] for image in removable}


def test_a_pi_update_that_worked_deletes_only_palaias_own_older_images(pi: Host) -> None:
    """Issue #1397: every update left a whole image on the SD card."""
    removable = _with_older_images(pi)
    before = set(pi.state()["images"])
    pi.request()
    pi.run()
    assert pi.status()["state"] == "done", pi.status()
    assert before - set(pi.state()["images"]) == removable
    assert OLD_ID in pi.state()["images"]


def test_a_pi_update_that_failed_deletes_no_image(pi: Host) -> None:
    _with_older_images(pi)
    state = pi.state()
    state["images"][NEW_ID]["crash"] = True
    pi.write_state(state)
    before = set(state["images"])
    pi.request()
    pi.run()
    assert pi.status()["state"] == "failed"
    assert set(pi.state()["images"]) == before


@pytest.mark.parametrize(
    ("previous", "goes"), [(OLD_ID, True), (NEW_ID, False), ("sha256:unknown", False)]
)
def test_the_installer_deletes_older_images_only_after_an_update(
    host: Host, previous: str, goes: bool
) -> None:
    """A run of the installer that replaced the same version updated nothing,
    and which image is the one to go back to is not known then."""
    removable = _with_older_images(host)
    state = host.state()
    state["containers"]["palaia"]["image"] = NEW_ID
    state["containers"]["palaia-addons"]["image"] = NEW_ID
    host.write_state(state)
    before = set(state["images"])
    result = host.run("remove-old-images", "--container", "palaia", "--previous", previous)
    assert result.returncode == 0, result.stderr
    assert before - set(host.state()["images"]) == (removable if goes else set())


def test_a_failed_pi_pull_changes_nothing(pi: Host) -> None:
    pi.env_file.write_text(f"PALAIA_IMAGE={REPO}:3.0.0-rc13\n", encoding="utf-8")
    state = pi.state()
    state["pullable"] = {}
    pi.write_state(state)
    pi.request()
    pi.run()
    status = pi.status()
    assert status["state"] == "failed"
    assert "Could not download version 3.0.0-rc14; nothing was changed" in status["message"]
    assert pi.env_file.read_text(encoding="utf-8") == f"PALAIA_IMAGE={REPO}:3.0.0-rc13\n"
    assert not [call for call in pi.calls() if call.startswith("systemctl")]
    assert pi.state()["containers"]["palaia"] == {"image": OLD_ID, "running": True}
    assert pi.state()["containers"]["palaia-addons"] == {
        "image": OLD_ID,
        "running": True,
        "health": "healthy",
    }


@pytest.mark.parametrize("had_env_file", [True, False])
def test_a_pi_version_that_does_not_start_is_rolled_back(pi: Host, had_env_file: bool) -> None:
    before = f"PALAIA_IMAGE={REPO}:3.0.0-rc13\n"
    if had_env_file:
        pi.env_file.write_text(before, encoding="utf-8")
    else:
        # Without the file the unit's default runs; the fake's default is :beta.
        state = pi.state()
        state["tags"][f"{REPO}:beta"] = OLD_ID
        pi.write_state(state)
    state = pi.state()
    state["images"][NEW_ID]["crash"] = True
    pi.write_state(state)
    pi.request()
    pi.run()
    status = pi.status()
    assert status["state"] == "failed"
    assert status["message"] == "Version 3.0.0-rc14 did not start; palaia went back to 3.0.0-rc13."
    if had_env_file:
        assert pi.env_file.read_text(encoding="utf-8") == before
    else:
        assert not pi.env_file.exists()
    assert [c for c in pi.calls() if c == RESTART_BOTH] == [RESTART_BOTH] * 2
    assert pi.state()["containers"]["palaia"] == {"image": OLD_ID, "running": True}
    assert pi.state()["containers"]["palaia-addons"] == {
        "image": OLD_ID,
        "running": True,
        "health": "healthy",
    }


def test_a_pi_version_whose_add_on_supervisor_does_not_start_is_rolled_back(pi: Host) -> None:
    """The hub answering is not enough: without its supervisor no add-on runs."""
    before = f"PALAIA_IMAGE={REPO}:3.0.0-rc13\n"
    pi.env_file.write_text(before, encoding="utf-8")
    state = pi.state()
    state["images"][NEW_ID]["crash_addons"] = True
    pi.write_state(state)
    pi.request()
    pi.run()
    status = pi.status()
    assert status["state"] == "failed"
    assert status["message"] == "Version 3.0.0-rc14 did not start; palaia went back to 3.0.0-rc13."
    assert pi.env_file.read_text(encoding="utf-8") == before
    assert pi.state()["containers"]["palaia"] == {"image": OLD_ID, "running": True}
    assert pi.state()["containers"]["palaia-addons"] == {
        "image": OLD_ID,
        "running": True,
        "health": "healthy",
    }


def test_a_pi_supervisor_that_never_turns_healthy_is_rolled_back(pi: Host) -> None:
    """Running is not enough: Docker's own health check of the supervisor
    (its control socket) must pass."""
    before = f"PALAIA_IMAGE={REPO}:3.0.0-rc13\n"
    pi.env_file.write_text(before, encoding="utf-8")
    state = pi.state()
    state["images"][NEW_ID]["unhealthy_addons"] = True
    pi.write_state(state)
    pi.request()
    pi.run()
    status = pi.status()
    assert status["state"] == "failed"
    assert status["message"] == "Version 3.0.0-rc14 did not start; palaia went back to 3.0.0-rc13."
    assert pi.env_file.read_text(encoding="utf-8") == before
    assert pi.state()["containers"]["palaia-addons"]["image"] == OLD_ID


HELPER_RESTART = [
    "systemctl daemon-reload",
    "systemctl stop palaia-tools.socket palaia-tools.service",
    "systemctl reset-failed palaia-tools.socket",
    "systemctl restart palaia-tools.socket",
]
WATCHER_RESTART = [
    "systemctl reset-failed palaia-updater.path",
    "systemctl restart palaia-updater.path",
]
RESET_BOTH = "systemctl reset-failed palaia.service palaia-addons.service"


def _systemctl(calls: list[str]) -> list[str]:
    """The systemctl calls that change something (not ``is-active``)."""
    return [
        call
        for call in calls
        if call.startswith("systemctl") and not call.startswith("systemctl is-active")
    ]


def test_a_pi_update_brings_the_ai_tools_helper_to_the_new_version(pi: Host) -> None:
    """#1237: the update swapped only the container; the helper and its units
    stayed those of the flashed image, so their fixes never reached a Pi. They
    come out of the new image now, the units rendered for the Pi's helper
    user, and the helper restarts before palaia does."""
    pi.request()
    result = pi.run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert pi.status()["state"] == "done", pi.status()
    assert pi.tools_files() == tools_helper_files("rc14", user="palaia-tools")
    for name in pi.tools_files():
        assert stat.S_IMODE(pi.tools_path(name).stat().st_mode) == 0o644
    assert _systemctl(pi.calls()) == [*HELPER_RESTART, RESTART_BOTH]
    calls = pi.calls()
    created = [call for call in calls if call.startswith("create ")]
    assert created == [f"create {REPO}:3.0.0-rc14"]
    # The container it copied from is gone again, with its anonymous volume.
    assert pi.state().get("created") == {}
    assert any(call.startswith("rm -v ") for call in calls)
    # Every file was written next to its place and renamed: nothing is left.
    assert sorted(os.listdir(pi.unit_dir)) == sorted(
        ["palaia-tools.service", "palaia-tools.socket", *UPDATER_FILES[2:]]
    )
    assert sorted(os.listdir(pi.helper_file.parent)) == ["palaia-tools-helper.py", "palaia-updater"]


def test_a_pi_roll_back_takes_the_ai_tools_helper_back_too(pi: Host) -> None:
    pi.env_file.write_text(f"PALAIA_IMAGE={REPO}:3.0.0-rc13\n", encoding="utf-8")
    state = pi.state()
    state["images"][NEW_ID]["crash"] = True
    pi.write_state(state)
    for name in ("palaia-tools.socket", "palaia-tools.service"):
        pi.tools_path(name).chmod(0o640)
    before = pi.tools_files()
    pi.request()
    pi.run()
    status = pi.status()
    assert status["message"] == "Version 3.0.0-rc14 did not start; palaia went back to 3.0.0-rc13."
    assert pi.tools_files() == before
    for name in ("palaia-tools.socket", "palaia-tools.service"):
        assert stat.S_IMODE(pi.tools_path(name).stat().st_mode) == 0o640
    assert stat.S_IMODE(pi.helper_file.stat().st_mode) == 0o644
    assert _systemctl(pi.calls()) == [
        *HELPER_RESTART,
        RESTART_BOTH,
        *HELPER_RESTART,
        RESET_BOTH,
        RESTART_BOTH,
    ]


def test_a_pi_image_without_the_helper_leaves_the_helper_here(pi: Host) -> None:
    state = pi.state()
    del state["images"][NEW_ID]["tools_helper"]
    pi.write_state(state)
    before = pi.tools_files()
    pi.request()
    pi.run()
    status = pi.status()
    assert status["state"] == "done", status
    assert pi.tools_files() == before
    # Only the updater's own files changed (no path unit among them).
    assert _systemctl(pi.calls()) == ["systemctl daemon-reload", RESTART_BOTH]
    assert any("carries no AI tools helper" in line for line in status["log_tail"]), status
    assert pi.state().get("created") == {}


def test_a_link_in_the_helpers_place_is_never_followed(pi: Host) -> None:
    """The updater runs as root: a link where the helper's unit should be is
    neither read through nor written through, and nothing changes."""
    elsewhere = pi.tmp / "elsewhere.service"
    elsewhere.write_text("not palaia's\n", encoding="utf-8")
    service = pi.tools_path("palaia-tools.service")
    service.unlink()
    service.symlink_to(elsewhere)
    pi.env_file.write_text(f"PALAIA_IMAGE={REPO}:3.0.0-rc13\n", encoding="utf-8")
    pi.request()
    pi.run()
    status = pi.status()
    assert status["state"] == "failed", status
    assert status["message"] == (
        "Could not bring the AI tools helper to version 3.0.0-rc14; nothing was changed, "
        "palaia still runs 3.0.0-rc13."
    )
    assert service.is_symlink() and elsewhere.read_text(encoding="utf-8") == "not palaia's\n"
    assert pi.helper_file.read_text(encoding="utf-8") == "# the AI tools helper, rc13\n"
    assert pi.env_file.read_text(encoding="utf-8") == f"PALAIA_IMAGE={REPO}:3.0.0-rc13\n"
    assert _systemctl(pi.calls()) == []


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes into a read-only folder")
def test_a_helper_that_cannot_be_written_is_put_back_as_it_was(pi: Host) -> None:
    before = pi.tools_files()
    pi.unit_dir.chmod(0o555)
    try:
        pi.request()
        pi.run()
    finally:
        pi.unit_dir.chmod(0o755)
    status = pi.status()
    assert status["state"] == "failed", status
    assert "nothing was changed" in status["message"]
    # The helper itself was written first; it is the old one again.
    assert pi.tools_files() == before
    assert RESTART_BOTH not in pi.calls()
    assert pi.state()["containers"]["palaia"] == {"image": OLD_ID, "running": True}


def test_a_pi_update_replaces_this_updater_with_the_new_images(pi: Host) -> None:
    """#1237: a Pi kept the updater (and so the helper refresh it brings) of
    the image it was flashed with. The update now puts the new image's
    updater, configuration and units in place; the run under way finishes
    with the program it started with, and the next run is the new one."""
    image = pi.state()["images"][NEW_ID]["pi_updater"]
    pi.request()
    result = pi.run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert pi.status()["state"] == "done", pi.status()
    installed = pi.updater_state()
    assert installed["palaia-updater"] == image["palaia-updater"]
    assert installed["updater.conf"] == image["updater.conf"]
    assert installed["palaia-updater.service"] == image["palaia-updater.service"]
    assert installed["palaia-updater-setup.service"] == image["palaia-updater-setup.service"]
    # The path unit as build.sh renders it, for this Pi's host folder.
    assert installed["palaia-updater.path"] == image["palaia-updater.path"].replace(
        "@HOST_DIR@", str(pi.host)
    )
    assert stat.S_IMODE(pi.program.stat().st_mode) == 0o755
    assert stat.S_IMODE(pi.config.stat().st_mode) == 0o644
    # systemd reads the new units before palaia restarts; the path unit did
    # not change, so it keeps watching as it is.
    calls = _systemctl(pi.calls())
    assert calls == [*HELPER_RESTART, RESTART_BOTH]
    # The next run is the new program, with the new configuration.
    after = subprocess.run(
        [sys.executable, "-I", str(pi.program), "finish"],
        env=pi.env(),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert after.returncode == 0, after.stdout + after.stderr
    assert pi.status()["state"] == "done"


def test_a_pi_roll_back_puts_the_old_updater_back(pi: Host) -> None:
    pi.env_file.write_text(f"PALAIA_IMAGE={REPO}:3.0.0-rc13\n", encoding="utf-8")
    state = pi.state()
    state["images"][NEW_ID]["crash"] = True
    pi.write_state(state)
    before = pi.updater_state()
    modes = {name: stat.S_IMODE(pi.updater_path(name).stat().st_mode) for name in UPDATER_FILES}
    pi.request()
    pi.run()
    assert pi.status()["message"] == (
        "Version 3.0.0-rc14 did not start; palaia went back to 3.0.0-rc13."
    )
    assert pi.updater_state() == before
    for name in UPDATER_FILES:
        assert stat.S_IMODE(pi.updater_path(name).stat().st_mode) == modes[name], name


def test_a_version_setting_that_cannot_be_written_puts_every_host_file_back(pi: Host) -> None:
    """#1259: on a full disk the helper and the updater were already replaced
    when writing palaia.env failed; they stayed, next to the old hub."""
    state = pi.state()
    state["images"][NEW_ID]["pi_updater"]["palaia-updater.path"] += "# rc14\n"
    pi.write_state(state)
    # A folder the environment file cannot be written into: its parent is a file.
    blocker = pi.tmp / "etc" / "blocked"
    blocker.write_text("", encoding="utf-8")
    cfg = json.loads(pi.config.read_text(encoding="utf-8"))
    cfg["env_file"] = str(blocker / "palaia.env")
    pi.config.write_text(json.dumps(cfg), encoding="utf-8")
    tools, updater = pi.tools_files(), pi.updater_state()
    pi.request()
    pi.run()
    status = pi.status()
    assert status["state"] == "failed", status
    assert status["message"] == (
        "Could not store version 3.0.0-rc14 as the one to run; nothing was changed, "
        "palaia still runs 3.0.0-rc13."
    )
    assert pi.tools_files() == tools
    assert pi.updater_state() == updater
    # The old units are the ones systemd runs again; palaia never restarted.
    assert _systemctl(pi.calls()) == [*HELPER_RESTART, *WATCHER_RESTART] * 2
    assert not list(pi.tmp.rglob(".palaia-updater-*"))


def test_a_roll_back_needs_no_free_space(pi: Host, monkeypatch: pytest.MonkeyPatch) -> None:
    """The old files come back by a rename: a full disk, the likely reason
    for the roll-back, takes no new copy of them."""
    namespace: dict[str, Any] = {"__name__": "palaia_updater"}
    exec(compile(UPDATER.read_text(encoding="utf-8"), str(UPDATER), "exec"), namespace)  # noqa: S102
    old = {name: path.read_bytes() for name in pi.tools_files() for path in [pi.tools_path(name)]}

    class Notes:
        def note(self, line: str) -> None:
            raise AssertionError(line)

    files = namespace["HostFiles"](
        Notes(), "helper", "", {name: (str(pi.tools_path(name)), 0o644) for name in old}
    )
    assert files.install(dict.fromkeys(old, b"new\n"))

    def full(*_args: Any) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setitem(namespace, "_write_root_file", full)
    assert files.restore()
    assert {name: pi.tools_path(name).read_bytes() for name in old} == old
    assert not list(pi.tmp.rglob(".palaia-updater-*"))


@pytest.mark.parametrize("start_limit", [False, True])
def test_a_helper_socket_that_does_not_come_back_undoes_the_update(
    pi: Host, start_limit: bool
) -> None:
    """#1259: palaia ran, but the AI tools helper's socket, which ran before,
    did not start with the new unit; the updater still reported success."""
    state = pi.state()
    state["unit_dir"] = str(pi.unit_dir)
    state["broken_units"] = {"palaia-tools.socket": "rc14"}
    state["start_limit"] = start_limit
    pi.write_state(state)
    tools, updater = pi.tools_files(), pi.updater_state()
    pi.request()
    pi.run()
    status = pi.status()
    assert status["state"] == "failed", status
    assert status["message"] == (
        "palaia's helper services did not start with version 3.0.0-rc14; nothing was "
        "changed, palaia still runs 3.0.0-rc13."
    )
    assert any("palaia-tools.socket" in line for line in status["log_tail"]), status
    assert pi.tools_files() == tools
    assert pi.updater_state() == updater
    assert not pi.env_file.exists()
    # The socket, which failed with the new unit, runs with the old one again.
    assert "palaia-tools.socket" not in pi.state()["units_down"]
    assert pi.state()["containers"]["palaia"] == {"image": OLD_ID, "running": True}


def test_a_helper_socket_that_was_off_stays_off_and_does_not_fail_the_update(pi: Host) -> None:
    state = pi.state()
    state["units_down"] = ["palaia-tools.socket"]
    pi.write_state(state)
    pi.request()
    pi.run()
    assert pi.status()["state"] == "done", pi.status()
    assert "palaia-tools.socket" in pi.state()["units_down"]


def test_a_roll_back_leaves_a_helper_socket_off_that_was_off(pi: Host) -> None:
    state = pi.state()
    state["units_down"] = ["palaia-tools.socket"]
    state["images"][NEW_ID]["crash"] = True
    pi.write_state(state)
    pi.request()
    pi.run()
    assert pi.status()["state"] == "failed", pi.status()
    assert "palaia-tools.socket" in pi.state()["units_down"]


def test_a_changed_path_unit_that_fails_is_watching_again_after_the_undo(pi: Host) -> None:
    """The same as for the helper's socket: without the watcher no later
    update would ever start."""
    state = pi.state()
    state["images"][NEW_ID]["pi_updater"]["palaia-updater.path"] += "# rc14\n"
    state["unit_dir"] = str(pi.unit_dir)
    state["broken_units"] = {"palaia-updater.path": "# rc14"}
    pi.write_state(state)
    pi.request()
    pi.run()
    assert "palaia still runs 3.0.0-rc13" in pi.status()["message"]
    assert "palaia-updater.path" not in pi.state()["units_down"]


def test_an_update_that_cannot_tell_what_runs_changes_nothing(pi: Host) -> None:
    """systemd that does not answer is not a unit that is off: taken for
    one, the helper's socket would be stopped and never started again."""
    state = pi.state()
    state["silent"] = True
    pi.write_state(state)
    tools = pi.tools_files()
    pi.request()
    pi.run()
    assert "nothing was changed" in pi.status()["message"]
    assert pi.tools_files() == tools
    assert "palaia-tools.socket" not in pi.state().get("units_down", [])


#: The updater, its log on a full disk from its first replaced file on: every
#: write to it fails.
FULL_LOG = """
import sys
sys.argv = sys.argv[1:]
updater = {"__name__": "updater"}
exec(compile(open(sys.argv[0], encoding="utf-8").read(), sys.argv[0], "exec"), updater)
install = updater["HostFiles"].install
def install_and_fill(self, files):
    self.run.log_path = "/dev/full"
    return install(self, files)
updater["HostFiles"].install = install_and_fill
sys.exit(updater["main"]())
"""


@pytest.mark.parametrize("failure", ["write", "start", "stop"])
def test_an_undo_does_not_need_the_log(pi: Host, failure: str) -> None:
    """rc24 review B12: with the log on a full disk, the line announcing the
    undo failed, and with it the undo and the final status."""
    before = f"PALAIA_IMAGE={REPO}:3.0.0-rc13\n"
    pi.env_file.write_text(before, encoding="utf-8")
    if failure == "write":
        cfg = json.loads(pi.config.read_text(encoding="utf-8"))
        cfg["env_file"] = str(pi.helper_file / "palaia.env")
        pi.config.write_text(json.dumps(cfg), encoding="utf-8")
    else:
        state = pi.state()
        state["images"][NEW_ID]["crash"] = True
        pi.write_state(state)
    tools, updater = pi.tools_files(), pi.updater_state()
    pi.request()
    proc = subprocess.Popen(
        [sys.executable, "-I", "-c", FULL_LOG, str(UPDATER), "run"],
        env=pi.env(**({"PALAIA_UPDATER_HEALTH_TIMEOUT": "60"} if failure == "stop" else {})),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if failure == "stop":
        for _ in range(400):
            with contextlib.suppress(json.JSONDecodeError):
                if pi.state()["containers"]["palaia"]["image"] == NEW_ID:
                    break
            time.sleep(0.05)
        proc.send_signal(signal.SIGTERM)
        # A second one while it goes back does not break that off.
        proc.send_signal(signal.SIGTERM)
    out, _ = proc.communicate(timeout=60)
    assert pi.tools_files() == tools, out
    assert pi.updater_state() == updater
    assert pi.env_file.read_text(encoding="utf-8") == before
    assert pi.state()["containers"]["palaia"] == {"image": OLD_ID, "running": True}
    assert "palaia-tools.socket" not in pi.state().get("units_down", [])
    assert pi.status()["state"] == "failed", pi.status()


def _updater_namespace() -> dict[str, Any]:
    namespace: dict[str, Any] = {"__name__": "palaia_updater"}
    exec(compile(UPDATER.read_text(encoding="utf-8"), str(UPDATER), "exec"), namespace)  # noqa: S102
    return namespace


class _Notes:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def note(self, line: str) -> None:
        self.lines.append(line)


def _no_space(*_args: Any, **_kwargs: Any) -> None:
    raise OSError(28, "No space left on device")


def test_without_a_way_to_keep_the_old_file_it_is_not_replaced(
    pi: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No second name for the old file and no room for a copy: replacing it
    all the same would leave nothing to go back to on a full disk."""
    namespace = _updater_namespace()
    old = pi.helper_file.read_bytes()
    target = {"palaia-tools-helper.py": (str(pi.helper_file), 0o644)}
    files = namespace["HostFiles"](_Notes(), "helper", "", target)
    monkeypatch.setattr(os, "link", _no_space)
    write = namespace["_write_root_file"]

    def full_for_the_copy(path: str, data: bytes, mode: int) -> None:
        if ".palaia-updater-old-" in path:
            _no_space()
        write(path, data, mode)

    monkeypatch.setitem(namespace, "_write_root_file", full_for_the_copy)
    assert not files.install({"palaia-tools-helper.py": b"new\n"})
    assert pi.helper_file.read_bytes() == old

    # With room for the copy, that one comes back, again by a rename.
    monkeypatch.setitem(namespace, "_write_root_file", write)
    files = namespace["HostFiles"](_Notes(), "helper", "", target)
    assert files.install({"palaia-tools-helper.py": b"new\n"})
    monkeypatch.setitem(namespace, "_write_root_file", _no_space)
    assert files.restore()
    assert pi.helper_file.read_bytes() == old


def test_an_old_file_that_cannot_be_put_back_is_not_thrown_away(
    pi: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    namespace = _updater_namespace()
    old = pi.helper_file.read_bytes()
    files = namespace["HostFiles"](
        _Notes(), "helper", "", {"palaia-tools-helper.py": (str(pi.helper_file), 0o644)}
    )
    assert files.install({"palaia-tools-helper.py": b"new\n"})
    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", _no_space)
        assert not files.restore()
    kept = pi.helper_file.with_name(f".palaia-updater-old-{pi.helper_file.name}")
    assert kept.read_bytes() == old


def test_a_write_a_filling_disk_takes_only_in_part_is_not_taken_for_whole(
    pi: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    namespace = _updater_namespace()
    write = os.write
    monkeypatch.setattr(os, "write", lambda fd, data: write(fd, bytes(data)[:3]))
    namespace["_write_root_file"](str(pi.helper_file), b"the whole program\n", 0o644)
    assert pi.helper_file.read_bytes() == b"the whole program\n"


def test_a_final_status_a_full_disk_refused_is_written_once_there_is_room(
    pi: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The run's own log is deleted at its end, which may be the space the
    status needs; until then the result is kept, not lost."""
    namespace = _updater_namespace()
    host = namespace["HostDir"](str(pi.host))
    run = namespace["Run"](host, json.loads(pi.config.read_text(encoding="utf-8")))
    with monkeypatch.context() as patch:
        patch.setattr(os, "write", _no_space)
        run.write("failed", "palaia went back to 3.0.0-rc13.")
    assert not (pi.host / "update-status.json").exists()
    assert pi.leftovers() == []
    run.settle()
    assert pi.status()["message"] == "palaia went back to 3.0.0-rc13."


def test_a_stopped_pi_update_puts_the_host_files_back(pi: Host) -> None:
    """A stop signal while the new version is awaited is a failure too: the
    old files, the old version setting and the old palaia come back."""
    pi.env_file.write_text(f"PALAIA_IMAGE={REPO}:3.0.0-rc13\n", encoding="utf-8")
    state = pi.state()
    state["images"][NEW_ID]["crash"] = True
    pi.write_state(state)
    tools, updater = pi.tools_files(), pi.updater_state()
    pi.request()
    proc = subprocess.Popen(
        [sys.executable, "-I", str(UPDATER), "run"],
        env=pi.env(PALAIA_UPDATER_HEALTH_TIMEOUT="60"),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    for _ in range(400):
        with contextlib.suppress(json.JSONDecodeError):
            if pi.state()["containers"]["palaia"]["image"] == NEW_ID:
                break
        time.sleep(0.05)
    proc.send_signal(signal.SIGTERM)
    out, _ = proc.communicate(timeout=30)
    assert proc.returncode == 1, out
    assert "was stopped (SIGTERM)" in pi.status()["message"]
    assert pi.tools_files() == tools
    assert pi.updater_state() == updater
    assert pi.env_file.read_text(encoding="utf-8") == f"PALAIA_IMAGE={REPO}:3.0.0-rc13\n"
    assert pi.state()["containers"]["palaia"] == {"image": OLD_ID, "running": True}


def test_a_changed_path_unit_watches_again(pi: Host) -> None:
    state = pi.state()
    files = state["images"][NEW_ID]["pi_updater"]
    files["palaia-updater.path"] += "# rc14\n"
    pi.write_state(state)
    pi.request()
    pi.run()
    assert pi.status()["state"] == "done", pi.status()
    assert _systemctl(pi.calls()) == [
        *HELPER_RESTART,
        *WATCHER_RESTART,
        RESTART_BOTH,
    ]


@pytest.mark.parametrize(
    "broken",
    [
        {"palaia-updater": "#!/usr/bin/env python3\ndef cut_off(\n"},
        {"palaia-updater": "echo not python\n"},
        {"updater.conf": "{not json\n"},
        {"updater.conf": json.dumps({"kind": "installer", "host_dir": "/x", "container": "p"})},
    ],
)
def test_an_updater_in_the_image_that_cannot_run_is_not_installed(
    pi: Host, broken: dict[str, str]
) -> None:
    """A cut-off or foreign program, or a configuration this program cannot
    act on, would leave the Pi without a working update button."""
    state = pi.state()
    state["images"][NEW_ID]["pi_updater"].update(broken)
    pi.write_state(state)
    before = pi.updater_state()
    pi.request()
    pi.run()
    status = pi.status()
    assert status["state"] == "done", status
    assert pi.updater_state() == before
    # The helper still comes along.
    assert pi.tools_files() == tools_helper_files("rc14", user="palaia-tools")
    assert any("updater cannot be used" in line for line in status["log_tail"]), status


def test_the_pi_image_installs_the_updater_files_the_hub_image_carries() -> None:
    """The files the updater takes out of the new image are the ones
    pi-image/build.sh installs, at the places updater.conf names."""
    dockerfile = (DEPLOY_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert (
        "COPY v3/deploy/palaia-updater.py /usr/share/palaia/pi-updater/palaia-updater" in dockerfile
    )
    assert re.search(
        r"COPY v3/deploy/pi-image/updater\.conf v3/deploy/pi-image/systemd/palaia-updater\.path "
        r"v3/deploy/pi-image/systemd/palaia-updater\.service "
        r"v3/deploy/pi-image/systemd/palaia-updater-setup\.service /usr/share/palaia/pi-updater/",
        dockerfile,
    )
    program = UPDATER.read_text(encoding="utf-8")
    assert 'UPDATER_IMAGE_DIR = "/usr/share/palaia/pi-updater"' in program
    conf = json.loads((DEPLOY_ROOT / "pi-image" / "updater.conf").read_text(encoding="utf-8"))
    build_sh = (DEPLOY_ROOT / "pi-image" / "build.sh").read_text(encoding="utf-8")
    own = conf["updater"]
    assert f'"${{rootfs}}{own["program"]}"' in build_sh
    assert '"${rootfs}/etc/palaia/updater.conf"' in build_sh
    for unit in ("palaia-updater.path", "palaia-updater.service", "palaia-updater-setup.service"):
        assert f'"${{rootfs}}{own["unit_dir"]}/{unit}"' in build_sh, unit


def test_the_updater_takes_the_helper_from_where_the_image_and_installer_keep_it() -> None:
    program = UPDATER.read_text(encoding="utf-8")
    assert 'TOOLS_IMAGE_DIR = "/usr/share/palaia/tools-helper"' in program
    assert 'TOOLS_IMAGE_DIR="/usr/share/palaia/tools-helper"' in INSTALLER.read_text()
    dockerfile = (DEPLOY_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "/usr/share/palaia/tools-helper/palaia-tools-helper.py" in dockerfile
    assert re.search(
        r"COPY v3/deploy/tools-helper/palaia-tools\.socket "
        r"v3/deploy/tools-helper/palaia-tools\.service /usr/share/palaia/tools-helper/",
        dockerfile,
    )


def test_a_pi_hub_that_never_answers_counts_as_not_started(
    pi: Host, registry: tuple[Registry, str]
) -> None:
    registry[0].healthy = False
    pi.request()
    pi.run()
    assert pi.status()["state"] == "failed"
    assert (
        "did not start and going back to 3.0.0-rc13 did not work either" in (pi.status()["message"])
    )


# --- setup ------------------------------------------------------------------------


def test_setup_writes_the_config_the_host_folder_and_the_marker(host: Host) -> None:
    host.config.unlink()
    shutil.rmtree(host.host)
    result = host.run(
        "setup",
        "--kind",
        "installer",
        "--host-dir",
        str(host.host),
        "--container",
        "mine",
        "--option",
        "PALAIA_CONTAINER_NAME=mine",
        "--option",
        "PALAIA_CLOUD=0",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    config = json.loads(host.config.read_text(encoding="utf-8"))
    assert config == {
        "kind": "installer",
        "host_dir": str(host.host),
        "container": "mine",
        "install_options": {"PALAIA_CONTAINER_NAME": "mine", "PALAIA_CLOUD": "0"},
    }
    assert stat.S_IMODE(host.config.stat().st_mode) == 0o600
    assert host.host.is_dir() and host.host.stat().st_uid == os.getuid()
    assert stat.S_IMODE(host.host.stat().st_mode) == 0o755
    marker = host.host / "updater.json"
    assert json.loads(marker.read_text(encoding="utf-8")) == {
        "kind": "installer",
        "updater_version": 1,
    }
    assert stat.S_IMODE(marker.stat().st_mode) == 0o644


def test_setup_keeps_the_button_off_while_the_watcher_is_not_running(host: Host) -> None:
    """The marker turns the hub's update button on; without the path unit
    that acts on requests the button would only write requests nobody
    reads. An earlier marker goes too."""
    (host.host / "updater.json").write_text('{"kind": "installer"}', encoding="utf-8")
    state = host.state()
    state["watcher_down"] = True
    host.write_state(state)
    result = host.run("setup")
    assert result.returncode == 1
    assert "palaia-updater.path is not running, so the update button stays off" in result.stdout
    assert not (host.host / "updater.json").exists()
    assert "systemctl is-active --quiet palaia-updater.path" in host.calls()
    # Once the watcher runs, setup turns the button on.
    state = host.state()
    state["watcher_down"] = False
    host.write_state(state)
    assert host.run("setup").returncode == 0
    assert (host.host / "updater.json").is_file()


def test_setup_refuses_an_option_that_is_not_an_install_option(host: Host) -> None:
    host.config.unlink()
    result = host.run(
        "setup",
        "--kind",
        "installer",
        "--host-dir",
        str(host.host),
        "--option",
        "PALAIA_TSKEY=tskey-auth-x",
    )
    assert result.returncode == 2
    assert not host.config.exists()


def test_setup_never_writes_through_a_linked_host_folder(host: Host) -> None:
    real = host.tmp / "real"
    real.mkdir()
    shutil.rmtree(host.host)
    host.host.symlink_to(real)
    result = host.run("setup")
    assert result.returncode == 1
    assert os.listdir(real) == []


def test_pi_setup_waits_for_palaia_before_it_touches_the_volume(pi: Host) -> None:
    state = pi.state()
    state["containers"] = {}
    pi.write_state(state)
    shutil.rmtree(pi.data)
    result = pi.run("setup", "--wait", "1")
    assert result.returncode == 1
    assert "did not start" in result.stdout
    assert not pi.data.exists()
    # Once it runs (and Docker made the volume), setup goes through.
    pi.data.mkdir(parents=True)
    state["containers"] = {"palaia": {"image": OLD_ID, "running": True}}
    pi.write_state(state)
    result = pi.run("setup", "--wait", "5")
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads((pi.host / "updater.json").read_text(encoding="utf-8")) == {
        "kind": "pi",
        "updater_version": 1,
    }


# --- every end of a run leaves a final status -------------------------------------
# The hub refuses new requests while the status says `running`; a run that
# is stopped, killed or cut off must never leave it there.

SLOW_INSTALL = (
    'if [ -f "$OUT/slow" ]; then echo $$ > "$OUT/installer.pid"; touch "$OUT/started"; '
    "exec sleep 60; fi\n" + GOOD_INSTALL
)


def _start_slow_run(host: Host) -> subprocess.Popen[str]:
    host.serve_installer("3.0.0-rc14", SLOW_INSTALL)
    (host.tmp / "out" / "slow").touch()
    host.request()
    proc = subprocess.Popen(
        [sys.executable, "-I", str(UPDATER), "run"],
        env=host.env(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    for _ in range(400):
        if (host.tmp / "out" / "started").exists():
            break
        time.sleep(0.05)
    assert (host.tmp / "out" / "started").exists(), "the installer never started"
    assert host.status()["state"] == "running"
    return proc


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_a_stopped_run_writes_failed_and_stops_what_it_started(host: Host) -> None:
    """systemctl stop, a shutdown or the unit's time limit send SIGTERM."""
    proc = _start_slow_run(host)
    installer = int((host.tmp / "out" / "installer.pid").read_text())
    proc.send_signal(signal.SIGTERM)
    out, _ = proc.communicate(timeout=30)
    assert proc.returncode == 1, out
    status = host.status()
    assert (status["request_id"], status["state"]) == (RID, "failed")
    assert status["message"] == (
        "The update to 3.0.0-rc14 stopped before it finished because the update helper "
        "was stopped (SIGTERM); check which version of palaia runs now."
    )
    assert status["finished_at"] is not None
    assert host.leftovers() == []
    for _ in range(100):
        if not _alive(installer):
            break
        time.sleep(0.05)
    assert not _alive(installer), "the installer it started was left running"


def test_a_killed_run_is_closed_by_finish_and_the_next_request_goes_through(host: Host) -> None:
    """SIGKILL (or a crash) leaves no chance to write; ExecStopPost's
    `finish` then turns the leftover `running` into `failed`."""
    proc = _start_slow_run(host)
    installer = int((host.tmp / "out" / "installer.pid").read_text())
    proc.kill()
    proc.communicate(timeout=30)
    os.kill(installer, signal.SIGKILL)  # systemd ends the whole unit; here by hand
    assert host.status()["state"] == "running"
    assert host.leftovers() == ["update-request.json.taken"]

    result = host.run("finish", SERVICE_RESULT="signal", EXIT_CODE="killed", EXIT_STATUS="KILL")
    assert result.returncode == 0, result.stdout + result.stderr
    status = host.status()
    assert (status["request_id"], status["state"]) == (RID, "failed")
    assert status["message"] == (
        "The update to 3.0.0-rc14 stopped before it finished because the update helper "
        "ended early: it was killed; check which version of palaia runs now."
    )
    assert host.leftovers() == []

    # The hub can ask again, and this time it goes through.
    (host.tmp / "out" / "slow").unlink()
    host.request(rid=OTHER_RID)
    host.run()
    assert (host.status()["request_id"], host.status()["state"]) == (OTHER_RID, "done")


@pytest.mark.parametrize("closed_by", ["finish", "boot"])
def test_a_run_stopped_while_it_checks_the_request_still_leaves_its_result(
    host: Host, registry: tuple[Registry, str], closed_by: str
) -> None:
    """A SIGKILL or a power loss after the request was taken but before the
    first status write: the status still describes the update before, so
    the hub would show that one's result for this request. `finish` (and,
    after a power loss, the run at boot) writes this request's own."""
    earlier = {
        "request_id": OTHER_RID,
        "state": "done",
        "version": "3.0.0-rc13",
        "from_version": "3.0.0-rc12",
        "message": "palaia was updated from 3.0.0-rc12 to 3.0.0-rc13.",
        "log_tail": [],
        "started_at": "2026-12-01T10:00:00Z",
        "finished_at": "2026-12-01T10:05:00Z",
    }
    (host.host / "update-status.json").write_text(json.dumps(earlier), encoding="utf-8")
    host.serve_installer("3.0.0-rc14", GOOD_INSTALL)
    registry[0].hold.set()
    host.request()
    proc = subprocess.Popen(
        [sys.executable, "-I", str(UPDATER), "run"],
        env=host.env(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        for _ in range(400):
            if any(path.startswith("/token?") for path in registry[0].requests):
                break
            time.sleep(0.05)
        assert any(path.startswith("/token?") for path in registry[0].requests)
        assert host.leftovers() == ["update-request.json.taken"]
    finally:
        proc.kill()
        proc.communicate(timeout=30)
        registry[0].hold.clear()
    assert host.status() == earlier  # what the run left behind

    if closed_by == "finish":
        result = host.run("finish", SERVICE_RESULT="signal")
        why = "the update helper ended early: it was killed"
    else:
        result = host.run()
        why = "the server restarted or the update helper was stopped"
    assert result.returncode == 0, result.stdout + result.stderr
    status = host.status()
    assert (status["request_id"], status["state"], status["version"]) == (
        RID,
        "failed",
        "3.0.0-rc14",
    )
    assert status["message"] == (
        f"The update to 3.0.0-rc14 stopped before it finished because {why}; "
        "check which version of palaia runs now."
    )
    assert set(status) == STATUS_KEYS
    assert host.leftovers() == []
    assert host.installer_envs() == []


def test_finish_leaves_a_finished_status_as_it_is(host: Host) -> None:
    host.serve_installer("3.0.0-rc14", GOOD_INSTALL)
    host.request()
    host.run()
    before = (host.host / "update-status.json").read_bytes()
    result = host.run("finish", SERVICE_RESULT="success")
    assert result.returncode == 0
    assert (host.host / "update-status.json").read_bytes() == before


def test_finish_never_touches_a_run_that_is_still_going(host: Host) -> None:
    running = {"request_id": RID, "state": "running", "version": "3.0.0-rc14"}
    (host.host / "update-status.json").write_text(json.dumps(running), encoding="utf-8")
    fd = os.open(host.lock, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        result = host.run("finish", SERVICE_RESULT="exit-code")
    finally:
        os.close(fd)
    assert result.returncode == 0
    assert host.status() == running


def test_a_boot_run_closes_an_update_cut_off_by_a_power_loss(host: Host) -> None:
    """At boot the service runs once without a request (WantedBy=)."""
    running = {"request_id": RID, "state": "running", "version": "3.0.0-rc14"}
    (host.host / "update-status.json").write_text(json.dumps(running), encoding="utf-8")
    result = host.run()
    assert result.returncode == 0
    assert host.status()["state"] == "failed"
    assert "the server restarted or the update helper was stopped" in host.status()["message"]
