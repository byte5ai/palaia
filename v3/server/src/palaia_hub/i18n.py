"""The hub's languages (issue 718): English, German, Spanish, French, Italian.

The dashboard speaks the language the browser asks for, and the hub answers
in the same one: every text the hub writes for a person — an API error's
``detail``, a start-up problem, a self-test result, its own sign-in and
consent pages — follows the request's ``Accept-Language`` header (RFC 9110
§12.5.4), English when it names none of these languages. The dashboard's API
client sends its page language in that header, so both always agree.

How a module adopts it:

1. Its texts go into one catalog, defined once at module level::

       _T = define_messages("backups", {
           "en": {"not_found": "There is no backup called {name}."},
           "de": {"not_found": "Es gibt kein Backup namens {name}."},
           "es": {...}, "fr": {...}, "it": {...},
       })

   Every language has exactly the English keys and, in each text, exactly
   the English ``{placeholders}`` — :func:`define_messages` refuses anything
   else when the module is imported, so a missing translation stops the hub
   and every test that imports the module. Literal braces are doubled
   (``{{``), as in :meth:`str.format`. The tone is the dashboard's: plain and
   informal ("du", "tú", "tu").

2. A request handler says ``_T("not_found", name=name)``: the text in the
   language of the request being served (:class:`LocaleMiddleware` sets it).
   Code that runs outside a request (start-up, a background job) and keeps a
   text to show later stores ``_T.later("key", ...)`` — a :class:`Text` that
   is put into words when it is shown, in the language of that request. A
   text that must outlive a restart of the hub is stored as
   :meth:`Text.to_json` and read back with :func:`text_from_json`.

What stays English: logs, the CLI, MCP tool results (agents read those; an
MCP client sends no ``Accept-Language``), and the words of other programs the
hub passes on (Tailscale's, Docker's, a provider's error).
"""

from __future__ import annotations

import json
import string
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Final, Literal, get_args

from starlette.types import ASGIApp, Receive, Scope, Send

Locale = Literal["en", "de", "es", "fr", "it"]
LOCALES: Final[tuple[Locale, ...]] = get_args(Locale)
DEFAULT_LOCALE: Final[Locale] = "en"

_current: ContextVar[Locale] = ContextVar("palaia_locale", default=DEFAULT_LOCALE)


def pick_locale(accept_language: str | None) -> Locale:
    """The language for an ``Accept-Language`` header.

    The supported language the header weighs highest, by its primary subtag
    (``de-AT`` is German); at equal weight the one named first. A ``*``
    stands for every supported language the header does not name, and
    ``q=0`` rules a language out. English when the header is missing or
    leaves none of them. For the lists browsers send, the same rule as the
    setup page's ``pick_language`` and the dashboard's ``pickLocale``.
    """
    named: dict[str, tuple[float, int]] = {}
    wildcard: tuple[float, int] | None = None
    for position, part in enumerate((accept_language or "").split(",")):
        tag, _, params = part.partition(";")
        primary = tag.strip().lower().replace("_", "-").split("-", 1)[0]
        if not primary:
            continue
        weight = 1.0
        for param in params.split(";"):
            name, _, value = param.partition("=")
            if name.strip().lower() == "q":
                try:
                    weight = float(value.strip())
                except ValueError:
                    weight = 0.0
        if primary == "*":
            wildcard = wildcard or (weight, position)
        elif primary not in named or weight > named[primary][0]:
            # The higher weight brings its own position (#1091): a later,
            # weightier entry does not keep an earlier, lighter one's place.
            named[primary] = (weight, position)
    best: Locale = DEFAULT_LOCALE
    best_rank = (0.0, 0)
    for locale in LOCALES:
        weight, position = named.get(locale) or wildcard or (0.0, 0)
        rank = (weight, -position)
        if weight > 0 and rank > best_rank:
            best, best_rank = locale, rank
    return best


def current_locale() -> Locale:
    """The language of the request being served (English outside one)."""
    return _current.get()


@contextmanager
def use_locale(locale: Locale) -> Iterator[None]:
    """Speak ``locale`` inside the ``with`` block."""
    token = _current.set(locale)
    try:
        yield
    finally:
        _current.reset(token)


def _placeholders(template: str) -> frozenset[str]:
    return frozenset(
        field.split(".", 1)[0].split("[", 1)[0]
        for _, field, _, _ in string.Formatter().parse(template)
        if field is not None
    )


@dataclass(frozen=True, eq=False)
class Messages:
    """One module's texts in every language (see :func:`define_messages`)."""

    namespace: str
    by_locale: Mapping[Locale, Mapping[str, str]]

    def text(self, key: str, /, *, locale: Locale, **params: object) -> str:
        """The text ``key`` in ``locale`` with ``params`` filled in."""
        # A ``Text`` inside a text (a reason, a page name) is said in the same language.
        said = {
            name: value.render(locale) if isinstance(value, Text) else value
            for name, value in params.items()
        }
        return self.by_locale[locale][key].format(**said)

    def __call__(self, key: str, /, **params: object) -> str:
        """The text ``key`` in the language of the request being served."""
        return self.text(key, locale=current_locale(), **params)

    def later(self, key: str, /, **params: object) -> Text:
        """The text ``key``, put into words only when it is shown."""
        if key not in self.by_locale[DEFAULT_LOCALE]:
            raise KeyError(f"{self.namespace}: no text {key!r}")
        return Text(self, key, tuple(sorted(params.items())))


@dataclass(frozen=True)
class Text:
    """A text kept to be shown later, in the language current then.

    ``str(text)`` says it in the current language; two ``Text`` values are
    equal when they say the same thing, whatever the language.
    """

    messages: Messages
    key: str
    params: tuple[tuple[str, object], ...]

    def render(self, locale: Locale) -> str:
        return self.messages.text(self.key, locale=locale, **dict(self.params))

    def __str__(self) -> str:
        return self.render(current_locale())

    def to_json(self) -> dict[str, Any]:
        """The text by its key, to be stored (:func:`text_from_json`)."""
        return {
            "catalog": self.messages.namespace,
            "key": self.key,
            "params": {
                name: value.to_json()
                if isinstance(value, Text)
                else value
                if isinstance(value, str | int | float)
                else str(value)
                for name, value in self.params
            },
        }


_registry: dict[str, Messages] = {}


def reason_of(exc: BaseException) -> Text | str:
    """What ``exc`` says, kept for later where it was raised with a ``Text``
    (``raise SomeError(_T.later(...))``), so that a reason met in the
    background is still read in the reader's language."""
    first = exc.args[0] if len(exc.args) == 1 else None
    return first if isinstance(first, Text) else str(exc)


def text_from_json(stored: object) -> Text | None:
    """The text :meth:`Text.to_json` stored. ``None`` when this palaia cannot
    say it: it is none, or its catalog, key or placeholders changed since."""
    if not isinstance(stored, dict):
        return None
    messages, key = _registry.get(str(stored.get("catalog"))), stored.get("key")
    params = stored.get("params")
    if messages is None or not isinstance(key, str) or not isinstance(params, dict):
        return None
    template = messages.by_locale[DEFAULT_LOCALE].get(key)
    if template is None or not _placeholders(template) <= set(params):
        return None
    said: dict[str, object] = {}
    for name, value in params.items():
        said[name] = text_from_json(value) if isinstance(value, dict) else value
        if said[name] is None:
            return None
    return messages.later(key, **said)


def stored_text(text: str | Text) -> tuple[str, str | None]:
    """``text`` as English words and, when translatable, its stored form:
    the two columns a table keeps for a text shown later."""
    if isinstance(text, Text):
        return text.render(DEFAULT_LOCALE), json.dumps(text.to_json())
    return text, None


def said_text(words: str, stored: str | None) -> str:
    """What :func:`stored_text` kept, in the current language; its English
    words when this palaia no longer knows the text."""
    if not stored:
        return words
    try:
        text = text_from_json(json.loads(stored))
    except ValueError:
        return words
    return words if text is None else str(text)


def define_messages(namespace: str, translations: Mapping[str, Mapping[str, str]]) -> Messages:
    """Register one module's texts; refuse an incomplete or mismatched catalog.

    Raises :class:`ValueError` naming every problem: a language missing or
    unknown, a key one language lacks or adds, a text that is empty or whose
    ``{placeholders}`` differ from the English one, a namespace defined twice
    with different texts.
    """
    problems: list[str] = []
    unknown = sorted(set(translations) - set(LOCALES))
    problems += [f"{namespace}: unknown language {code!r}" for code in unknown]
    english = translations.get(DEFAULT_LOCALE)
    if english is None:
        raise ValueError(f"{namespace}: no English texts")
    for locale in LOCALES:
        catalog = translations.get(locale)
        if catalog is None:
            problems.append(f"{namespace}: no {locale} texts")
            continue
        problems += [f"{namespace}.{k}: missing in {locale}" for k in english if k not in catalog]
        problems += [f"{namespace}.{k}: only in {locale}" for k in catalog if k not in english]
        for key, template in catalog.items():
            if key not in english:
                continue
            if not template.strip():
                problems.append(f"{namespace}.{key}: empty in {locale}")
                continue
            try:
                mine, theirs = _placeholders(template), _placeholders(english[key])
            except ValueError as exc:
                problems.append(f"{namespace}.{key}: broken braces in {locale} ({exc})")
                continue
            if mine != theirs:
                problems.append(
                    f"{namespace}.{key}: placeholders {sorted(mine)} in {locale}, "
                    f"{sorted(theirs)} in en"
                )
    messages = Messages(
        namespace,
        {locale: dict(translations.get(locale, {})) for locale in LOCALES},
    )
    existing = _registry.get(namespace)
    if existing is not None and existing.by_locale != messages.by_locale:
        problems.append(f"{namespace}: defined twice with different texts")
    if problems:
        raise ValueError("incomplete translations:\n" + "\n".join(problems))
    _registry[namespace] = messages
    return messages


def registered_messages() -> list[Messages]:
    """Every catalog defined so far, for the completeness test."""
    return list(_registry.values())


class LocaleMiddleware:
    """Serve every HTTP and WebSocket request in the language it asks for.

    Outermost in the stack, so the texts the other middlewares write (the
    sign-in gate's 401, the cloud entry's refusal) follow it too.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        header = ""
        for name, value in scope.get("headers", ()):
            if name == b"accept-language":
                header = value.decode("latin-1")
                break
        token = _current.set(pick_locale(header))
        try:
            await self.app(scope, receive, send)
        finally:
            _current.reset(token)


__all__ = [
    "DEFAULT_LOCALE",
    "LOCALES",
    "Locale",
    "LocaleMiddleware",
    "Messages",
    "Text",
    "current_locale",
    "define_messages",
    "pick_locale",
    "reason_of",
    "said_text",
    "stored_text",
    "registered_messages",
    "text_from_json",
    "use_locale",
]
