"""Issue #732: the setup page's time follows what happens on it.

In an install test the page closed after its 30 minutes while the person was
logging in at Tailscale, and it reported a failure although the server had
joined. These tests load ``v3/deploy/setup-page.py`` as a module and serve it
in this process (``test_setup_page.py`` runs the real page against a fake
``tailscale``); they prove:

- a step behind the code — the code entered, "Connect with Tailscale" or
  "Allow in Tailscale" opened — gives the page its full time again; nothing
  without the code does, nor does the status an open page polls;
- the page says how long it stays open and warns in its last five minutes,
  in the reader's language;
- the cloud step waits as long as the page has time, and that time can grow.
"""

from __future__ import annotations

import http.client
import importlib.util
import json
import os
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

SETUP_PAGE = Path(__file__).resolve().parents[3] / "deploy" / "setup-page.py"
CODE = "ABCD-EFGH-JKLM"
LOGIN_URL = "https://login.tailscale.com/a/test0123456789"
ALLOW_URL = "https://login.tailscale.com/f/funnel?node=test"
TARGET = "http://127.0.0.1:8422"


@pytest.fixture(scope="module")
def page() -> ModuleType:
    spec = importlib.util.spec_from_file_location("palaia_setup_page_time", SETUP_PAGE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Clock:
    """A clock the test moves by hand."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def serve(page: ModuleType) -> Iterator[Callable[[object], int]]:
    """Serves the page for a ``State`` in this process: yields a function that
    starts a server for one and returns its port."""
    servers = []

    def start(state: object) -> int:
        server = page.BoundedServer(("127.0.0.1", 0), page.make_handler(state))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return int(server.server_address[1])

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def _request(port: int, path: str) -> tuple[int, str | None, str]:
    """Status, Location and body; a redirect is not followed (it may lead to
    tailscale.com)."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        return resp.status, resp.getheader("Location"), resp.read().decode()
    finally:
        conn.close()


def test_each_step_behind_the_code_gives_the_page_its_full_time_again(
    page: ModuleType, serve: Callable[[object], int]
) -> None:
    clock = Clock()
    state = page.State(CODE, 8420, timeout=1800, clock=clock)
    state.login_url = LOGIN_URL
    port = serve(state)

    clock.now += 1700
    assert state.left() == 100
    status, _, body = _request(port, f"/connect?code={CODE}")
    assert status == 200 and 'href="/login?code=ABCDEFGHJKLM"' in body
    assert state.left() == 1800

    clock.now += 1700
    assert _request(port, "/login?code=abcdefghjklm")[:2] == (303, LOGIN_URL)
    assert state.left() == 1800

    # Joined; Tailscale asks the owner to allow cloud access first.
    state.ip = "100.64.0.7"
    state.address = ("http://palaia/", "", "")
    state.cloud = SimpleNamespace(link=ALLOW_URL, url=None, result=None)
    _, _, body = _request(port, f"/connect?code={CODE}")
    assert 'href="/allow?code=ABCDEFGHJKLM"' in body
    clock.now += 1700
    assert _request(port, f"/allow?code={CODE}")[:2] == (303, ALLOW_URL)
    assert state.left() == 1800

    # A button whose screen has passed leads back to the page.
    assert _request(port, f"/login?code={CODE}")[:2] == (303, "/connect?code=ABCDEFGHJKLM")


def test_nothing_without_the_code_keeps_the_page_open(
    page: ModuleType, serve: Callable[[object], int]
) -> None:
    """Otherwise anyone who finds the port could hold it open; and an open
    page's own polling would keep it open forever."""
    clock = Clock()
    state = page.State(CODE, 8420, timeout=1800, clock=clock)
    state.login_url = LOGIN_URL
    port = serve(state)
    clock.now += 1700
    for path in ("/", "/connect?code=WRONG-CODE-0000", "/login?code=WRONG-CODE-0000", "/allow"):
        status, location, body = _request(port, path)
        assert location is None, path
        assert LOGIN_URL not in body, path
    status, _, body = _request(port, f"/status?code={CODE}")
    assert status == 200 and json.loads(body)["left"] == 100
    assert state.left() == 100


@pytest.mark.parametrize(
    ("left", "css", "english", "german"),
    [
        (
            1800,
            "muted",
            "This page stays open for another 30 minutes.",
            "Diese Seite bleibt noch 30 Minuten offen.",
        ),
        (
            301,
            "muted",
            "This page stays open for another 6 minutes.",
            "Diese Seite bleibt noch 6 Minuten offen.",
        ),
        (300, "err", "This page closes in 5:00. ", "Diese Seite schließt sich in 5:00. "),
        (58.2, "err", "This page closes in 0:59. ", "Diese Seite schließt sich in 0:59. "),
        (
            0,
            "muted",
            "This setup page closes itself now.",
            "Diese Einrichtungsseite schließt sich jetzt von selbst.",
        ),
    ],
)
def test_the_page_says_how_long_it_stays_open(
    page: ModuleType, left: float, css: str, english: str, german: str
) -> None:
    for lang, expected in (("en", english), ("de", german)):
        found_css, text = page.left_text(left, page.TEXT[lang])
        assert found_css == css, lang
        assert text.startswith(expected), (lang, text)


def test_the_warning_says_what_keeps_the_page_open(page: ModuleType) -> None:
    assert "Take the next step now" in page.left_text(120, page.TEXT["en"])[1]
    assert "Mach jetzt den nächsten Schritt" in page.left_text(120, page.TEXT["de"])[1]


def test_every_screen_before_done_shows_the_time_and_counts_it_down(page: ModuleType) -> None:
    """The line is drawn on the server and then counted down in the browser,
    with the texts of the page's language; the screens that poll keep it to
    the page's own time."""
    t = page.TEXT["de"]
    clock = Clock()
    state = page.State(CODE, 8420, timeout=120, clock=clock)
    screens = {
        "code": page.code_form(t, left=state.left()),
        "wrong-code": page.code_form(t, t["wrong_code"], state.left()),
        "preparing": page.connect_body(state, CODE, t),
    }
    state.login_url = LOGIN_URL
    screens["join"] = page.connect_body(state, CODE, t)
    state.ip = "100.64.0.7"
    state.address = ("http://palaia/", "", "")
    state.cloud = SimpleNamespace(link=None, url=None, result=None)
    screens["cloud-check"] = page.connect_body(state, CODE, t)
    state.cloud.link = ALLOW_URL
    screens["cloud-link"] = page.connect_body(state, CODE, t)
    for name, body in screens.items():
        assert '<p class="err" id="left">Diese Seite schließt sich in 2:00.' in body, name
        assert '"open": "Diese Seite bleibt noch {minutes} Minuten offen."' in body, name
        assert "setInterval(show,1000)" in body, name
        if name not in ("code", "wrong-code"):
            assert "else setLeft(s.left)" in body, name
    state.cloud.result = "skipped"
    assert 'id="left"' not in page.connect_body(state, CODE, t)


def _fake_funnel(page: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A `tailscale funnel` that asks the owner to allow Funnel and waits."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "tailscale"
    fake.write_text(f"#!/bin/sh\necho 'To allow Funnel, visit: {ALLOW_URL}'\nexec sleep 60\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(page, "funnel_url", lambda target: None)
    monkeypatch.setattr(page, "free_funnel_port", lambda target: 443)


def test_the_cloud_step_waits_as_long_as_the_page_has_time(
    page: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The page had 1 s left; a step half a second in gave it 2 s more."""
    _fake_funnel(page, tmp_path, monkeypatch)
    end = [time.monotonic() + 1.0]

    def step() -> None:
        end[0] = time.monotonic() + 2.0

    threading.Timer(0.5, step).start()
    cloud = page.Cloud(TARGET)
    began = time.monotonic()
    cloud.run(lambda: end[0] - time.monotonic())
    took = time.monotonic() - began
    assert cloud.link == ALLOW_URL
    assert cloud.result == page.CLOUD_TIMEOUT
    assert 2.3 <= took < 10


def test_the_cloud_command_still_waits_its_given_seconds(
    page: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`setup-page.py cloud --wait N`, the installer's own cloud step."""
    _fake_funnel(page, tmp_path, monkeypatch)
    cloud = page.Cloud(TARGET)
    began = time.monotonic()
    cloud.run(1)
    assert cloud.result == page.CLOUD_TIMEOUT
    assert 0.9 <= time.monotonic() - began < 10
