"""Shared helpers for the agent rules tests (SPEC-710)."""

from __future__ import annotations

from pathlib import Path

from palaia_hub.agent_rules.service import AgentRulesService, ProjectInput, RuleInput

OWNER = "owner"


def make_service(tmp_path: Path, **kw: object) -> AgentRulesService:
    return AgentRulesService(tmp_path / "agent_rules.json", **kw)  # type: ignore[arg-type]


def add_project(
    svc: AgentRulesService,
    project_id: str = "web",
    *,
    remotes: tuple[str, ...] = ("github.com/acme/web",),
    paths: tuple[str, ...] = (),
) -> None:
    svc.create_project(
        project_id, ProjectInput(name=project_id.title(), remotes=remotes, paths=paths), by=OWNER
    )


def rule(svc: AgentRulesService, text: str, **kw: object) -> str:
    return svc.create_rule(RuleInput(text=text, **kw), by=OWNER).id  # type: ignore[arg-type]
