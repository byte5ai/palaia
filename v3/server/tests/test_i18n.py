"""Issue 718: the hub answers in the language the request asks for.

The language comes from ``Accept-Language`` with English as the fallback, a
catalog with a gap in any language is refused when its module is imported,
and every catalog in the hub is complete — this file imports every module
that defines one, so a catalog added later is checked too.
"""

from __future__ import annotations

import importlib
import pkgutil
from pathlib import Path

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

import palaia_hub
from palaia_hub.i18n import (
    LOCALES,
    LocaleMiddleware,
    Text,
    current_locale,
    define_messages,
    pick_locale,
    registered_messages,
    use_locale,
)


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("de-DE,de;q=0.9,en-US;q=0.8,en;q=0.7", "de"),
        ("es-MX", "es"),
        ("fr-CH, fr;q=0.9, en;q=0.8", "fr"),
        ("it", "it"),
        ("de_AT", "de"),
        ("DE-ch", "de"),
        ("en-GB,de;q=0.8", "en"),
        # Weight wins over order; equal weight goes by order.
        ("en;q=0.5,it;q=0.9", "it"),
        ("fr,de", "fr"),
        # A later, higher weight counts at its own place in the list.
        ("de-AT;q=0.1,fr;q=1,de-DE;q=1", "fr"),
        ("de-AT;q=0.1,de-DE;q=1,fr;q=1", "de"),
        # A language the hub does not speak is passed over.
        ("pt-BR,nl;q=0.9,it;q=0.8", "it"),
        ("pt-PT,ja", "en"),
        ("de;q=0", "en"),
        # "*" stands for every language not named; q=0 rules one out.
        ("*;q=1, en;q=0", "de"),
        ("en;q=0, fr;q=0.5, *;q=0.1", "fr"),
        ("ja, *;q=0.5", "en"),
        ("*", "en"),
        ("de-AT;q=0.8, de;q=0", "de"),
        ("de;q=abc", "en"),
        ("", "en"),
        (None, "en"),
    ],
)
def test_pick_locale(header: str | None, expected: str) -> None:
    assert pick_locale(header) == expected


_PROBE = define_messages(
    "test-i18n-probe",
    {
        "en": {"hello": "Hello {name}", "plain": "Nothing to fill"},
        "de": {"hello": "Hallo {name}", "plain": "Nichts einzusetzen"},
        "es": {"hello": "Hola {name}", "plain": "Nada que rellenar"},
        "fr": {"hello": "Bonjour {name}", "plain": "Rien à remplir"},
        "it": {"hello": "Ciao {name}", "plain": "Niente da riempire"},
    },
)


def test_a_text_follows_the_current_language() -> None:
    assert _PROBE("hello", name="Ada") == "Hello Ada"
    with use_locale("fr"):
        assert current_locale() == "fr"
        assert _PROBE("hello", name="Ada") == "Bonjour Ada"
    assert _PROBE("hello", name="Ada") == "Hello Ada"


def test_a_text_kept_for_later_is_put_into_words_when_shown() -> None:
    kept = _PROBE.later("hello", name="Ada")
    assert isinstance(kept, Text)
    with use_locale("it"):
        assert str(kept) == "Ciao Ada"
    with use_locale("de"):
        assert str(kept) == "Hallo Ada"
    assert kept == _PROBE.later("hello", name="Ada")
    assert len({kept, _PROBE.later("hello", name="Ada")}) == 1
    with pytest.raises(KeyError):
        _PROBE.later("no-such-key")


def test_a_text_inside_a_text_is_said_in_the_same_language() -> None:
    outer = _PROBE.later("hello", name=_PROBE.later("plain"))
    assert outer.render("de") == "Hallo Nichts einzusetzen"
    assert outer.render("en") == "Hello Nothing to fill"
    with use_locale("fr"):
        assert outer.render("it") == "Ciao Niente da riempire"
        assert str(outer) == "Bonjour Rien à remplir"


def _five(**overrides: dict[str, str]) -> dict[str, dict[str, str]]:
    base: dict[str, dict[str, str]] = {locale: {"a": f"{locale} {{x}}"} for locale in LOCALES}
    base.update(overrides)
    return base


@pytest.mark.parametrize(
    ("translations", "problem"),
    [
        ({k: v for k, v in _five().items() if k != "it"}, "no it texts"),
        (_five(de={}), "a: missing in de"),
        (_five(es={"a": "es {x}", "b": "extra"}), "b: only in es"),
        (_five(fr={"a": "fr {y}"}), "placeholders ['y'] in fr"),
        (_five(fr={"a": "fr"}), "placeholders [] in fr"),
        (_five(it={"a": "  "}), "a: empty in it"),
        (_five(de={"a": "de {x"}), "broken braces in de"),
        ({**_five(), "pt": {"a": "pt {x}"}}, "unknown language 'pt'"),
    ],
)
def test_an_incomplete_catalog_is_refused(
    translations: dict[str, dict[str, str]], problem: str
) -> None:
    with pytest.raises(ValueError, match="incomplete translations") as caught:
        define_messages("test-i18n-broken", translations)
    assert problem in str(caught.value)


def test_a_namespace_cannot_be_defined_twice_with_other_texts() -> None:
    define_messages("test-i18n-twice", _five())
    define_messages("test-i18n-twice", _five())  # the same again is a re-import
    with pytest.raises(ValueError, match="defined twice"):
        define_messages("test-i18n-twice", _five(de={"a": "anders {x}"}))


def test_the_middleware_serves_each_request_in_its_language() -> None:
    app = FastAPI()

    @app.get("/hello")
    async def hello() -> dict[str, str]:
        return {"text": _PROBE("hello", name="Ada")}

    @app.get("/sync")
    def sync_hello() -> dict[str, str]:  # runs in a worker thread
        return {"text": _PROBE("plain")}

    @app.get("/fail")
    async def fail() -> None:
        raise HTTPException(404, detail=_PROBE("hello", name="nobody"))

    app.add_middleware(LocaleMiddleware)
    client = TestClient(app)
    assert client.get("/hello", headers={"Accept-Language": "es"}).json() == {"text": "Hola Ada"}
    assert client.get("/hello").json() == {"text": "Hello Ada"}
    assert client.get("/sync", headers={"Accept-Language": "it-IT"}).json() == {
        "text": "Niente da riempire"
    }
    assert client.get("/fail", headers={"Accept-Language": "de"}).json() == {
        "detail": "Hallo nobody"
    }
    # Nothing leaks into the next request or out of the request.
    assert client.get("/hello", headers={"Accept-Language": "ja"}).json() == {"text": "Hello Ada"}
    assert current_locale() == "en"


def _modules_with_catalogs() -> list[str]:
    root = Path(palaia_hub.__file__).parent
    names = []
    for info in pkgutil.walk_packages([str(root)], prefix="palaia_hub."):
        if info.ispkg:
            path = root.joinpath(*info.name.split(".")[1:], "__init__.py")
        else:
            path = root.joinpath(*info.name.split(".")[1:]).with_suffix(".py")
        if path.is_file() and "define_messages(" in path.read_text(encoding="utf-8"):
            names.append(info.name)
    return names


def test_every_catalog_in_the_hub_is_complete() -> None:
    modules = [name for name in _modules_with_catalogs() if name != "palaia_hub.i18n"]
    for name in modules:
        importlib.import_module(name)  # define_messages refuses a gap on import
    namespaces = {m.namespace for m in registered_messages()}
    assert len(namespaces) >= len(modules)
    for messages in registered_messages():
        english = messages.by_locale["en"]
        for locale in LOCALES:
            assert set(messages.by_locale[locale]) == set(english), (messages.namespace, locale)
