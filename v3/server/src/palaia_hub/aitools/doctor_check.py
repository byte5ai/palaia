"""The doctor's look at model access (SPEC-701).

When the model choice is an AI tool on the palaia server, every curation
session goes through the host helper. A helper that is missing or not
answering, or a chosen tool that is no longer signed in or no longer passes
its restriction check, means the curator cannot run — so ``palaia doctor``
says so and names the fix. Nothing is checked while another model (or none)
is chosen.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from ..doctor.context import DoctorContext
from ..doctor.framework import Finding
from ..netroute.provider import ConfiguredRoutes
from .client import (
    HelperClient,
    HelperError,
    HelperProtocolError,
    HelperUnavailable,
    describe_failure,
)

#: The tool names as the dashboard shows them.
_LABELS = {"claude": "Claude Code", "codex": "Codex", "agy": "Antigravity", "grok": "Grok Build"}


class ModelAccessCheck:
    """Can the chosen model actually be reached?"""

    id = "model"
    title = "Model access"

    def __init__(self, client_factory: Callable[[], HelperClient] | None = None) -> None:
        self._client_factory = client_factory

    async def run(self, context: DoctorContext) -> Sequence[Finding]:
        model = context.config.model
        if model.choice != "tool" or model.tool is None:
            return []
        label = _LABELS.get(model.tool, model.tool)
        # The Raspberry Pi appliance has no installer: its own update (or a
        # restart) brings the helper back in step (issue #1237).
        pi = context.config.deployment == "pi"
        # SPEC-709: this command cannot use a network route; a tool on one is
        # not started from here (never directly instead).
        client = (
            self._client_factory()
            if self._client_factory is not None
            else HelperClient.from_env(routes=ConfiguredRoutes(context.config.network))
        )
        reason = client.unavailable_reason()
        if reason is not None:
            return [
                Finding(
                    code="ai-tools-helper-missing",
                    severity="error",
                    detail=(
                        f"the curator is set to use {label} on this server, but this palaia "
                        "has no AI tools helper to start it, so no curation session can run."
                    ),
                    fix=(
                        "Restart the Raspberry Pi; if the helper stays missing, update palaia "
                        "in Settings › Updates, which installs it again. Or choose an API key "
                        "in Settings › Model."
                        if pi
                        else "Reinstall palaia with its installer (get-palaia.sh) and allow the "
                        "AI tools helper, or choose an API key in Settings › Model."
                    ),
                    subject="model.tool",
                )
            ]
        try:
            result = await client.detect(refresh=False)
        except HelperUnavailable as exc:
            return [
                Finding(
                    code="ai-tools-helper-unreachable",
                    severity="error",
                    detail=(
                        f"the curator is set to use {label} on this server, but the AI tools "
                        f"helper does not answer: {exc}"
                    ),
                    fix=(
                        "Restart the Raspberry Pi, or on it run `sudo systemctl restart "
                        "palaia-tools.socket`."
                        if pi
                        else "On the server, run `sudo systemctl restart palaia-tools.socket`; "
                        "if that does not help, reinstall palaia with its installer."
                    ),
                    subject="model.tool",
                )
            ]
        except (HelperError, HelperProtocolError) as exc:
            failure = describe_failure(exc)
            return [
                Finding(
                    code="ai-tools-helper-error",
                    severity="error",
                    detail=(
                        f"the curator is set to use {label} on this server, but the AI tools "
                        f"helper could not report on it: {failure.detail}"
                    ),
                    fix=(
                        "Run `palaia doctor` again in a moment. If it stays, update palaia in "
                        "Settings › Updates; the update brings its helper to the same version."
                        if pi
                        else "Run `palaia doctor` again in a moment. If it stays, update palaia "
                        "with its installer so palaia and its helper are the same version."
                    ),
                    subject="model.tool",
                )
            ]
        row = result.tool(model.tool)
        if row is not None and row.found and row.route_error is not None:
            return [
                Finding(
                    code="ai-tool-on-network-route",
                    severity="info",
                    detail=(
                        f"the curator uses {label} on its network route, which only palaia's "
                        "running server can use, so this check does not start it."
                    ),
                    fix="Settings › Network route shows whether the route works for it.",
                    subject="model.tool",
                )
            ]
        if row is None or not row.found or not row.signed_in or row.confinement == "failed":
            if row is None or not row.found:
                state = "is no longer installed"
            elif row.signed_in is None:
                state = "is installed, but palaia could not check its sign-in just now"
            elif not row.signed_in:
                state = "is no longer signed in"
            else:
                state = "can no longer be confined"
            return [
                Finding(
                    code="ai-tool-not-ready",
                    severity="error",
                    detail=(
                        f"the curator is set to use {label}, which {state} on this server, so "
                        "no curation session can run."
                    ),
                    fix=f"Open Settings › AI tools and fix {label}, or choose another model.",
                    subject="model.tool",
                )
            ]
        return []


__all__ = ["ModelAccessCheck"]
