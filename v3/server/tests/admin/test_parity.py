"""SPEC-703 principle 1: everything the dashboard can change, an admin tool
can change.

Read from the fully built app (``build_production_app`` with the OAuth server,
so every router a real hub mounts is there): each mutating route (POST, PUT,
PATCH, DELETE) is either named by an admin tool or sits on
:data:`palaia_hub.admin.catalog.ROUTE_EXCEPTIONS` with its reason. A new route
with neither turns this red.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute

from palaia_hub.admin import ROUTE_EXCEPTIONS, AdminToolkit
from palaia_hub.admin.invoker import walk_routes
from palaia_hub.admin.settings import mode_settings, update_settings
from palaia_hub.modes.api import ModeChangeRequest
from palaia_hub.serve import ProductionApp
from palaia_hub.update_api import UpdateChannelIn

pytestmark = pytest.mark.anyio

MUTATING = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def mutating_routes(app: FastAPI) -> set[tuple[str, str]]:
    return {
        (method, route.path)
        for route in walk_routes(app.routes)
        for method in (route.methods or set()) & MUTATING
    }


def tool_routes(toolkit: AdminToolkit) -> dict[tuple[str, str], list[str]]:
    covered: dict[tuple[str, str], list[str]] = {}
    for spec in toolkit.specs.values():
        for ref in spec.routes:
            covered.setdefault((ref.method, ref.path), []).append(spec.name)
    return covered


def uncovered(app: FastAPI, toolkit: AdminToolkit) -> set[tuple[str, str]]:
    return mutating_routes(app) - set(tool_routes(toolkit)) - set(ROUTE_EXCEPTIONS)


def _toolkit(production: ProductionApp) -> AdminToolkit:
    assert production.admin_toolkit is not None
    return production.admin_toolkit


async def test_every_mutating_route_has_a_tool_or_a_reasoned_exception(
    production_oauth: ProductionApp,
) -> None:
    missing = uncovered(production_oauth.app, _toolkit(production_oauth))
    assert not missing, (
        "These dashboard routes change something, but no admin tool stands for them "
        "and they are not on ROUTE_EXCEPTIONS (palaia_hub/admin/catalog.py): "
        + ", ".join(f"{m} {p}" for m, p in sorted(missing))
    )


async def test_a_new_route_without_a_tool_turns_the_check_red(
    production_oauth: ProductionApp,
) -> None:
    app = production_oauth.app

    @app.post("/api/new-thing")
    async def new_thing() -> dict[str, bool]:
        return {"ok": True}

    assert uncovered(app, _toolkit(production_oauth)) == {("POST", "/api/new-thing")}


async def test_exceptions_are_real_routes_with_reasons_and_no_tool(
    production_oauth: ProductionApp,
) -> None:
    routes = mutating_routes(production_oauth.app)
    covered = tool_routes(_toolkit(production_oauth))
    for (method, path), reason in ROUTE_EXCEPTIONS.items():
        assert (method, path) in routes, f"stale exception {method} {path}"
        assert (method, path) not in covered, f"{method} {path} has a tool and an exception"
        assert len(reason.split()) >= 5, f"{method} {path} needs a real reason"


async def test_every_route_a_tool_names_is_mounted(production_oauth: ProductionApp) -> None:
    toolkit = _toolkit(production_oauth)
    for (method, path), names in tool_routes(toolkit).items():
        assert toolkit.invoker.mounts(method, path), f"{names} name {method} {path}, not mounted"


async def test_tool_arguments_use_the_routes_own_request_models(
    production_oauth: ProductionApp,
) -> None:
    routes = {
        (method, route.path): route
        for route in walk_routes(production_oauth.app.routes)
        if isinstance(route, APIRoute)
        for method in route.methods
    }
    checked = 0
    for spec in _toolkit(production_oauth).specs.values():
        for ref, model in spec.body_models:
            route = routes[(ref.method, ref.path)]
            bodies = route.dependant.body_params
            assert len(bodies) == 1, f"{spec.name}: {ref} takes no single JSON body"
            assert bodies[0].field_info.annotation is model, (
                f"{spec.name} builds its arguments from {model.__name__}, but "
                f"{ref.method} {ref.path} takes {bodies[0].field_info.annotation}"
            )
            fields = set(spec.parameters["properties"])
            assert set(model.model_fields) - {"consent_token"} <= fields, spec.name
            checked += 1
    assert checked >= 30


async def test_every_tool_with_a_json_body_route_declares_its_model(
    production_oauth: ProductionApp,
) -> None:
    """A tool standing for a route that takes a JSON body says which model it
    fills — or the parity of its arguments with the dashboard is unchecked."""
    toolkit = _toolkit(production_oauth)
    declared = {
        (ref.method, ref.path) for spec in toolkit.specs.values() for ref, _ in spec.body_models
    }
    # Routes whose body the tool fills itself, not from its arguments.
    composed = {
        # The close confirmation is the vault key the tool already takes.
        ("POST", "/api/vaults/{vault_key}/close"),
        # The consent token the tool fetches itself, after the plan check.
        ("POST", "/api/market/installed/{upstream_key}/update"),
        # palaia_settings_set: one setting per call, checked by the tests below.
        ("POST", "/api/mode"),
        ("PUT", "/api/update/channel"),
        ("PUT", "/api/timezone"),
        # palaia_settings_set: the network route, one setting per call (SPEC-709).
        ("PUT", "/api/network"),
        # palaia_memory_import: the job's size is the decoded zip's (issue #782).
        ("POST", "/api/vaults/{vault_key}/import/jobs"),
    }
    for route in walk_routes(production_oauth.app.routes):
        if not isinstance(route, APIRoute) or not route.dependant.body_params:
            continue
        for method in route.methods & MUTATING:
            key = (method, route.path)
            if key in ROUTE_EXCEPTIONS or key in composed:
                continue
            assert key in declared, f"{method} {route.path}: tool declares no body model"


async def test_every_field_of_the_mode_route_is_a_setting(production_oauth: ProductionApp) -> None:
    """``palaia_settings_set`` writes ``POST /api/mode`` one field at a time:
    a field added to that route must become a setting, or the dashboard could
    change something the admin tools cannot."""
    route = next(
        r
        for r in walk_routes(production_oauth.app.routes)
        if isinstance(r, APIRoute) and r.path == "/api/mode" and "POST" in r.methods
    )
    assert route.dependant.body_params[0].field_info.annotation is ModeChangeRequest
    settings = mode_settings()
    assert {s.key for s in settings} == set(ModeChangeRequest.model_fields)
    for setting in settings:
        field = ModeChangeRequest.model_fields[setting.key]
        for value in setting.choices:
            ModeChangeRequest.model_validate({setting.key: value})
        assert field.default is None, setting.key


async def test_every_field_of_the_update_channel_route_is_a_setting(
    production_oauth: ProductionApp,
) -> None:
    route = next(
        r
        for r in walk_routes(production_oauth.app.routes)
        if isinstance(r, APIRoute) and r.path == "/api/update/channel" and "PUT" in r.methods
    )
    assert route.dependant.body_params[0].field_info.annotation is UpdateChannelIn
    settings = update_settings()
    assert {s.key for s in settings} == set(UpdateChannelIn.model_fields)
    for setting in settings:
        for value in setting.choices:
            UpdateChannelIn.model_validate({setting.key: value})
