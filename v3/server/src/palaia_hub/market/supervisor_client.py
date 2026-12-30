"""The hub's side of the add-on supervisor (ADR-008).

The hub never touches Docker. It asks the supervisor, over the unix socket
in the volume both containers share, with the token the supervisor wrote
next to it. The token is read on every call, so a restarted supervisor
(which writes a new one) is picked up without restarting the hub.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Protocol

import httpx
from pydantic import ValidationError

from ..i18n import Text, define_messages
from ..supervisor.policy import AddonSpec, JobResult, JobSpec
from ..supervisor.service import (
    IMAGE_PULL_FAILED,
    AddonStatus,
    ContainerIdentity,
    DataVolume,
    MemoryReport,
    RouteGatewayStatus,
    SupervisorInfo,
)

DEFAULT_CONTROL_DIR = "/run/palaia-addons"
SOCKET_NAME = "supervisor.sock"
TOKEN_NAME = "token"
#: Seconds the hub waits for an add-on's health output (#1207).
HEALTH_OUTPUT_TIMEOUT = 3.0

NOT_RUNNING = (
    "the add-on supervisor is not running on this server, so container add-ons "
    "cannot be installed. Reinstall or update palaia with its current installer, "
    "which starts it."
)
BUSY = (
    "the add-on supervisor did not answer in time. It may still be working on this add-on, "
    "for example downloading it. Try again in a few minutes."
)


class SupervisorUnavailable(RuntimeError):
    """There is no supervisor to ask (no socket, no token, nothing listening)."""


class SupervisorBusy(SupervisorUnavailable):
    """The supervisor runs, but did not answer this request in time: the
    add-on it is about may have work under way, such as a download."""


class SupervisorRequestError(RuntimeError):
    """The supervisor answered, and refused. The message is its own, plain,
    or palaia's where the supervisor is too old for the request."""

    def __init__(
        self, message: str | Text, *, status: int | None = None, code: str | None = None
    ) -> None:
        super().__init__(message)
        #: Why, for a text that is shown later in another language.
        self.reason = message
        #: The HTTP status it answered with, when it answered.
        self.status = status
        #: Which failure it was, where the hub answers it in its own way
        #: (:data:`IMAGE_PULL_FAILED`).
        self.code = code


_T = define_messages(
    "supervisor_client",
    {
        "en": {
            "too_old_for_routes": (
                "the add-on supervisor on this server is too old for network routes. "
                "Update palaia with its current installer."
            ),
            "too_old_for_memory": (
                "the add-on supervisor on this server is too old for an add-on that needs more "
                "memory than others. Update palaia with its current installer."
            ),
        },
        "de": {
            "too_old_for_routes": (
                "Der Add-on-Supervisor auf diesem Server ist zu alt für Netzwerkwege. "
                "Aktualisiere palaia mit seinem aktuellen Installationsprogramm."
            ),
            "too_old_for_memory": (
                "Der Add-on-Supervisor auf diesem Server ist zu alt für ein Add-on, das mehr "
                "Speicher braucht als andere. Aktualisiere palaia mit seinem aktuellen "
                "Installationsprogramm."
            ),
        },
        "es": {
            "too_old_for_routes": (
                "el supervisor de complementos de este servidor es demasiado antiguo para las "
                "rutas de red. Actualiza palaia con su instalador actual."
            ),
            "too_old_for_memory": (
                "el supervisor de complementos de este servidor es demasiado antiguo para un "
                "complemento que necesita más memoria que otros. Actualiza palaia con su "
                "instalador actual."
            ),
        },
        "fr": {
            "too_old_for_routes": (
                "le superviseur de modules de ce serveur est trop ancien pour les routes "
                "réseau. Mets palaia à jour avec son programme d'installation actuel."
            ),
            "too_old_for_memory": (
                "le superviseur de modules de ce serveur est trop ancien pour un module qui a "
                "besoin de plus de mémoire que les autres. Mets palaia à jour avec son "
                "programme d'installation actuel."
            ),
        },
        "it": {
            "too_old_for_routes": (
                "il supervisore dei componenti aggiuntivi di questo server è troppo vecchio per "
                "i percorsi di rete. Aggiorna palaia con il suo programma di installazione "
                "attuale."
            ),
            "too_old_for_memory": (
                "il supervisore dei componenti aggiuntivi di questo server è troppo vecchio per "
                "un componente che ha bisogno di più memoria degli altri. Aggiorna palaia con "
                "il suo programma di installazione attuale."
            ),
        },
    },
)


class AddonRuntime(Protocol):
    """What the install path needs from a supervisor (a fake in tests)."""

    async def info(self) -> SupervisorInfo: ...
    async def resolve(self, image: str) -> str: ...
    async def apply(
        self, key: str, spec: AddonSpec, *, volume: str | None = None, owner: str = ""
    ) -> AddonStatus: ...
    async def status(self, key: str) -> AddonStatus: ...
    async def remove(
        self, key: str, *, keep_data: bool = False, volume: str | None = None
    ) -> None: ...
    async def stop(self, key: str) -> AddonStatus: ...
    async def start(self, key: str) -> AddonStatus: ...
    async def cut_off(self, key: str) -> AddonStatus: ...
    async def reconnect(self, key: str, container: str) -> AddonStatus: ...
    async def container(self, key: str) -> ContainerIdentity | None: ...
    async def volume(self, key: str) -> DataVolume: ...
    async def health_output(self, key: str) -> str | None: ...
    async def logs(self, key: str, *, tail: int) -> str: ...
    async def attach_hub(self) -> None: ...
    async def remove_old_images(self, key: str, *, previous: str) -> None: ...


class MemoryRuntime(Protocol):
    """What the memory watch (issue #1350) needs from a supervisor."""

    async def memory(self, *, since: int | None = None) -> MemoryReport | None: ...


class RouteGatewayRuntime(Protocol):
    """What the network route (SPEC-709) needs from a supervisor."""

    async def put_route(self, config: dict[str, Any] | None) -> RouteGatewayStatus: ...
    async def route_status(self) -> RouteGatewayStatus | None: ...


def _body(spec: AddonSpec | JobSpec) -> dict[str, Any]:
    """A spec as the supervisor takes it. ``route`` is left out when unset,
    so a supervisor from before SPEC-709 (which knows no such field) still
    takes every spec without a route; ``memory_mb`` (#1351) likewise."""
    body = spec.model_dump()
    if body.get("route") is None:
        body.pop("route", None)
    if body.get("memory_mb") is None:
        body.pop("memory_mb", None)
    return body


def control_dir_from_env(environ: dict[str, str] | None = None) -> Path:
    env = os.environ if environ is None else environ
    return Path(env.get("PALAIA_ADDONS_CONTROL_DIR", DEFAULT_CONTROL_DIR))


class SupervisorClient:
    """Talks to ``palaia supervisor`` through its control socket."""

    def __init__(
        self,
        control_dir: Path | None = None,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.control_dir = control_dir or control_dir_from_env()
        self._transport = transport
        self._timeout = timeout

    def _token(self) -> str:
        try:
            return (self.control_dir / TOKEN_NAME).read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise SupervisorUnavailable(NOT_RUNNING) from exc

    async def _call(
        self,
        method: str,
        path: str,
        *,
        body: Any = None,
        params: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> httpx.Response:
        transport = self._transport
        if transport is None:
            socket_path = self.control_dir / SOCKET_NAME
            if not socket_path.exists():
                raise SupervisorUnavailable(NOT_RUNNING)
            transport = httpx.AsyncHTTPTransport(uds=str(socket_path))
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://supervisor",
            headers={"Authorization": f"Bearer {self._token()}"},
            timeout=timeout or self._timeout,
        ) as client:
            try:
                response = await client.request(method, path, json=body, params=params)
            except httpx.ReadTimeout as exc:
                raise SupervisorBusy(BUSY) from exc
            except httpx.TransportError as exc:
                raise SupervisorUnavailable(NOT_RUNNING) from exc
        if response.status_code == 401:
            raise SupervisorUnavailable(
                "the add-on supervisor did not accept palaia's token; restart palaia."
            )
        if response.status_code >= 400:
            try:
                answer = response.json()
            except ValueError:
                answer = {}
            detail, code = answer.get("detail"), answer.get("code")
            if isinstance(detail, list):
                detail = "; ".join(str(item.get("msg", item)) for item in detail)
            raise SupervisorRequestError(
                str(detail or f"supervisor answered {response.status_code}"),
                status=response.status_code,
                code=code if isinstance(code, str) else None,
            )
        return response

    async def info(self) -> SupervisorInfo:
        return SupervisorInfo.model_validate((await self._call("GET", "/v1/info")).json())

    async def resolve(self, image: str) -> str:
        response = await self._call("POST", "/v1/resolve", body={"image": image}, timeout=90.0)
        return str(response.json()["image"])

    async def apply(
        self, key: str, spec: AddonSpec, *, volume: str | None = None, owner: str = ""
    ) -> AddonStatus:
        """Run ``spec`` on the data volume with the id ``volume`` made for the
        entry ``owner``. As parameters, not in the body: a supervisor that
        does not know them yet ignores them."""
        params = {"owner": owner} if owner else {}
        if volume is not None:
            params["volume"] = volume
        try:
            response = await self._call(
                "PUT", f"/v1/addons/{key}", body=_body(spec), params=params, timeout=900.0
            )
        except SupervisorRequestError as exc:
            if exc.status == 422 and spec.memory_mb is not None and not await self.memory():
                raise SupervisorRequestError(
                    _T.later("too_old_for_memory"), status=exc.status
                ) from exc
            raise
        return AddonStatus.model_validate(response.json())

    async def status(self, key: str) -> AddonStatus:
        return AddonStatus.model_validate((await self._call("GET", f"/v1/addons/{key}")).json())

    async def remove(self, key: str, *, keep_data: bool = False, volume: str | None = None) -> None:
        params = {"keep_data": "true" if keep_data else "false"}
        if volume is not None:
            params["volume"] = volume
        await self._call("DELETE", f"/v1/addons/{key}", params=params, timeout=120.0)

    async def stop(self, key: str) -> AddonStatus:
        """Stop the add-on's container (it stays, with its labels)."""
        response = await self._call("POST", f"/v1/addons/{key}/stop", timeout=120.0)
        return AddonStatus.model_validate(response.json())

    async def start(self, key: str) -> AddonStatus:
        """Start the add-on's stopped container again, as it is."""
        response = await self._call("POST", f"/v1/addons/{key}/start", timeout=120.0)
        return AddonStatus.model_validate(response.json())

    async def reconnect(self, key: str, container: str) -> AddonStatus:
        """Give ``container``, which :meth:`cut_off` took off the egress
        network, its way out back; refused for any other one."""
        response = await self._call(
            "POST", f"/v1/addons/{key}/reconnect", body={"container": container}, timeout=60.0
        )
        return AddonStatus.model_validate(response.json())

    async def container(self, key: str) -> ContainerIdentity | None:
        """Which container is the add-on's now; ``None`` without one, or
        when this supervisor cannot say (an older one)."""
        try:
            response = await self._call("GET", f"/v1/addons/{key}/container")
        except SupervisorRequestError as exc:
            if exc.status in (404, 405):
                return None
            raise
        found = response.json()
        return None if found is None else ContainerIdentity.model_validate(found)

    async def cut_off(self, key: str) -> AddonStatus:
        """Take the add-on's container off the egress network, running or
        not (SPEC-709): it has no direct way out until it is applied again."""
        response = await self._call("POST", f"/v1/addons/{key}/cut-off", timeout=60.0)
        return AddonStatus.model_validate(response.json())

    async def volume(self, key: str) -> DataVolume:
        """The add-on's data volume; ``exists`` is ``None`` when this
        supervisor cannot say (an older one): then nothing may delete it. Its
        ``id`` is ``None`` from a supervisor that does not know ids."""
        try:
            response = await self._call("GET", f"/v1/addons/{key}/volume")
            return DataVolume.model_validate(response.json())
        except (SupervisorRequestError, ValidationError):
            return DataVolume(exists=None)

    async def health_output(self, key: str) -> str | None:
        """What the add-on's health check printed last (issue #1204);
        ``None`` when there is nothing, or this supervisor cannot say (an
        older one).

        A short timeout (#1207): every listing of the installed add-ons asks
        for it, one add-on after another, and the answer is only a hint.
        """
        try:
            response = await self._call(
                "GET", f"/v1/addons/{key}/health", timeout=HEALTH_OUTPUT_TIMEOUT
            )
        except SupervisorRequestError:
            return None
        output = response.json().get("output")
        return output if isinstance(output, str) else None

    async def logs(self, key: str, *, tail: int) -> str:
        """The add-on's last ``tail`` lines of output (issue #1210)."""
        response = await self._call("GET", f"/v1/addons/{key}/logs", params={"tail": str(tail)})
        logs = response.json().get("logs")
        return logs if isinstance(logs, str) else ""

    async def memory(self, *, since: int | None = None) -> MemoryReport | None:
        """What each running add-on uses of its memory limit; ``None`` from a
        supervisor too old to say."""
        params = None if since is None else {"since": str(since)}
        try:
            response = await self._call("GET", "/v1/memory", params=params)
        except SupervisorRequestError as exc:
            if exc.status in (404, 405):
                return None
            raise
        return MemoryReport.model_validate(response.json())

    async def attach_hub(self) -> None:
        await self._call("POST", "/v1/hub/attach")

    async def remove_old_images(self, key: str, *, previous: str) -> None:
        """After an update of the add-on that worked: delete its images from
        before ``previous``, the one that ran until now (issue #1397). A
        supervisor too old for it leaves them."""
        try:
            await self._call(
                "POST",
                f"/v1/addons/{key}/remove-old-images",
                body={"previous": previous},
                timeout=300.0,
            )
        except SupervisorRequestError as exc:
            if exc.status not in (404, 405):
                raise

    async def put_route(self, config: dict[str, Any] | None) -> RouteGatewayStatus:
        """Run the route gateway with ``config``, or remove it with ``None``
        (SPEC-709). ``config`` carries the route's credentials: it goes to
        the supervisor and the gateway only."""
        try:
            response = await self._call("PUT", "/v1/route", body={"config": config}, timeout=900.0)
        except SupervisorRequestError as exc:
            if exc.status in (404, 405):
                raise SupervisorRequestError(
                    _T.later("too_old_for_routes"), status=exc.status
                ) from exc
            raise
        return RouteGatewayStatus.model_validate(response.json())

    async def route_status(self) -> RouteGatewayStatus | None:
        """The route gateway's state and address; ``None`` from a supervisor
        too old to run one."""
        try:
            response = await self._call("GET", "/v1/route")
        except SupervisorRequestError as exc:
            if exc.status in (404, 405):
                return None
            raise
        return RouteGatewayStatus.model_validate(response.json())

    async def remove_job_data(self, key: str) -> None:
        """Remove an agent's script-step volume (SPEC-704: the agent was deleted)."""
        await self._call("DELETE", f"/v1/jobs/{key}", timeout=120.0)

    async def stop_job(self, key: str, run: str = "") -> None:
        """Stop an agent's running script step (SPEC-704: its run ended); one
        of run ``run`` that has not started yet never starts."""
        await self._call(
            "POST", f"/v1/jobs/{key}/stop", params={"run": run} if run else None, timeout=30.0
        )

    async def run_job(self, key: str, spec: JobSpec) -> JobResult:
        """Run one agent script step in a one-shot sandboxed container (SPEC-704)."""
        response = await self._call(
            "POST",
            f"/v1/jobs/{key}",
            body=_body(spec),
            timeout=spec.timeout_seconds + 300.0,
        )
        return JobResult.model_validate(response.json())


__all__ = [
    "IMAGE_PULL_FAILED",
    "AddonRuntime",
    "MemoryRuntime",
    "RouteGatewayRuntime",
    "SupervisorClient",
    "SupervisorRequestError",
    "SupervisorUnavailable",
    "control_dir_from_env",
]
