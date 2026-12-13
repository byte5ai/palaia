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

#: Said when nothing more specific can be said without quoting the caller.
GENERIC_DETAIL = "The request does not have the form palaia expects. Nothing was changed."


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
            sentence = "The request body is not valid JSON."
        elif kind == "extra_forbidden":
            sentence = "The request has a field palaia does not know."
        elif field is None:
            sentence = GENERIC_DETAIL
        elif kind == "missing":
            sentence = f"'{field}' is missing."
        else:
            sentence = f"'{field}' does not have the expected form."
        if sentence not in sentences:
            sentences.append(sentence)
    return " ".join(sentences) or GENERIC_DETAIL


class QuietValidationRoute(APIRoute):
    """An ``APIRoute`` whose 422 names the problem, never the input (module docstring)."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()
        declared = _declared_fields(self)

        async def quiet_handler(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as exc:
                return JSONResponse(
                    {"detail": describe_errors(exc.errors(), declared)},
                    status_code=422,
                    headers={"cache-control": "no-store"},
                )

        return quiet_handler


__all__ = ["GENERIC_DETAIL", "QuietValidationRoute", "describe_errors"]
