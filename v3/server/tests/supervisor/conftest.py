"""A fake Docker Engine API for the supervisor tests.

It answers the endpoints :class:`~palaia_hub.supervisor.docker_api.DockerEngine`
calls with the shapes the real daemon returns (Docker Engine API 1.51),
keeps containers, networks and volumes in memory, and records every
``containers/create`` body so tests can check the posture actually sent.
"""

from __future__ import annotations

import itertools
import json
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import unquote

import httpx
import pytest

from palaia_hub.supervisor.docker_api import DockerEngine
from palaia_hub.supervisor.policy import JOB_LABEL


def _frame(stream: int, data: bytes) -> bytes:
    """One frame of Docker's multiplexed log stream."""
    return bytes([stream, 0, 0, 0]) + len(data).to_bytes(4, "big") + data if data else b""


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@dataclass
class FakeDocker:
    api_version: str = "1.51"
    images: set[str] = field(default_factory=set)
    remote_digests: dict[str, str] = field(default_factory=dict)
    containers: dict[str, dict[str, Any]] = field(default_factory=dict)
    networks: dict[str, dict[str, Any]] = field(default_factory=dict)
    volumes: dict[str, dict[str, Any]] = field(default_factory=dict)
    created: list[dict[str, Any]] = field(default_factory=list)
    pulls: list[str] = field(default_factory=list)
    #: ``/images/json``; an image listed here is found by its names too.
    stored: list[dict[str, Any]] = field(default_factory=list)
    pull_error: str | None = None
    calls: list[str] = field(default_factory=list)
    #: SPEC-704 jobs: what a started job container "prints" and exits with.
    job_stdout: str = "job output\n"
    job_stderr: str = ""
    job_exit_code: int = 0
    #: What ``/containers/{id}/stats`` says, by the container's name.
    stats: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: ``(Unix seconds, container name)`` of the kernel's out-of-memory kills.
    ooms: list[tuple[int, str]] = field(default_factory=list)
    _ids: itertools.count[int] = field(default_factory=lambda: itertools.count(1))
    _starts: itertools.count[int] = field(default_factory=lambda: itertools.count(1))

    def add_hub(self, *, mode: str) -> None:
        self.containers["palaia"] = {
            "Id": "hub-id",
            "Name": "/palaia",
            "Config": {"Labels": {}, "Image": "ghcr.io/byte5ai/palaia:stable"},
            "HostConfig": {"NetworkMode": mode},
            "State": {"Status": "running", "Running": True},
            "NetworkSettings": {"Networks": {} if mode == "host" else {"bridge": {}}},
        }

    def image_id(self, reference: str) -> str:
        digest = reference.partition("@")[2]
        for image in self.stored:
            if any(d.endswith(f"@{digest}") for d in image["RepoDigests"]):
                return str(image["Id"])
        return reference

    def _find_container(self, ref: str) -> dict[str, Any] | None:
        for name, item in self.containers.items():
            if ref in (name, item["Id"]):
                return item
        return None

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = unquote(request.url.path)
        method = request.method
        self.calls.append(f"{method} {path}")
        if path == "/version":
            return httpx.Response(200, json={"Version": "29.1.0", "ApiVersion": self.api_version})
        _, _, path = path.partition("/v")
        path = "/" + path.partition("/")[2]
        body = json.loads(request.content) if request.content else None
        params = request.url.params

        if path.startswith("/distribution/") and path.endswith("/json"):
            image = path[len("/distribution/") : -len("/json")]
            if image not in self.remote_digests:
                return httpx.Response(404, json={"message": f"{image}: not found"})
            return httpx.Response(200, json={"Descriptor": {"digest": self.remote_digests[image]}})
        if path == "/images/create" and method == "POST":
            image = params["fromImage"]
            self.pulls.append(image)
            if self.pull_error:
                return httpx.Response(200, text=json.dumps({"error": self.pull_error}) + "\n")
            self.images.add(image)
            return httpx.Response(200, text=json.dumps({"status": "Downloaded"}) + "\n")
        if path == "/images/json":
            return httpx.Response(200, json=self.stored)
        if path.startswith("/images/") and method == "DELETE":
            ref = path[len("/images/") :]
            for image in self.stored:
                if ref == image["Id"] or ref in image["RepoTags"]:
                    # As Docker without `force`: a tag goes alone while there
                    # are others, an image with several tags stays.
                    if len(image["RepoTags"]) > 1 and ref == image["Id"]:
                        return httpx.Response(409, json={"message": "must be forced"})
                    if len(image["RepoTags"]) > 1:
                        image["RepoTags"].remove(ref)
                    else:
                        self.stored.remove(image)
                    return httpx.Response(200, json=[])
            return httpx.Response(404, json={"message": "No such image"})
        if path.startswith("/images/") and path.endswith("/json"):
            for stored in self.stored:
                digest = path[len("/images/") : -len("/json")].partition("@")[2]
                if any(d.endswith(f"@{digest}") for d in stored["RepoDigests"]):
                    return httpx.Response(200, json=stored)
            image = path[len("/images/") : -len("/json")]
            if image in self.images:
                return httpx.Response(200, json={"Id": "sha256:img"})
            return httpx.Response(404, json={"message": "No such image"})

        if path == "/containers/json" and "filters" not in params:
            return httpx.Response(
                200,
                json=[{"Id": c["Id"], "ImageID": c.get("Image")} for c in self.containers.values()],
            )
        if path == "/containers/json":
            label = json.loads(params["filters"])["label"][0]
            k, _, v = label.partition("=")
            found = [
                {
                    "Id": c["Id"],
                    "Labels": c["Config"]["Labels"],
                    "State": c["State"]["Status"],
                    # Docker lists a container's networks whether or not
                    # it runs.
                    "NetworkSettings": {"Networks": dict(c["NetworkSettings"]["Networks"])},
                }
                for c in self.containers.values()
                if c["Config"]["Labels"].get(k) == v
            ]
            return httpx.Response(200, json=found)
        if path == "/events":
            wanted = json.loads(params["filters"])
            assert wanted["type"] == ["container"] and wanted["event"] == ["oom"]
            k, _, v = wanted["label"][0].partition("=")
            lines = []
            for at, name in self.ooms:
                labels = self.containers[name]["Config"]["Labels"]
                if int(params["since"]) <= at <= int(params["until"]) and labels.get(k) == v:
                    lines.append(
                        json.dumps(
                            {
                                "Type": "container",
                                "Action": "oom",
                                "Actor": {"ID": self.containers[name]["Id"], "Attributes": labels},
                                "time": at,
                            }
                        )
                    )
            return httpx.Response(200, text="".join(f"{line}\n" for line in lines))
        if path == "/containers/create":
            assert body is not None
            name = params["name"]
            if name in self.containers:
                return httpx.Response(409, json={"message": "Conflict. The name is in use"})
            self.created.append(body)
            cid = f"c{next(self._ids)}"
            network = body["HostConfig"]["NetworkMode"]
            self.containers[name] = {
                "Id": cid,
                "Name": f"/{name}",
                # Like Docker: the image the container runs, by id.
                "Image": self.image_id(body["Image"]),
                "Config": {
                    "Labels": dict(body["Labels"]),
                    "Image": body["Image"],
                    "Env": list(body.get("Env", [])),
                    "ExposedPorts": body.get("ExposedPorts", {}),
                },
                "HostConfig": body["HostConfig"],
                "State": {"Status": "created", "Running": False},
                "NetworkSettings": {"Networks": {network: {"IPAddress": ""}}},
            }
            return httpx.Response(201, json={"Id": cid})
        if path.startswith("/containers/"):
            rest = path[len("/containers/") :]
            ref, _, action = rest.partition("/")
            item = self._find_container(ref)
            if item is None:
                return httpx.Response(404, json={"message": f"No such container: {ref}"})
            if method == "GET" and action == "json":
                return httpx.Response(200, json=item)
            if method == "GET" and action == "stats":
                assert params["stream"] == "0"
                return httpx.Response(200, json=self.stats.get(item["Name"].lstrip("/"), {}))
            if action == "start":
                missing = [
                    net
                    for net in item["NetworkSettings"]["Networks"]
                    if net not in self.networks and net not in {"host", "bridge", "none"}
                ]
                if missing:
                    return httpx.Response(404, json={"message": f"network {missing[0]} not found"})
                item["State"] = {
                    "Status": "running",
                    "Running": True,
                    "StartedAt": f"2026-12-24T00:00:{next(self._starts):02}Z",
                }
                for index, net in enumerate(item["NetworkSettings"]["Networks"].values()):
                    net["IPAddress"] = f"172.30.{index}.2"
                return httpx.Response(204)
            if action == "stop":
                item["State"] = {
                    **item["State"],
                    "Status": "exited",
                    "Running": False,
                    "ExitCode": 0,
                }
                return httpx.Response(204)
            if action == "wait":
                item["State"] = {
                    **item["State"],
                    "Status": "exited",
                    "Running": False,
                    "ExitCode": 0,
                }
                return httpx.Response(200, json={"StatusCode": self.job_exit_code})
            if action == "logs":
                if JOB_LABEL in item["Config"]["Labels"]:
                    text = self.job_stdout if params.get("stdout") == "1" else self.job_stderr
                    return httpx.Response(200, content=_frame(1, text.encode()))
                payload = b"\x01\x00\x00\x00\x00\x00\x00\x06hello\n"
                return httpx.Response(200, content=payload)
            if method == "DELETE" and action == "":
                name = item["Name"].lstrip("/")
                del self.containers[name]
                return httpx.Response(204)

        if path == "/networks" and method == "GET":
            label = json.loads(params["filters"])["label"][0]
            k, _, v = label.partition("=")
            return httpx.Response(
                200,
                json=[n for n in self.networks.values() if n["Labels"].get(k) == v],
            )
        if path == "/networks/create":
            assert body is not None
            self.networks[body["Name"]] = {
                "Id": f"n-{body['Name']}",
                "Name": body["Name"],
                "Internal": body.get("Internal", False),
                "Labels": body.get("Labels", {}),
                "Options": body.get("Options", {}),
                "IPAM": {
                    "Config": [
                        {
                            "Subnet": f"10.9.{len(self.networks)}.0/24",
                            "Gateway": f"10.9.{len(self.networks)}.1",
                        }
                    ]
                },
            }
            return httpx.Response(201, json={"Id": f"n-{body['Name']}"})
        if path.startswith("/networks/"):
            name, _, action = path[len("/networks/") :].partition("/")
            net = self.networks.get(name)
            if net is None:
                return httpx.Response(404, json={"message": "network not found"})
            # Like Docker: the running containers attached, keyed by id. A
            # stopped one is left out, and does not keep the network from
            # being removed (it then fails to start).
            attached = {
                c["Id"]: {"Name": c["Name"].lstrip("/")}
                for c in self.containers.values()
                if name in c["NetworkSettings"]["Networks"] and c["State"].get("Running")
            }
            if method == "GET" and action == "":
                return httpx.Response(200, json={**net, "Containers": attached})
            if method == "DELETE":
                if attached:
                    return httpx.Response(
                        403, json={"message": f"network {name} has active endpoints"}
                    )
                del self.networks[name]
                return httpx.Response(204)
            assert body is not None
            item = self._find_container(body["Container"])
            assert item is not None
            if action == "connect":
                aliases = (body.get("EndpointConfig") or {}).get("Aliases") or []
                item["NetworkSettings"]["Networks"][name] = {
                    "IPAddress": "172.31.0.9",
                    "Aliases": aliases,
                }
                return httpx.Response(200)
            if action == "disconnect":
                # Docker 29 refuses to disconnect what is not connected (seen
                # with a host-network hub, which is never joined).
                if name not in item["NetworkSettings"]["Networks"]:
                    return httpx.Response(
                        403,
                        json={"message": f"container {item['Id']} is not connected to {name}"},
                    )
                item["NetworkSettings"]["Networks"].pop(name)
                return httpx.Response(200)

        if path == "/volumes/create":
            assert body is not None
            self.volumes[body["Name"]] = {"Name": body["Name"], "Labels": body.get("Labels", {})}
            return httpx.Response(201, json=self.volumes[body["Name"]])
        if path.startswith("/volumes/"):
            name = path[len("/volumes/") :]
            if name not in self.volumes:
                return httpx.Response(404, json={"message": "no such volume"})
            if method == "DELETE":
                del self.volumes[name]
                return httpx.Response(204)
            return httpx.Response(200, json=self.volumes[name])
        return httpx.Response(500, json={"message": f"fake docker: unhandled {method} {path}"})


@pytest.fixture
def fake_docker() -> FakeDocker:
    return FakeDocker()


@pytest.fixture
async def engine(fake_docker: FakeDocker) -> Any:
    client = DockerEngine(transport=httpx.MockTransport(fake_docker.handler))
    await client.negotiate()
    yield client
    await client.aclose()
