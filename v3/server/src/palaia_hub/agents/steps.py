"""Script steps: deterministic work before the model step (SPEC-704 "One run", step 2).

A step is Python source. It never runs on the hub or the host: the add-on
supervisor runs it in a one-shot container under ADR-008's posture
(:func:`palaia_hub.supervisor.policy.job_container_create_body`) — no host
path, no privilege, memory and process ceilings, the agent's own volume,
and no network unless the step asked for internet access. Such a container
cannot reach palaia at all; its standard output is handed to the model
step as untrusted input. A step with internet access follows the hub's
network route (SPEC-709): on a route, it gets the proxy variables and an
internal network of its own whose only way out is the route gateway.

The image is pinned to a digest when the agent is saved (ADR-008 Decision
7), so a step runs exactly the image the owner saw in the agent's summary.
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
from typing import Protocol

from ..netroute.provider import DirectRoutes, RouteProvider
from ..supervisor.policy import PINNED_IMAGE_PATTERN, JobResult, JobRoute, JobSpec
from .models import AgentDefinition, ScriptStep
from .texts import T

logger = logging.getLogger("palaia_hub.agents")

#: Seconds to wait for the supervisor to confirm a stopped step.
STOP_CONFIRM_SECONDS = 30.0

#: The image a step without one runs in: the official Python image.
DEFAULT_SCRIPT_IMAGE = "python:3.13-alpine"


class JobRuntime(Protocol):
    """What script steps need from the supervisor (a fake in tests)."""

    async def resolve(self, image: str) -> str: ...

    async def run_job(self, key: str, spec: JobSpec) -> JobResult: ...

    async def remove_job_data(self, key: str) -> None: ...

    async def stop_job(self, key: str, run: str = "") -> None: ...


class StepError(RuntimeError):
    """A step could not run or failed; the message says which and why."""


def job_key(agent: str) -> str:
    """The supervisor key of an agent's jobs (and its volume)."""
    return f"agent-{agent}"


async def pin_images(steps: list[ScriptStep], runtime: JobRuntime | None) -> list[ScriptStep]:
    """``steps`` with every image pinned to a digest (default image filled in)."""
    pinned: list[ScriptStep] = []
    for step in steps:
        image = step.image or DEFAULT_SCRIPT_IMAGE
        if not PINNED_IMAGE_PATTERN.match(image):
            if runtime is None:
                raise StepError(T("no_supervisor"))
            try:
                image = await runtime.resolve(image)
            except Exception as exc:  # noqa: BLE001 - the supervisor's own words
                raise StepError(T("pin_failed", image=image, step=step.name, error=exc)) from exc
        pinned.append(step.model_copy(update={"image": image}))
    return pinned


async def run_steps(
    agent: AgentDefinition,
    runtime: JobRuntime | None,
    *,
    deadline: float | None = None,
    run: str = "",
    routes: RouteProvider | None = None,
) -> list[tuple[str, str]]:
    """Run ``agent``'s steps in order; ``[(step name, its output)]``.

    ``deadline`` (``time.monotonic()``) is when the run's time is up: a
    step gets no more than what is left of it, and the supervisor stops the
    container then. A run stopped while a step runs (its time is up, the
    hub stops, the agent is deleted) stops that step's container before it
    ends, so nothing of the run keeps working after it was journaled.
    ``run`` names the run to the supervisor: a stop for it also cancels a
    step whose image is still being fetched. ``routes`` puts a step with
    internet access on the hub's network route (SPEC-709); without it,
    every step is direct.

    Raises:
        StepError: a step could not start, timed out or exited non-zero.
    """
    if not agent.steps:
        return []
    if runtime is None:
        raise StepError(
            "this agent has script steps, but this palaia has no add-on supervisor to run them in."
        )
    outputs: list[tuple[str, str]] = []
    key = job_key(agent.name)
    routes = routes or DirectRoutes()
    for step in agent.steps:
        seconds = step.timeout_seconds
        if deadline is not None:
            left = math.floor(deadline - time.monotonic())
            if left < 1:
                raise StepError(
                    f"script step {step.name!r} did not start: the run's time "
                    f"({agent.limits.max_run_seconds}s) was used up."
                )
            seconds = min(seconds, left)
        try:
            route_env = await routes.job_route_env() if step.network else None
            spec = JobSpec(
                image=step.image or "",
                script=step.script,
                network=step.network,
                timeout_seconds=seconds,
                run=run,
                route=None if route_env is None else JobRoute(env=route_env),
            )
        except Exception as exc:  # noqa: BLE001 - the route's own plain words
            raise StepError(f"script step {step.name!r} could not run: {exc}") from exc
        try:
            result = await runtime.run_job(key, spec)
        except asyncio.CancelledError:
            await _stop(runtime, key, run)
            raise
        except Exception as exc:  # noqa: BLE001 - unavailable, refused: said plainly
            raise StepError(f"script step {step.name!r} could not run: {exc}") from exc
        if result.timed_out:
            raise StepError(
                f"script step {step.name!r} ran longer than {seconds}s and was stopped."
            )
        if result.exit_code != 0:
            tail = (result.errors or result.output).strip()[-500:]
            raise StepError(
                f"script step {step.name!r} failed (exit code {result.exit_code}): {tail}"
            )
        outputs.append((step.name, result.output))
    return outputs


async def _stop(runtime: JobRuntime, key: str, run: str) -> None:
    """Stop ``key``'s running step and wait for the supervisor to confirm it,
    even while the run itself is being cancelled."""
    stop = asyncio.ensure_future(runtime.stop_job(key, run))
    try:
        await asyncio.wait_for(asyncio.shield(stop), STOP_CONFIRM_SECONDS)
    except (TimeoutError, asyncio.CancelledError):
        logger.warning("agents: the supervisor did not confirm stopping %s in time", key)
    except Exception:  # noqa: BLE001 - the run still ends; said in the log
        logger.exception("agents: could not stop the script step of %s", key)
    finally:
        if not stop.done():
            stop.add_done_callback(lambda task: task.cancelled() or task.exception())


__all__ = [
    "DEFAULT_SCRIPT_IMAGE",
    "JobRuntime",
    "StepError",
    "job_key",
    "pin_images",
    "run_steps",
]
