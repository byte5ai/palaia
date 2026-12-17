"""Validation errors that never repeat what was sent (SPEC-705 "Safety").

FastAPI's default answer to a request that does not fit its model is a 422
whose ``detail`` lists, per error, the ``input`` that failed and its ``loc``
— the path of keys that led there. On a route that receives a secret that
is the secret itself: a credential value sent as a number instead of text
comes straight back in the error body, and with it into any log, proxy or
browser console that keeps responses. A key the model does not know lands in
``loc`` too, and a value pasted into the wrong field is exactly such a key.

:class:`QuietValidationRoute` is the route class for every router that
receives credential values, device sign-ins or backup passwords. It answers
the same 422 in plain words naming only the fields the route itself declares
— never a value, never a key the caller made up. ``backup_api`` reads its
password bodies by hand for the same reason; this is that rule for routes
that keep their request models.
"""

from __future__ import annotations

from collections.abc import Callable, Coroutine, Iterable, Sequence
from typing import Any

from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from ..i18n import define_messages

#: The 422's sentences, in the dashboard's language (issue 718).
_T = define_messages(
    "security.quiet_validation",
    {
        "en": {
            "generic": "The request does not have the form palaia expects. Nothing was changed.",
            "json_invalid": "The request body is not valid JSON.",
            "extra_field": "The request has a field palaia does not know.",
            "missing": "'{field}' is missing.",
            "wrong_form": "'{field}' does not have the expected form.",
        },
        "de": {
            "generic": (
                "Die Anfrage hat nicht die Form, die palaia erwartet. Es wurde nichts geändert."
            ),
            "json_invalid": "Der Inhalt der Anfrage ist kein gültiges JSON.",
            "extra_field": "Die Anfrage hat ein Feld, das palaia nicht kennt.",
            "missing": "'{field}' fehlt.",
            "wrong_form": "'{field}' hat nicht die erwartete Form.",
        },
        "es": {
            "generic": ("La solicitud no tiene la forma que palaia espera. No se cambió nada."),
            "json_invalid": "El cuerpo de la solicitud no es JSON válido.",
            "extra_field": "La solicitud tiene un campo que palaia no conoce.",
            "missing": "Falta '{field}'.",
            "wrong_form": "'{field}' no tiene la forma esperada.",
        },
        "fr": {
            "generic": ("La requête n'a pas la forme attendue par palaia. Rien n'a été modifié."),
            "json_invalid": "Le corps de la requête n'est pas du JSON valide.",
            "extra_field": "La requête contient un champ que palaia ne connaît pas.",
            "missing": "'{field}' manque.",
            "wrong_form": "'{field}' n'a pas la forme attendue.",
        },
        "it": {
            "generic": (
                "La richiesta non ha la forma che palaia si aspetta. Non è stato cambiato nulla."
            ),
            "json_invalid": "Il corpo della richiesta non è un JSON valido.",
            "extra_field": "La richiesta ha un campo che palaia non conosce.",
            "missing": "Manca '{field}'.",
            "wrong_form": "'{field}' non ha la forma attesa.",
        },
    },
)

#: Said when nothing more specific can be said without quoting the caller (in
#: English; the answer itself is in the request's language).
GENERIC_DETAIL = _T.text("generic", locale="en")


def _declared_fields(route: APIRoute) -> set[str]:
    """Top-level names this route's own request models and parameters declare."""
    names: set[str] = set()
    dependant = route.dependant
    for param in (*dependant.path_params, *dependant.query_params, *dependant.header_params):
        names.add(param.alias)
    for param in dependant.body_params:
        names.add(param.alias)
        annotation = getattr(param.field_info, "annotation", None)
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            names.update(field.alias or name for name, field in annotation.model_fields.items())
    return names


def describe_errors(errors: Sequence[Any], declared: Iterable[str]) -> str:
    """One plain sentence per distinct problem, quoting only declared names."""
    known = set(declared)
    sentences: list[str] = []
    for error in errors:
        if not isinstance(error, dict):
            continue
        kind = str(error.get("type", ""))
        loc = [part for part in error.get("loc", ()) if isinstance(part, str)]
        # The first name after "body"/"query"/"path" is the field; anything
        # deeper may be a key the caller chose, so it is never quoted.
        field = next((part for part in loc[1:] if part in known), None)
        if kind == "json_invalid":
            sentence = _T("json_invalid")
        elif kind == "extra_forbidden":
            sentence = _T("extra_field")
        elif field is None:
            sentence = _T("generic")
        elif kind == "missing":
            sentence = _T("missing", field=field)
        else:
            sentence = _T("wrong_form", field=field)
        if sentence not in sentences:
            sentences.append(sentence)
    return " ".join(sentences) or _T("generic")


class QuietValidationRoute(APIRoute):
    """An ``APIRoute`` whose 422 names the problem, never the input (module docstring)."""

    def describe(self, errors: Sequence[Any], declared: set[str]) -> str:
        """The 422's sentence. A subclass whose model raises errors of its
        own that never quote the input may pass those on."""
        return describe_errors(errors, declared)

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()
        declared = _declared_fields(self)

        async def quiet_handler(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as exc:
                return JSONResponse(
                    {"detail": self.describe(exc.errors(), declared)},
                    status_code=422,
                    headers={"cache-control": "no-store"},
                )

        return quiet_handler


__all__ = ["GENERIC_DETAIL", "QuietValidationRoute", "describe_errors"]
