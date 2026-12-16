"""Issues #704, #718: the setup page speaks the browser's language: English,
German, Spanish, French or Italian.

``v3/deploy/setup-page.py`` picks the language from the request's
``Accept-Language`` header and draws every screen from its ``TEXT`` catalog.
These tests load the module and draw each screen directly, so they need no
process and no fake ``tailscale`` (``test_setup_page.py`` runs the real page);
they prove:

- the language follows the header's weights, with English as the fallback;
- every language has the same keys and the same ``{placeholders}``;
- every screen draws in every language (a key one language lacks fails here),
  and no other language's screen carries an English sentence from the catalog;
- palaia's own words are translated while Tailscale's and the system's own
  words pass through unchanged (and escaped);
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
        ("es-ES,es;q=0.9,en;q=0.8", "es"),
        ("es-419", "es"),
        ("fr-FR,fr;q=0.9", "fr"),
        ("fr-CA,en;q=0.9", "fr"),
        ("it-IT,it;q=0.9,en;q=0.8", "it"),
        ("en;q=0.5,it;q=0.6", "it"),
        ("nl-NL,nl;q=0.9,fr;q=0.4", "fr"),
        # No supported language named, or only as "not acceptable": English.
        ("nl-NL,nl;q=0.9", "en"),
        ("pt-BR,pt;q=0.9", "en"),
        ("de;q=0", "en"),
        ("es;q=0,it;q=0", "en"),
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


LANGUAGES = ("en", "de", "es", "fr", "it")
OTHER_LANGUAGES = LANGUAGES[1:]


def test_the_page_speaks_every_language_and_english_first(page: ModuleType) -> None:
    assert page.LANGUAGES == LANGUAGES


@pytest.mark.parametrize("lang", OTHER_LANGUAGES)
def test_every_language_has_every_key_and_the_same_placeholders(
    page: ModuleType, lang: str
) -> None:
    english, other = page.TEXT["en"], page.TEXT[lang]
    assert sorted(other) == sorted(english), f"keys only {lang!r} or 'en' has: " + ", ".join(
        sorted(set(other) ^ set(english))
    )
    for key, text in english.items():
        assert text.strip() and other[key].strip(), key
        assert _placeholders(text) == _placeholders(other[key]), key


def _state(page: ModuleType, **fields: object) -> object:
    state = page.State("ABCD-EFGH-JKLM", 8420)
    for name, value in fields.items():
        setattr(state, name, value)
    return state


def _cloud(**fields: object) -> SimpleNamespace:
    return SimpleNamespace(
        **{"link": None, "url": None, "result": None, "start_error": None, **fields}
    )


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
        "failed-start": _state(
            page,
            failed="could not start tailscale: [Errno 2] <boom>",
            start_error="[Errno 2] <boom>",
        ),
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
        "done-cloud-start": _state(
            page,
            **joined,
            cloud=_cloud(
                result="could not start tailscale: [Errno 13] <denied>",
                start_error="[Errno 13] <denied>",
            ),
        ),
    }
    screens = {name: page.connect_body(state, code, t) for name, state in states.items()}
    screens["code"] = page.code_form(t, left=1800)
    screens["code-warning"] = page.code_form(t, left=120)
    screens["wrong-code"] = page.code_form(t, t["wrong_code"], 1800)
    return {name: page.render(body, lang) for name, body in screens.items()}


def test_every_screen_draws_in_every_language(page: ModuleType) -> None:
    assert set(page.TEXT) == set(LANGUAGES)
    for lang in page.TEXT:
        for name, html in _screens(page, lang).items():
            assert f'<html lang="{lang}">' in html, name
            assert f"<title>{page.TEXT[lang]['title']}</title>" in html, name


def _sentences(text: str) -> list[str]:
    """The catalog text without markup and placeholders, in pieces to look for."""
    plain = re.sub(r"<[^>]+>", "", text)
    return [piece.strip() for piece in re.split(r"\{\w+\}", plain) if len(piece.strip()) > 3]


@pytest.mark.parametrize("lang", OTHER_LANGUAGES)
def test_no_other_language_screen_carries_english_text(page: ModuleType, lang: str) -> None:
    english, other = page.TEXT["en"], page.TEXT[lang]
    pieces = {
        piece
        for key, text in english.items()
        if text != other[key]
        for piece in _sentences(text)
        if piece not in "".join(other.values())
    }
    assert "could not start tailscale:" in pieces
    for name, html in _screens(page, lang).items():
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
    # palaia's words in German, the system's own as they are (escaped).
    assert "Tailscale ließ sich nicht starten: [Errno 2] &lt;boom&gt;" in screens["failed-start"]
    assert (
        "Der Cloud-Zugang ist aus (Tailscale ließ sich nicht starten: [Errno 13] &lt;denied&gt;)"
        in screens["done-cloud-start"]
    )
    assert "could not start tailscale: [Errno 2] &lt;boom&gt;" in english["failed-start"]


@pytest.mark.parametrize(
    ("lang", "expected"),
    [
        (
            "es",
            {
                "code": ["Código de configuración", ">Continuar</button>"],
                "wrong-code": ["Ese código no es correcto."],
                "join": [">Conectar con Tailscale</a>"],
                "cloud-link": [">Mantenerlo privado</button>", ">Permitir en Tailscale</a>"],
                "done": ["Este servidor ya está en tu red privada."],
                "done-cloud-timeout": ["nadie permitió el acceso en la nube a tiempo"],
                "failed-start": ["no se pudo iniciar Tailscale: [Errno 2] &lt;boom&gt;"],
                "failed-cause": ["(requires mentioning all)", "ajustes propios"],
            },
        ),
        (
            "fr",
            {
                "code": ["Code de configuration", ">Continuer</button>"],
                "wrong-code": ["Ce code n&#x27;est pas le bon."],  # escaped as an error
                "join": [">Connecter avec Tailscale</a>"],
                "cloud-link": [">Garder privé</button>", ">Autoriser dans Tailscale</a>"],
                "done": ["Ce serveur est maintenant sur ton réseau privé."],
                "done-cloud-timeout": ["personne n'a autorisé l'accès cloud à temps"],
                "failed-start": ["impossible de démarrer Tailscale : [Errno 2] &lt;boom&gt;"],
                "failed-cause": ["(requires mentioning all)", "propres réglages"],
            },
        ),
        (
            "it",
            {
                "code": ["Codice di configurazione", ">Continua</button>"],
                "wrong-code": ["Questo codice non è corretto."],
                "join": [">Collega con Tailscale</a>"],
                "cloud-link": [">Lascialo privato</button>", ">Consenti in Tailscale</a>"],
                "done": ["Questo server ora è nella tua rete privata."],
                "done-cloud-timeout": ["nessuno ha consentito l'accesso cloud in tempo"],
                "failed-start": ["impossibile avviare Tailscale: [Errno 2] &lt;boom&gt;"],
                "failed-cause": ["(requires mentioning all)", "impostazioni proprie"],
            },
        ),
    ],
)
def test_the_spanish_french_and_italian_screens_say_what_they_should(
    page: ModuleType, lang: str, expected: dict[str, list[str]]
) -> None:
    screens = _screens(page, lang)
    for name, texts in expected.items():
        for text in texts:
            assert text in screens[name], f"{lang} {name}: {text!r}"


def test_the_terminal_and_the_installer_stay_english(
    page: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The `address` lines feed get-palaia.sh's last message and the AI
    assistant's reply: English, whatever language a browser asked for."""
    monkeypatch.setattr(page, "tailnet_name", lambda: None)
    monkeypatch.setattr(page, "tailnet_ip", lambda: "100.64.0.7")
    printed: list[str] = []
    monkeypatch.setattr("builtins.print", lambda *args, **_: printed.append(" ".join(args)))
    assert page.address_main(SimpleNamespace(port=8420, port_80=1)) == 0
    assert f"address_note={page.NO_MAGICDNS_NOTE}" in printed
    assert page.TEXT["en"]["note_no_magicdns"] == page.NO_MAGICDNS_NOTE
