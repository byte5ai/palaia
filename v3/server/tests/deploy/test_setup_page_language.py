"""Issue #704: the setup page speaks the browser's language, German or English.

``v3/deploy/setup-page.py`` picks the language from the request's
``Accept-Language`` header and draws every screen from its ``TEXT`` catalog.
These tests load the module and draw each screen directly, so they need no
process and no fake ``tailscale`` (``test_setup_page.py`` runs the real page);
they prove:

- the language follows the header's weights, with English as the fallback;
- both languages have the same keys and the same ``{placeholders}``;
- every screen draws in both languages (a key one language lacks fails here),
  and a German screen carries no English sentence from the catalog;
- what reaches the terminal and the installer stays English.
"""

from __future__ import annotations

import importlib.util
import re
import string
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

SETUP_PAGE = Path(__file__).resolve().parents[3] / "deploy" / "setup-page.py"


@pytest.fixture(scope="module")
def page() -> ModuleType:
    spec = importlib.util.spec_from_file_location("palaia_setup_page_language", SETUP_PAGE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("de-DE,de;q=0.9,en-US;q=0.8,en;q=0.7", "de"),
        ("de", "de"),
        ("DE-at", "de"),
        ("en-US,en;q=0.9,de;q=0.8", "en"),
        # Weights decide, not the order.
        ("en;q=0.5,de;q=0.8", "de"),
        # Neither language named, or only as "not acceptable": English.
        ("fr-FR,fr;q=0.9", "en"),
        ("fr-FR,fr;q=0.9,de;q=0.4", "de"),
        ("de;q=0", "en"),
        ("*", "en"),
        ("", "en"),
        (None, "en"),
        ("de;q=oops,en;q=0.1", "en"),
    ],
)
def test_the_language_comes_from_accept_language(
    page: ModuleType, header: str | None, expected: str
) -> None:
    assert page.pick_language(header) == expected


def _placeholders(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def test_both_languages_have_every_key_and_the_same_placeholders(page: ModuleType) -> None:
    assert set(page.TEXT) == {"en", "de"}
    english, german = page.TEXT["en"], page.TEXT["de"]
    assert sorted(german) == sorted(english), "keys only one language has: " + ", ".join(
        sorted(set(german) ^ set(english))
    )
    for key, text in english.items():
        assert text.strip() and german[key].strip(), key
        assert _placeholders(text) == _placeholders(german[key]), key


def _state(page: ModuleType, **fields: object) -> object:
    state = page.State("ABCD-EFGH-JKLM", 8420)
    for name, value in fields.items():
        setattr(state, name, value)
    return state


def _cloud(**fields: object) -> SimpleNamespace:
    return SimpleNamespace(**{"link": None, "url": None, "result": None, **fields})


def _screens(page: ModuleType, lang: str) -> dict[str, str]:
    """Every screen the page can show, drawn in `lang`."""
    t = page.TEXT[lang]
    code = "ABCD-EFGH-JKLM"
    joined = {"ip": "100.64.0.7", "address": ("http://palaia/", "http://palaia.ts.net/", "")}
    states = {
        "preparing": _state(page),
        "join": _state(page, login_url="https://login.tailscale.com/a/x"),
        "failed-cause": _state(
            page,
            failed="x",
            failed_said="requires mentioning all",
            failed_cause=page.SETTINGS_CAUSE,
        ),
        "failed-silent": _state(page, failed="x", failed_said="", failed_cause=page.NO_TUN_CAUSE),
        "failed-start": _state(page, failed="could not start tailscale: boom"),
        "cloud-check": _state(page, **joined, cloud=_cloud()),
        "cloud-link": _state(page, **joined, cloud=_cloud(link="https://login.tailscale.com/f/x")),
        "done": _state(page, **joined),
        "done-no-magicdns": _state(
            page, ip="100.64.0.7", address=("http://100.64.0.7:8420/", "", "note_no_magicdns")
        ),
        "done-port-80": _state(
            page,
            ip="100.64.0.7",
            address=("http://palaia:8420/", "http://palaia.ts.net:8420/", "note_port_80_busy"),
        ),
        "done-cloud-on": _state(page, **joined, cloud=_cloud(url="https://p.ts.net", result="on")),
        "done-cloud-skipped": _state(page, **joined, cloud=_cloud(result="skipped")),
        "done-cloud-timeout": _state(page, **joined, cloud=_cloud(result=page.CLOUD_TIMEOUT)),
        "done-cloud-port": _state(
            page, **joined, cloud=_cloud(url="https://p.ts.net:8443", result="on")
        ),
        "done-cloud-ports": _state(page, **joined, cloud=_cloud(result=page.FUNNEL_PORTS_TAKEN)),
        "done-cloud-not-on": _state(page, **joined, cloud=_cloud(result=page.CLOUD_NOT_ON)),
        "done-cloud-tailscale": _state(page, **joined, cloud=_cloud(result="error: <oops>")),
    }
    screens = {name: page.connect_body(state, code, t) for name, state in states.items()}
    screens["code"] = page.code_form(t, left=1800)
    screens["code-warning"] = page.code_form(t, left=120)
    screens["wrong-code"] = page.code_form(t, t["wrong_code"], 1800)
    return {name: page.render(body, lang) for name, body in screens.items()}


def test_every_screen_draws_in_both_languages(page: ModuleType) -> None:
    for lang in page.TEXT:
        for name, html in _screens(page, lang).items():
            assert f'<html lang="{lang}">' in html, name
            assert f"<title>{page.TEXT[lang]['title']}</title>" in html, name


def _sentences(text: str) -> list[str]:
    """The catalog text without markup and placeholders, in pieces to look for."""
    plain = re.sub(r"<[^>]+>", "", text)
    return [piece.strip() for piece in re.split(r"\{\w+\}", plain) if len(piece.strip()) > 3]


def test_a_german_screen_carries_no_english_text(page: ModuleType) -> None:
    english, german = page.TEXT["en"], page.TEXT["de"]
    pieces = {
        piece
        for key, text in english.items()
        if text != german[key]
        for piece in _sentences(text)
        if piece not in "".join(german.values())
    }
    assert pieces, "nothing to look for: the guard would prove nothing"
    for name, html in _screens(page, "de").items():
        leaked = sorted(piece for piece in pieces if piece in html)
        assert not leaked, f"{name}: {leaked}"


def test_the_german_screens_say_what_they_should(page: ModuleType) -> None:
    screens = _screens(page, "de")
    assert "Setup-Code" in screens["code"] and ">Weiter</button>" in screens["code"]
    assert "Dieser Code stimmt nicht." in screens["wrong-code"]
    assert ">Mit Tailscale verbinden</a>" in screens["join"]
    assert 'href="/login?code=ABCDEFGHJKLM"' in screens["join"]
    assert "Diese Seite bleibt noch 30 Minuten offen." in screens["code"]
    assert "Diese Seite schließt sich in 2:00." in screens["code-warning"]
    assert ">Privat lassen</button>" in screens["cloud-link"]
    assert ">In Tailscale erlauben</a>" in screens["cloud-link"]
    assert "MagicDNS ausgeschaltet" in screens["done-no-magicdns"]
    assert "Port 80" in screens["done-port-80"] and "Portnummer" in screens["done-port-80"]
    assert "niemand hat den Cloud-Zugang rechtzeitig erlaubt" in screens["done-cloud-timeout"]
    assert "endet die Cloud-Adresse auf :8443" in screens["done-cloud-port"]
    assert "Serve- oder Funnel-Einträge" in screens["done-cloud-ports"]
    english = _screens(page, "en")
    assert page.funnel_note("https://p.ts.net:8443") in english["done-cloud-port"]
    assert "ends in :" not in english["done-cloud-on"]
    assert "endet die Cloud-Adresse" not in screens["done-cloud-on"]
    # Tailscale's own words are its own, and escaped.
    assert "(requires mentioning all)" in screens["failed-cause"]
    assert "eigene Einstellungen" in screens["failed-cause"]
    assert "error: &lt;oops&gt;" in screens["done-cloud-tailscale"]
    assert "could not start tailscale: boom" in screens["failed-start"]


def test_the_terminal_and_the_installer_stay_english(page: ModuleType, monkeypatch) -> None:
    """The `address` lines feed get-palaia.sh's last message and the AI
    assistant's reply: English, whatever language a browser asked for."""
    monkeypatch.setattr(page, "tailnet_name", lambda: None)
    monkeypatch.setattr(page, "tailnet_ip", lambda: "100.64.0.7")
    printed: list[str] = []
    monkeypatch.setattr("builtins.print", lambda *args, **_: printed.append(" ".join(args)))
    assert page.address_main(SimpleNamespace(port=8420, port_80=1)) == 0
    assert f"address_note={page.NO_MAGICDNS_NOTE}" in printed
    assert page.TEXT["en"]["note_no_magicdns"] == page.NO_MAGICDNS_NOTE
