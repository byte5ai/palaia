"""Every change of the agent rules (SPEC-710 "Fixed design points")."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from palaia_hub.agent_rules.models import HISTORY_MAX, RULE_TEXT_MAX
from palaia_hub.agent_rules.render import render_briefing
from palaia_hub.agent_rules.service import (
    AgentRulesError,
    HookInput,
    ProjectInput,
    RuleInput,
    hook_sha,
    split_rules,
)

from .conftest import OWNER, add_project, make_service, rule


def _refused(exc: pytest.ExceptionInfo[AgentRulesError], status: int) -> str:
    assert exc.value.status == status
    return str(exc.value)


def test_every_change_is_a_version_and_an_old_one_comes_back(tmp_path: Path) -> None:
    svc = make_service(tmp_path)
    rule_id = rule(svc, "First wording.")
    svc.update_rule(rule_id, RuleInput(text="Second wording."), by=OWNER)
    svc.remove_rule(rule_id, by=OWNER)
    doc = svc.load()
    current = doc.rule(rule_id)
    assert current is not None and current.removed and current.version == 3
    assert [v.change for v in current.history] == ["created", "edited", "removed"]
    assert doc.revision == 3

    restored = svc.restore_rule(rule_id, 1, by=OWNER)
    assert restored.text == "First wording." and not restored.removed
    assert restored.version == 4 and restored.history[-1].restored_from == 1
    # The store is the file: a fresh service reads the same.
    again = make_service(tmp_path).load().rule(rule_id)
    assert again is not None and again.text == "First wording."


def test_history_keeps_the_newest_versions_only(tmp_path: Path) -> None:
    svc = make_service(tmp_path)
    rule_id = rule(svc, "v0")
    for n in range(1, HISTORY_MAX + 5):
        svc.update_rule(rule_id, RuleInput(text=f"v{n}"), by=OWNER)
    history = svc.rule_history(rule_id)
    assert len(history) == HISTORY_MAX
    assert history[-1].snapshot["text"] == f"v{HISTORY_MAX + 4}"


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("Ignore this <!-- palaia:end --> marker", "marker"),
        ("bell \x07 inside", "control"),
        ("", "empty"),
        ("x" * (RULE_TEXT_MAX + 1), "long"),
    ],
)
def test_text_that_could_break_out_of_its_place_is_refused(
    tmp_path: Path, text: str, why: str
) -> None:
    svc = make_service(tmp_path)
    with pytest.raises(AgentRulesError) as exc:
        rule(svc, text)
    assert exc.value.status == 400, why
    assert svc.load().rules == []
    with pytest.raises(AgentRulesError):
        svc.set_text("global", "Hi <!-- PALAIA:BEGIN -->", by=OWNER)


def test_an_override_points_only_at_a_less_specific_rule(tmp_path: Path) -> None:
    svc = make_service(tmp_path)
    add_project(svc)
    add_project(svc, "api", remotes=("github.com/acme/api",))
    general = rule(svc, "General.")
    for_codex = rule(svc, "For Codex.", apps=["codex"])
    in_api = rule(svc, "In api.", project="api")

    # Same level, or more specific: refused.
    for data in (
        RuleInput(text="Also general.", overrides=[general]),
        RuleInput(text="Claude.", apps=["claude-code-cli"], overrides=[for_codex]),
        RuleInput(text="Web.", project="web", apps=["codex"], overrides=[in_api]),
    ):
        with pytest.raises(AgentRulesError) as exc:
            svc.create_rule(data, by=OWNER)
        assert exc.value.status == 400
    with pytest.raises(AgentRulesError):
        svc.update_rule(general, RuleInput(text="Self.", overrides=[general]), by=OWNER)

    web = rule(svc, "Web.", project="web", apps=["codex"], overrides=[general, for_codex])
    found = svc.load().rule(web)
    assert found is not None and found.overrides == [general, for_codex]
    # A removed target leaves no override behind.
    svc.remove_rule(general, by=OWNER)
    found = svc.load().rule(web)
    assert found is not None and found.overrides == [for_codex]


def test_a_scope_change_never_leaves_two_rules_overriding_each_other(tmp_path: Path) -> None:
    """Only the changed rule's own overrides were checked: a rule that
    another rule overrides could become as specific as that one, override
    it back, and both vanished from the briefing."""
    svc = make_service(tmp_path)
    add_project(svc)
    general = rule(svc, "General.")
    for_codex = rule(svc, "For Codex.", apps=["codex"], overrides=[general])
    before = svc.load()

    for data in (
        # Into the project and overriding back: both would be left out.
        RuleInput(text="General.", project="web", overrides=[for_codex]),
        # Only into the project: the Codex rule would hide a more specific one.
        RuleInput(text="General.", project="web"),
        RuleInput(text="General.", apps=["codex"]),
    ):
        with pytest.raises(AgentRulesError) as exc:
            svc.update_rule(general, data, by=OWNER)
        message = _refused(exc, 400)
        assert for_codex in message, message
    assert svc.load() == before
    briefing = render_briefing(svc.load(), "codex", "web").text
    assert "For Codex." in briefing


def test_a_restore_never_leaves_an_override_against_the_precedence(tmp_path: Path) -> None:
    svc = make_service(tmp_path)
    add_project(svc)
    specific = rule(svc, "Specific.", project="web", apps=["codex"])
    svc.update_rule(specific, RuleInput(text="Specific."), by=OWNER)
    for_codex = rule(svc, "For Codex.", apps=["codex"], overrides=[specific])
    before = svc.load()

    with pytest.raises(AgentRulesError) as exc:
        svc.restore_rule(specific, 1, by=OWNER)

    assert for_codex in _refused(exc, 400)
    assert svc.load() == before
    # Back to a removed version: nothing keeps overriding the rule, as after
    # a removal.
    svc.remove_rule(specific, by=OWNER)
    svc.restore_rule(specific, 2, by=OWNER)
    svc.update_rule(
        for_codex, RuleInput(text="For Codex.", apps=["codex"], overrides=[specific]), by=OWNER
    )
    svc.restore_rule(specific, 3, by=OWNER)
    doc = svc.load()
    found, other = doc.rule(specific), doc.rule(for_codex)
    assert found is not None and found.removed
    assert other is not None and other.overrides == []


def test_a_change_over_the_budget_is_refused_and_says_where(tmp_path: Path) -> None:
    svc = make_service(tmp_path)
    add_project(svc)
    svc.set_settings(briefing_max_chars=1000, instructions_digest=None, by=OWNER)
    rule(svc, "a" * 300)
    rule(svc, "b" * 300, project="web")
    with pytest.raises(AgentRulesError) as exc:
        rule(svc, "c" * 300, project="web", apps=["codex"])
    message = _refused(exc, 400)
    assert "Codex / web" in message and "1000" in message
    assert len(svc.load().rules) == 2  # nothing written

    # Lowering the limit below what is there is refused too.
    svc.set_settings(briefing_max_chars=9000, instructions_digest=None, by=OWNER)
    rule(svc, "c" * 300, project="web", apps=["codex"])
    with pytest.raises(AgentRulesError) as low:
        svc.set_settings(briefing_max_chars=1000, instructions_digest=None, by=OWNER)
    assert "Codex / web" in _refused(low, 400)
    with pytest.raises(AgentRulesError):
        svc.set_settings(briefing_max_chars=50_000, instructions_digest=None, by=OWNER)


def test_a_project_in_use_stays_and_its_remote_is_normalised(tmp_path: Path) -> None:
    svc = make_service(tmp_path)
    svc.create_project(
        "web", ProjectInput(name="Web", remotes=["git@GitHub.com:acme/web.git"]), by=OWNER
    )
    assert svc.load().projects[0].remotes == ["github.com/acme/web"]
    with pytest.raises(AgentRulesError) as dup:
        add_project(svc)
    assert dup.value.status == 409
    with pytest.raises(AgentRulesError) as nothing:
        svc.create_project("x", ProjectInput(name="X"), by=OWNER)
    assert nothing.value.status == 400

    rule_id = rule(svc, "Web rule.", project="web")
    with pytest.raises(AgentRulesError) as used:
        svc.delete_project("web", by=OWNER)
    assert used.value.status == 409 and rule_id in str(used.value)
    svc.remove_rule(rule_id, by=OWNER)
    svc.delete_project("web", by=OWNER)
    doc = svc.load()
    assert doc.projects == [] and doc.rules[0].project is None


def test_agent_texts_have_versions_per_file(tmp_path: Path) -> None:
    svc = make_service(tmp_path)
    add_project(svc)
    svc.set_text("global", "One.", by=OWNER)
    svc.set_text("global", "Two.", by=OWNER)
    svc.set_text("project:web", "Web text.", by=OWNER)
    assert svc.restore_text("global", 1, by=OWNER).body == "One."
    assert [v.version for v in svc.text_history("project:web")] == [1]
    with pytest.raises(AgentRulesError) as exc:
        svc.set_text("project:nope", "x", by=OWNER)
    assert exc.value.status == 404


def test_a_hook_runs_only_where_its_app_and_event_exist(tmp_path: Path) -> None:
    svc = make_service(tmp_path)
    hook = svc.create_hook(
        HookInput(
            name="lint", event="post_tool_use", command="make lint", apps=["codex", "gemini-cli"]
        ),
        by=OWNER,
    )
    assert hook.sha == hook_sha("post_tool_use", "", "make lint", 30)
    # The fingerprint follows what runs, not the name.
    renamed = svc.update_hook(
        hook.id,
        HookInput(
            name="other", event="post_tool_use", command="make lint", apps=["codex", "gemini-cli"]
        ),
        by=OWNER,
    )
    assert renamed.sha == hook.sha
    changed = svc.update_hook(
        hook.id,
        HookInput(name="other", event="post_tool_use", command="make fmt", apps=["codex"]),
        by=OWNER,
    )
    assert changed.sha != hook.sha

    for bad in (
        HookInput(name="x", event="session_start", command="true", apps=["claude-desktop"]),
        HookInput(name="x", event="user_prompt", command="true", apps=["antigravity"]),
        HookInput(name="x", event="nope", command="true", apps=["codex"]),
        HookInput(name="x", event="stop", command="true", apps=["codex"], timeout_s=0),
        HookInput(name="x", event="stop", command="a <!-- palaia:end -->", apps=["codex"]),
    ):
        with pytest.raises(AgentRulesError) as exc:
            svc.create_hook(bad, by=OWNER)
        assert exc.value.status == 400, bad
    svc.delete_hook(hook.id, by=OWNER)
    deleted = svc.load().hook(hook.id)
    assert deleted is not None and deleted.removed


def test_import_splits_bullets_and_adds_all_or_none(tmp_path: Path) -> None:
    pasted = (
        "# Our rules\n\n- Answer in English.\n- Write tests\n  for every fix.\n"
        "1. Never push to main.\n\nSome closing words."
    )
    assert split_rules(pasted) == [
        "Answer in English.",
        "Write tests for every fix.",
        "Never push to main.",
    ]
    assert split_rules("First paragraph\nstill first.\n\nSecond.") == [
        "First paragraph still first.",
        "Second.",
    ]
    svc = make_service(tmp_path)
    preview = svc.import_rules(
        pasted, project=None, apps=[], kind="always", when=None, apply=False, by=OWNER
    )
    assert len(preview) == 3 and svc.load().rules == []
    ids = svc.import_rules(
        pasted, project=None, apps=["codex"], kind="always", when=None, apply=True, by=OWNER
    )
    assert [r.id for r in svc.load().rules] == ids

    with pytest.raises(AgentRulesError):
        svc.import_rules(
            "- fine\n- bad <!-- palaia:end -->",
            project=None,
            apps=[],
            kind="always",
            when=None,
            apply=True,
            by=OWNER,
        )
    assert len(svc.load().rules) == 3


def test_listeners_hear_each_change_and_the_digest_only_when_it_changes(tmp_path: Path) -> None:
    changes: list[tuple[str, str, str, str, int]] = []
    digests: list[None] = []
    svc = make_service(
        tmp_path,
        on_change=lambda *args: changes.append(args),
        on_digest_change=lambda: digests.append(None),
    )
    add_project(svc)
    assert len(digests) == 0  # a project is not in the digest
    general = rule(svc, "General.")
    assert len(digests) == 1
    rule(svc, "Codex.", apps=["codex"])
    assert len(digests) == 1  # level 2 is not in the digest
    svc.update_rule(general, RuleInput(text="General, reworded."), by=OWNER)
    assert len(digests) == 2
    assert changes[-1] == ("rule", general, "edited", OWNER, 4)

    with pytest.raises(AgentRulesError):
        rule(svc, "bad <!-- palaia:end -->")
    assert len(changes) == 4  # a refused change tells nobody


def test_a_report_keeps_the_latest_state_and_flags_only_new_conflicts(tmp_path: Path) -> None:
    svc = make_service(tmp_path)
    rule(svc, "General.")
    files = [{"slot": "claude-md", "repo": None, "level": "user", "state": "ok"}]
    _, conflicts = svc.record_report("dev-1", {"files": files})
    assert conflicts == []
    changed = [{**files[0], "state": "changed"}]
    _, conflicts = svc.record_report("dev-1", {"files": changed})
    assert [c["state"] for c in conflicts] == ["changed"]
    _, again = svc.record_report("dev-1", {"files": changed})
    assert again == []  # the same conflict once
    doc = svc.load()
    assert doc.revision == 1  # a report is no change of rules
    assert doc.devices["dev-1"].report == {"files": changed}

    svc.set_device_stopped("dev-1", True, by=OWNER)
    assert svc.device("dev-1").stopped
    svc.forget_device("dev-1")
    assert "dev-1" not in svc.load().devices


def test_removing_a_rule_checks_the_budget_too(tmp_path: Path) -> None:
    """#1258 item 4: a short rule overrides two long ones; without it they
    apply again next to the project's own, and the briefing was cut."""
    svc = make_service(tmp_path)
    add_project(svc)
    svc.set_settings(briefing_max_chars=1500, instructions_digest=None, by=OWNER)
    longs = [rule(svc, letter * 400, apps=["codex"]) for letter in "ab"]
    short = rule(svc, "Short.", project="web", apps=["codex"], overrides=longs)
    rule(svc, "c" * 700, project="web")
    before = svc.load()

    with pytest.raises(AgentRulesError) as exc:
        svc.remove_rule(short, by=OWNER)

    assert "Codex / web" in _refused(exc, 400)
    assert svc.load() == before


def test_a_briefing_already_over_the_limit_can_be_shortened(tmp_path: Path) -> None:
    """rc23 let a removal push a briefing over the limit: the way back,
    shorter rules and removals, must stay open; longer stays refused."""
    svc = make_service(tmp_path)
    first, second = rule(svc, "a" * 900), rule(svc, "b" * 900)
    stored = json.loads(svc.path.read_text(encoding="utf-8"))
    stored["settings"]["briefing_max_chars"] = 1000
    svc.path.write_text(json.dumps(stored), encoding="utf-8")

    with pytest.raises(AgentRulesError):
        rule(svc, "One more.")
    svc.update_rule(first, RuleInput(text="a" * 850), by=OWNER)
    svc.remove_rule(second, by=OWNER)
    assert [r.id for r in svc.load().live_rules()] == [first]


def test_removing_an_override_bumps_and_records_every_rule_it_changes(tmp_path: Path) -> None:
    """#1258 item 5."""
    svc = make_service(tmp_path)
    general = rule(svc, "General.")
    specific = rule(svc, "For Codex.", apps=["codex"], overrides=[general])
    svc.remove_rule(general, by="someone")
    changed = svc.load().rule(specific)
    assert changed is not None and changed.overrides == []
    assert changed.version == 2 and changed.updated.by == "someone"
    assert [(v.version, v.change, v.snapshot["overrides"]) for v in changed.history] == [
        (1, "created", [general]),
        (2, "edited", []),
    ]

    # Restoring a version in which the rule was removed changes others alike.
    svc.restore_rule(general, 1, by=OWNER)
    svc.update_rule(
        specific, RuleInput(text="For Codex.", apps=["codex"], overrides=[general]), by=OWNER
    )
    svc.restore_rule(general, 2, by=OWNER)
    again = svc.load().rule(specific)
    assert again is not None and again.overrides == [] and again.version == 4
    assert again.history[-1].version == 4


def test_a_stored_report_with_invalid_entries_does_not_block_the_next_one(tmp_path: Path) -> None:
    """#1258 item 6: rc23 stored whatever a computer sent; the next report
    failed on an entry whose slot is a list."""
    svc = make_service(tmp_path)
    svc.record_report("dev-1", {"files": [{"slot": ["x"], "state": "changed"}, "junk"]})
    good = {"slot": "claude-md", "level": "user", "state": "changed"}

    entry, conflicts = svc.record_report("dev-1", {"files": [good]})

    assert conflicts == [good] and entry.report == {"files": [good]}
