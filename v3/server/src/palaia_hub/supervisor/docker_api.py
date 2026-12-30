"""A small client for the Docker Engine API over its unix socket (ADR-008).

Only the supervisor uses it, and only for the calls the add-on lifecycle
needs. It speaks HTTP to the daemon directly; there is no ``docker`` CLI
in the image. The API version is negotiated once: the daemon's own
version, capped at the newest one this client was written against, and
refused below the oldest one whose fields it relies on.
"""

from __future__ import annotations

import asyncio
import json
import struct
from typing import Any

import httpx

DEFAULT_SOCKET = "/var/run/docker.sock"
#: Oldest API whose fields this client uses (Docker 20.10).
MIN_API = (1, 41)
#: Newest API this client was written and tested against.
MAX_API = (1, 51)
PULL_TIMEOUT_SECONDS = 600.0


class DockerAPIError(RuntimeError):
    """The daemon refused a call, or could not be reached."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def _parse_version(text: str) -> tuple[int, int]:
    major, _, minor = text.partition(".")
    return int(major), int(minor or 0)


def socket_path_from_env(docker_host: str | None) -> str:
    """The socket path from a ``DOCKER_HOST`` value; only ``unix://`` is accepted."""
    if not docker_host:
        return DEFAULT_SOCKET
    if not docker_host.startswith("unix://"):
        raise DockerAPIError("the supervisor talks to Docker only over a unix socket (unix://).")
    return docker_host[len("unix://") :]


def demux_logs(payload: bytes) -> str:
    """Join Docker's multiplexed stdout/stderr frames (non-TTY containers)."""
    out: list[bytes] = []
    index = 0
    while index + 8 <= len(payload):
        stream_type = payload[index]
        (size,) = struct.unpack(">I", payload[index + 4 : index + 8])
        if stream_type not in (0, 1, 2):
            # Not a multiplexed stream (a TTY container): return it as is.
            return payload.decode("utf-8", "replace")
        out.append(payload[index + 8 : index + 8 + size])
        index += 8 + size
    if index < len(payload) and not out:
        return payload.decode("utf-8", "replace")
    return b"".join(out).decode("utf-8", "replace")


class DockerEngine:
    """Async Docker Engine API client bound to one unix socket."""

    def __init__(
        self,
        socket_path: str = DEFAULT_SOCKET,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 30.0,
    ) -> None:
        self._client = httpx.AsyncClient(
            transport=transport or httpx.AsyncHTTPTransport(uds=socket_path),
            base_url="http://docker",
            timeout=timeout,
        )
        self._prefix = ""

    async def aclose(self) -> None:
        await self._client.aclose()

    async def negotiate(self) -> dict[str, Any]:
        """Read the daemon's version and pick the API version to speak."""
        self._prefix = ""
        response = await self._raw("GET", "/version")
        info: dict[str, Any] = response.json()
        daemon = _parse_version(str(info.get("ApiVersion", "0.0")))
        if daemon < MIN_API:
            raise DockerAPIError(
                f"Docker API {daemon[0]}.{daemon[1]} is too old; palaia needs "
                f"{MIN_API[0]}.{MIN_API[1]} (Docker 20.10) or newer."
            )
        chosen = min(daemon, MAX_API)
        self._prefix = f"/v{chosen[0]}.{chosen[1]}"
        return info

    async def _raw(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        body: Any = None,
        timeout: float | None = None,
    ) -> httpx.Response:
        try:
            response = await self._client.request(
                method,
                f"{self._prefix}{path}",
                params=params,
                json=body,
                timeout=timeout if timeout is not None else httpx.USE_CLIENT_DEFAULT,
            )
        except httpx.HTTPError as exc:
            raise DockerAPIError(f"could not reach the Docker daemon: {exc}") from exc
        if response.status_code >= 400:
            try:
                message = str(response.json().get("message", ""))
            except (ValueError, AttributeError):
                message = response.text[:300]
            raise DockerAPIError(
                message or f"Docker answered {response.status_code}",
                status=response.status_code,
            )
        return response

    async def _maybe(self, method: str, path: str, **kwargs: Any) -> dict[str, Any] | None:
        """A call whose 404 means "not there" rather than an error."""
        try:
            response = await self._raw(method, path, **kwargs)
        except DockerAPIError as exc:
            if exc.status == 404:
                return None
            raise
        result: dict[str, Any] = response.json()
        return result

    # ------------------------------------------------------------ images

    async def remote_digest(self, image: str) -> str:
        """The registry's current digest for ``image`` (multi-arch index digest)."""
        response = await self._raw("GET", f"/distribution/{image}/json", timeout=60.0)
        digest = str(response.json().get("Descriptor", {}).get("digest", ""))
        if not digest.startswith("sha256:"):
            raise DockerAPIError(f"the registry returned no digest for {image!r}")
        return digest

    async def pull(self, image: str) -> None:
        """Pull ``image``; raise with the daemon's own message when it fails."""

        async def _run() -> None:
            try:
                async with self._client.stream(
                    "POST",
                    f"{self._prefix}/images/create",
                    params={"fromImage": image},
                    timeout=httpx.Timeout(30.0, read=None),
                ) as response:
                    if response.status_code >= 400:
                        text = (await response.aread()).decode("utf-8", "replace")
                        try:
                            message = str(json.loads(text).get("message", text))
                        except ValueError:
                            message = text
                        raise DockerAPIError(
                            f"pulling {image!r} failed: {message[:300]}",
                            status=response.status_code,
                        )
                    async for line in response.aiter_lines():
                        if not line.strip():
                            continue
                        try:
                            event = json.loads(line)
                        except ValueError:
                            continue
                        if "error" in event:
                            raise DockerAPIError(f"pulling {image!r} failed: {event['error']}")
            except httpx.HTTPError as exc:
                raise DockerAPIError(f"pulling {image!r} failed: {exc}") from exc

        try:
            await asyncio.wait_for(_run(), timeout=PULL_TIMEOUT_SECONDS)
        except TimeoutError:
            raise DockerAPIError(
                f"pulling {image!r} did not finish within {PULL_TIMEOUT_SECONDS:.0f}s"
            ) from None

    async def inspect_image(self, image: str) -> dict[str, Any] | None:
        return await self._maybe("GET", f"/images/{image}/json")

    async def list_images(self) -> list[dict[str, Any]]:
        response = await self._raw("GET", "/images/json")
        result: list[dict[str, Any]] = response.json()
        return result

    async def remove_image(self, reference: str) -> None:
        """Remove a tag, or an image by its id. Not forced: the daemon
        refuses an image that a container uses, running or not."""
        try:
            await self._raw("DELETE", f"/images/{reference}", timeout=120.0)
        except DockerAPIError as exc:
            if exc.status != 404:
                raise

    # -------------------------------------------------------- containers

    async def inspect_container(self, name: str) -> dict[str, Any] | None:
        return await self._maybe("GET", f"/containers/{name}/json")

    async def list_containers(self, *, label: str) -> list[dict[str, Any]]:
        response = await self._raw(
            "GET",
            "/containers/json",
            params={"all": "1", "filters": json.dumps({"label": [label]})},
        )
        result: list[dict[str, Any]] = response.json()
        return result

    async def used_images(self) -> set[str]:
        """The ids of the images any container on the server uses, running or
        not, palaia's or not."""
        response = await self._raw("GET", "/containers/json", params={"all": "1"})
        return {str(c.get("ImageID")) for c in response.json()}

    async def create_container(self, name: str, body: dict[str, Any]) -> str:
        response = await self._raw("POST", "/containers/create", params={"name": name}, body=body)
        return str(response.json()["Id"])

    async def start_container(self, container_id: str) -> None:
        await self._raw("POST", f"/containers/{container_id}/start")

    async def stop_container(self, container_id: str, *, seconds: int = 10) -> None:
        await self._raw(
            "POST",
            f"/containers/{container_id}/stop",
            params={"t": str(seconds)},
            timeout=seconds + 30.0,
        )

    async def remove_container(self, container_id: str) -> None:
        try:
            await self._raw("DELETE", f"/containers/{container_id}", params={"force": "1"})
        except DockerAPIError as exc:
            if exc.status != 404:
                raise

    async def wait_container(self, container_id: str, *, timeout: float) -> int:
        """Wait for a container to exit; its exit code (SPEC-704 jobs)."""
        response = await self._raw(
            "POST", f"/containers/{container_id}/wait", timeout=timeout + 30.0
        )
        return int(response.json().get("StatusCode", -1))

    async def container_output(self, container_id: str, *, stream: str) -> str:
        """One stream (``stdout`` or ``stderr``) of a finished container."""
        response = await self._raw(
            "GET",
            f"/containers/{container_id}/logs",
            params={
                "stdout": "1" if stream == "stdout" else "0",
                "stderr": "1" if stream == "stderr" else "0",
            },
        )
        return demux_logs(response.content)

    async def container_logs(self, container_id: str, *, tail: int) -> str:
        response = await self._raw(
            "GET",
            f"/containers/{container_id}/logs",
            params={"stdout": "1", "stderr": "1", "tail": str(tail)},
        )
        return demux_logs(response.content)

    async def container_stats(self, container_id: str) -> dict[str, Any] | None:
        """One reading of a container's use; ``None`` once it is gone."""
        return await self._maybe(
            "GET",
            f"/containers/{container_id}/stats",
            params={"stream": "0", "one-shot": "1"},
        )

    async def oom_events(self, *, label: str, since: int, until: int) -> list[dict[str, Any]]:
        """The times, from ``since`` to ``until`` (Unix seconds), at which the
        kernel ended a process in a container labelled ``label`` because its
        memory was used up. The daemon keeps only its latest events."""
        response = await self._raw(
            "GET",
            "/events",
            params={
                "since": str(since),
                "until": str(until),
                "filters": json.dumps({"type": ["container"], "event": ["oom"], "label": [label]}),
            },
        )
        return [json.loads(line) for line in response.text.splitlines() if line.strip()]

    # ---------------------------------------------------------- networks

    async def inspect_network(self, name: str) -> dict[str, Any] | None:
        return await self._maybe("GET", f"/networks/{name}")

    async def list_networks(self, *, label: str) -> list[dict[str, Any]]:
        response = await self._raw(
            "GET", "/networks", params={"filters": json.dumps({"label": [label]})}
        )
        result: list[dict[str, Any]] = response.json()
        return result

    async def create_network(self, body: dict[str, Any]) -> str:
        response = await self._raw("POST", "/networks/create", body=body)
        return str(response.json()["Id"])

    async def remove_network(self, name: str) -> None:
        try:
            await self._raw("DELETE", f"/networks/{name}")
        except DockerAPIError as exc:
            if exc.status != 404:
                raise

    async def connect_network(
        self, network: str, container: str, *, aliases: list[str] | None = None
    ) -> None:
        """Join ``container`` to ``network``; ``aliases`` are extra names it
        answers to on that network (``EndpointConfig.Aliases``)."""
        body: dict[str, Any] = {"Container": container}
        if aliases:
            body["EndpointConfig"] = {"Aliases": list(aliases)}
        await self._raw("POST", f"/networks/{network}/connect", body=body)

    async def disconnect_network(self, network: str, container: str) -> None:
        try:
            await self._raw(
                "POST",
                f"/networks/{network}/disconnect",
                body={"Container": container, "Force": True},
            )
        except DockerAPIError as exc:
            if exc.status != 404:
                raise

    # ----------------------------------------------------------- volumes

    async def inspect_volume(self, name: str) -> dict[str, Any] | None:
        return await self._maybe("GET", f"/volumes/{name}")

    async def create_volume(self, body: dict[str, Any]) -> None:
        await self._raw("POST", "/volumes/create", body=body)

    async def remove_volume(self, name: str) -> None:
        try:
            await self._raw("DELETE", f"/volumes/{name}")
        except DockerAPIError as exc:
            if exc.status != 404:
                raise


__all__ = [
    "DEFAULT_SOCKET",
    "DockerAPIError",
    "DockerEngine",
    "demux_logs",
    "socket_path_from_env",
]
