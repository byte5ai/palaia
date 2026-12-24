"""Add-on texts in the language of the request (owner decision 2026-12-23).

A catalog entry is written in English and may carry ``translations`` — its
name, one-liner, data note and every setting's title, description and
choices in the hub's other languages (:class:`~palaia_hub.market.models.
EntryTranslation`). The REST layer hands the dashboard an entry already put
into the language of the request (:func:`palaia_hub.i18n.current_locale`);
whatever a translation leaves out stays English. MCP answers stay English,
as every MCP result does (:mod:`palaia_hub.i18n`).

Only texts change. Setting names, types, defaults, which fields are secrets
and the option values stay exactly as the catalog has them, so the plan
hash an install is bound to (rc16 review) is the same in every language.
"""

from __future__ import annotations

import copy
from typing import Any

from ..i18n import DEFAULT_LOCALE, current_locale
from .models import EntryTranslation, MarketEntry

#: The ``config_schema`` string format whose value is a choice of several
#: options in an order, kept as one comma-separated string (SPEC-304).
ORDERED_LIST = "ordered-list"


def translation_for(entry: MarketEntry, locale: str | None = None) -> EntryTranslation | None:
    """The entry's texts in ``locale`` (the request's language when omitted)."""
    locale = locale or current_locale()
    if locale == DEFAULT_LOCALE:
        return None
    return entry.translations.get(locale)


def localized_schema(
    schema: dict[str, Any] | None, translation: EntryTranslation | None
) -> dict[str, Any] | None:
    """``schema`` with the titles and descriptions of ``translation``; a copy,
    the catalog's own schema is never changed."""
    if schema is None or translation is None or not translation.config:
        return schema
    out = copy.deepcopy(schema)
    properties = out.get("properties")
    if not isinstance(properties, dict):
        return out
    for name, field in translation.config.items():
        prop = properties.get(name)
        if not isinstance(prop, dict):
            continue
        if field.title:
            prop["title"] = field.title
        if field.description:
            prop["description"] = field.description
        options = prop.get("options")
        if isinstance(options, list):
            for option in options:
                if not isinstance(option, dict):
                    continue
                said = field.options.get(str(option.get("value")))
                if said is None:
                    continue
                if said.title:
                    option["title"] = said.title
                if said.description:
                    option["description"] = said.description
    return out


def localized_entry(entry: MarketEntry, locale: str | None = None) -> MarketEntry:
    """``entry`` as the dashboard shows it in ``locale``, without its
    ``translations`` (they are never sent)."""
    translation = translation_for(entry, locale)
    if translation is None:
        return entry.model_copy(update={"translations": {}})
    return entry.model_copy(
        update={
            "name": translation.name or entry.name,
            "one_liner": translation.one_liner or entry.one_liner,
            "data_note": translation.data_note or entry.data_note,
            "config_schema": localized_schema(entry.config_schema, translation),
            "translations": {},
        }
    )


def search_texts(entry: MarketEntry, locale: str | None = None) -> tuple[str, ...]:
    """What a search matches: the English texts and those of ``locale``."""
    texts = [entry.name, entry.one_liner, entry.data_note or ""]
    translation = translation_for(entry, locale)
    if translation is not None:
        texts += [translation.name or "", translation.one_liner or "", translation.data_note or ""]
    return tuple(text for text in texts if text)


__all__ = [
    "ORDERED_LIST",
    "localized_entry",
    "localized_schema",
    "search_texts",
    "translation_for",
]
