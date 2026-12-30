"""Integration tests that spawn a real ``palaia serve`` subprocess.

These exercise behavior that only exists once uvicorn's real event loop and
signal handling are involved: starting from zero config, and completing an
in-flight request before exiting on SIGTERM.
"""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

# Starts real hub processes: deselected on pull requests, run in v3-ci-batch.yml
# (the `integration` marker, v3/pyproject.toml).
pytestmark = pytest.mark.integration

_STARTUP_TIMEOUT = 10.0
_SHUTDOWN_TIMEOUT = 10.0


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_health(port: int, timeout: float = _STARTUP_TIMEOUT) -> None:
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=0.5) as resp:
                if resp.status == 200:
                    return
        except (OSError, urllib.error.URLError) as exc:
            last_error = exc
            time.sleep(0.1)
    raise RuntimeError(f"hub did not become healthy within {timeout}s: {last_error}")


def _spawn_hub(
    tmp_path: Path,
    port: int,
    *,
    slow_seconds: float | None = None,
    slow_started_file: Path | None = None,
) -> subprocess.Popen[str]:
    env = dict(os.environ)
    env["PALAIA_HOME"] = str(tmp_path)
    env["PALAIA_HOST"] = "127.0.0.1"
    env["PALAIA_PORT"] = str(port)
    if slow_seconds is not None:
        env["PALAIA_TEST_SLOW_ENDPOINT_SECONDS"] = str(slow_seconds)
    if slow_started_file is not None:
        env["PALAIA_TEST_SLOW_ENDPOINT_STARTED_FILE"] = str(slow_started_file)
    return subprocess.Popen(
        [sys.executable, "-m", "palaia_hub", "serve"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def test_serve_starts_with_zero_config_and_health_is_green(tmp_path: Path) -> None:
    port = _free_port()
    proc = _spawn_hub(tmp_path, port)
    try:
        _wait_for_health(port)
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as resp:
            assert resp.status == 200
        # Zero-config first run must have created the default file.
        assert (tmp_path / "config.yaml").exists()
    finally:
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=_SHUTDOWN_TIMEOUT)


def test_a_stopped_hub_leaves_no_side_files_and_its_backup_works(tmp_path: Path) -> None:
    """Issue #1378: stores that were not closed kept their ``-wal``/``-shm``
    files, and the backup of the stopped hub failed over them."""
    home = tmp_path / "home"
    home.mkdir()
    port = _free_port()
    proc = _spawn_hub(home, port)
    try:
        _wait_for_health(port)
    finally:
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=_SHUTDOWN_TIMEOUT)

    assert sorted(p.name for p in home.iterdir() if p.name.endswith(("-wal", "-shm"))) == []
    archive = tmp_path / "backup.tar.gz"
    backup = subprocess.run(
        [sys.executable, "-m", "palaia_hub", "backup", "--out", str(archive)],
        env={**os.environ, "PALAIA_HOME": str(home)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert backup.returncode == 0, backup.stderr
    assert archive.is_file()


@pytest.mark.parametrize("sign_in", [False, True])
def test_a_stopped_hub_leaves_no_side_file_of_the_sign_in_store(
    tmp_path: Path, sign_in: bool
) -> None:
    """Issue #1429: the store stayed open, both the sign-in server's and the
    one the first-run account step opens without that server."""
    port = _free_port()
    if sign_in:
        (tmp_path / "config.yaml").write_text(
            f"oauth:\n  enabled: true\n  issuer: http://127.0.0.1:{port}\n", encoding="utf-8"
        )
    proc = _spawn_hub(tmp_path, port)
    try:
        _wait_for_health(port)
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/auth/owner", timeout=2) as resp:
            assert resp.status == 200
        assert (tmp_path / "oauth" / "oauth.sqlite3-wal").exists()
    finally:
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=_SHUTDOWN_TIMEOUT)

    left = [p.name for p in (tmp_path / "oauth").glob("oauth.sqlite3-*")]
    assert left == []


def test_sigterm_lets_inflight_request_finish_then_exits(tmp_path: Path) -> None:
    port = _free_port()
    started = tmp_path / "slow-started"
    proc = _spawn_hub(tmp_path, port, slow_seconds=1.5, slow_started_file=started)
    try:
        _wait_for_health(port)

        result: dict[str, object] = {}

        def _call_slow() -> None:
            try:
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/api/_test/slow", timeout=_SHUTDOWN_TIMEOUT
                ) as resp:
                    result["status"] = resp.status
            except Exception as exc:  # pragma: no cover - asserted below
                result["error"] = repr(exc)

        thread = threading.Thread(target=_call_slow)
        thread.start()
        # SIGTERM only once the server is really inside the slow handler; a
        # fixed sleep races a loaded host, where the request may not have
        # reached the server yet (then SIGTERM finds nothing in flight).
        deadline = time.monotonic() + _STARTUP_TIMEOUT
        while not started.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert started.exists(), f"slow request never reached the server: {result}"

        proc.send_signal(signal.SIGTERM)
        thread.join(timeout=_SHUTDOWN_TIMEOUT)

        assert result.get("status") == 200, f"slow request did not complete cleanly: {result}"

        # uvicorn drains gracefully, then re-raises the captured signal so the
        # process reports as signal-terminated (standard Unix daemon
        # semantics) — the point being tested is that this happens *after*
        # the in-flight request above already got its 200, not that the
        # process exits with code 0.
        returncode = proc.wait(timeout=_SHUTDOWN_TIMEOUT)
        assert returncode == -signal.SIGTERM, proc.stdout.read() if proc.stdout else returncode
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
