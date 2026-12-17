"""Issue 1135: one word per concept per language, in the hub's texts too.

``v3/web/src/lib/glossary.json`` lists per language the word the dashboard
uses for a concept and the phrases that once named the same thing in
another word — only phrases that are wrong in any sentence of that language.
The dashboard, the docs site and the install skill are checked against it by
``web/src/lib/glossary.test.tsx``; this checks every catalog of the hub
(``define_messages``) and the setup page's texts (``deploy/setup-page.py``).
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import pkgutil
import re
from pathlib import Path

import pytest

import palaia_hub
from palaia_hub.i18n import LOCALES, registered_messages

V3 = Path(__file__).resolve().parents[2]
GLOSSARY = json.loads((V3 / "web" / "src" / "lib" / "glossary.json").read_text(encoding="utf-8"))
SETUP_PAGE = V3 / "deploy" / "setup-page.py"


def has_phrase(text: str, phrase: str) -> bool:
    """Whether ``text`` has ``phrase`` as whole words, whatever the case."""
    words = r"\s+".join(re.escape(word) for word in phrase.split())
    return re.search(rf"(?<![^\W_]){words}(?![^\W_])", text, re.IGNORECASE) is not None


def _hub_texts(locale: str) -> list[tuple[str, str]]:
    root = Path(palaia_hub.__file__).parent
    for info in pkgutil.walk_packages([str(root)], prefix="palaia_hub."):
        parts = info.name.split(".")[1:]
        path = (
            root.joinpath(*parts, "__init__.py")
            if info.ispkg
            else root.joinpath(*parts).with_suffix(".py")
        )
        if path.is_file() and "define_messages(" in path.read_text(encoding="utf-8"):
            importlib.import_module(info.name)
    texts = [
        (f"hub {messages.namespace}.{key}", text)
        for messages in registered_messages()
        for key, text in messages.by_locale[locale].items()
    ]
    spec = importlib.util.spec_from_file_location("palaia_setup_page_glossary", SETUP_PAGE)
    assert spec and spec.loader
    page = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(page)
    texts += [(f"setup page {key}", text) for key, text in page.TEXT[locale].items()]
    return texts


def test_the_glossary_has_every_language() -> None:
    assert sorted(GLOSSARY) == sorted(LOCALES)


@pytest.mark.parametrize("locale", LOCALES)
def test_every_hub_text_names_each_concept_with_the_glossary_word(locale: str) -> None:
    found = [
        f'{where}: "{variant}" — {entry["concept"]} is "{entry["term"]}"'
        for where, text in _hub_texts(locale)
        for entry in GLOSSARY[locale]
        for variant in entry["not"]
        if has_phrase(text, variant)
    ]
    assert found == []


def test_a_phrase_matches_whole_words_in_any_case() -> None:
    assert has_phrase("Öffne das Werkzeug-Set.", "werkzeug-set")
    assert has_phrase("l'accesso al\n  dashboard", "al dashboard")
    assert not has_phrase("Sessions en directement", "Sessions en direct")
    assert not has_phrase("Inhaber-Konto", "Haber-Konto")
