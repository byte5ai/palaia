"""Drift check for ``v3/clients/skills/palaia-install`` (issue #449).

The install skill walks someone through setup by *reading* what
``v3/deploy`` ships — the cloud-init file, the ``get.palaia.ai`` installer,
the deploy README — rather than restating it. That is the
same "extract, don't copy" rule the onboarding page follows
(``v3/site/docs/scripts/lib/deploy-snippets.mjs`` and
``v3/site/docs/tests/onboarding.test.ts``). A skill is prose, though, and it
still has to *quote* a few things: the command's shape, the key line to edit,
the log file to open, the lines that log prints. Each such quote is a promise
about a file that can change underneath it, so this module checks every one:

- every inline code span and fenced line in the skill is either found
  verbatim in ``v3/deploy``, a placeholder form (``<their-key>``) of
  something that is, a ``get.palaia.ai`` command that reduces to the exact
  command ``get-palaia.sh``'s header documents, an existing repo path or one
  of the clean ``get.palaia.ai`` file addresses — or one of a short, reasoned
  list of literals that are not palaia's to ship (a generic ``tail``,
  Tailscale's key prefixes), whose palaia-specific parts are still checked;
- the image tag is never named — the installer and the setup file choose it —
  and the version in download links comes from the address that names the
  latest stable release, never from ``v3/VERSION``;
- every palaia label Steps 4-6 quote is named in each language its page
  shows (the setup page's ``TEXT``, the dashboard's catalogs), read from
  those catalogs, so renaming a label in any language turns this red;
- the steps for adding palaia to Claude by hand (the connect step, both
  languages, and the docs page) name Claude's menu from one table of what
  Anthropic's help pages call it, and never the Settings path Claude dropped;
- the setup-code substitution the skill prescribes (SPEC-605), applied to
  the real ``cloud-init.yaml``, yields a cloud-config that still parses and
  whose "forgot to fill it in" guard lets it through — executed, not just
  pattern-matched.
"""

from __future__ import annotations

import ast
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

from .skill_lint import CLIENTS_ROOT, discover_skills, parse_skill

V3_ROOT = CLIENTS_ROOT.parent
REPO_ROOT = V3_ROOT.parent
DEPLOY_ROOT = V3_ROOT / "deploy"
CLOUD_INIT_PATH = DEPLOY_ROOT / "cloud-init.yaml"
GET_PALAIA_PATH = DEPLOY_ROOT / "get-palaia.sh"
SKILL_DIR = CLIENTS_ROOT / "skills" / "palaia-install"

#: What the skill may quote from. The install-path files it tells the
#: assistant to read, plus ``install.sh`` (the flag list both of them mirror).
_CORPUS_FILES = (
    "cloud-init.yaml",
    "get-palaia.sh",
    "README.md",
    "install.sh",
    "setup-key.sh",
    "setup-key.ps1",
)

#: The clean get.palaia.ai addresses the skill sends an assistant without a
#: checkout to, and the repo file each one serves (palaia-homepage's
#: middleware proxies them from ``main``; raw GitHub is never shown).
_CLEAN_URLS: dict[str, str] = {
    "https://get.palaia.ai/cloud-init": "v3/deploy/cloud-init.yaml",
    "https://get.palaia.ai/install": "v3/deploy/get-palaia.sh",
    "https://get.palaia.ai/deploy-notes": "v3/deploy/README.md",
    # Step 3b's password step, one line instead of shell code (#685).
    "https://get.palaia.ai/key": "v3/deploy/setup-key.sh",
    # The same step on Windows PowerShell hosts (#720).
    "https://get.palaia.ai/key.ps1": "v3/deploy/setup-key.ps1",
    # This skill itself: Step 3 hands it to a desktop app that can run
    # commands, to continue there (#653).
    "https://get.palaia.ai/skill": "v3/clients/skills/palaia-install/SKILL.md",
}

#: Names the latest stable release. No file in the repo says it: ``v3/VERSION``
#: may be a test version, which has no extension or card image to download (#1396).
_STABLE_VERSION_URL = "https://get.palaia.ai/version"

#: Same header regex ``deploy-snippets.mjs``'s ``loadGetPalaiaCommand`` uses.
_GET_PALAIA_HEADER_RE = re.compile(r"^#\s+(curl\s.*get\.palaia\.ai.*)$", re.MULTILINE)

#: The one edit the skill prescribes to the cloud-init file, and its result
#: (SPEC-605: a setup code the assistant makes up — no key to handle).
_CODE_LINE = 'PALAIA_SETUP_CODE="setup-code-REPLACE_ME"'
_CODE_LINE_FILLED = 'PALAIA_SETUP_CODE="<code>"'
_SETUP_SCRIPT_PATH = "/opt/palaia/cloud-init-setup.sh"

#: Literals the skill quotes that are not palaia's own to ship, so they
#: cannot be found in ``v3/deploy`` — each with the reason it may stand.
#: Their palaia-specific parts (paths, container name) are still anchored,
#: by :func:`_anchor_tokens`.
_NOT_FROM_DEPLOY: dict[str, str] = {
    "tskey-auth-": "Tailscale's own prefix for an auth key — not a palaia literal",
    "tskey-api-": "Tailscale's own prefix for an API access token — not a palaia literal",
    "sudo tail -n 50 /var/log/cloud-init-output.log": (
        "a generic way to read the log; the path itself is anchored below"
    ),
    "sudo docker logs --tail 50 palaia": (
        "a generic way to read a container's log; the container name is anchored below"
    ),
    # Step 3 — reaching an existing server over SSH. Plain OpenSSH, nothing
    # palaia ships. The password step itself is v3/deploy/setup-key.sh (#685),
    # tested in server/tests/deploy/test_setup_key_sh.py; these are the logins
    # with the key it adds, and its removal.
    "ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15 "
    "<user>@<address> true": "key login check that can never hang on a prompt",
    "ssh -i ~/.palaia-setup/key -o IdentitiesOnly=yes -o BatchMode=yes "
    "-o StrictHostKeyChecking=accept-new -o ConnectTimeout=15 <user>@<address> true": (
        "login check with the setup key, after the password was used once"
    ),
    "ssh -i ~/.palaia-setup/key -o IdentitiesOnly=yes -o BatchMode=yes <user>@<address> "
    "'sed -i \"/ palaia-setup$/d\" .ssh/authorized_keys'": (
        "removes the setup key from the server when setup is done"
    ),
    'mkdir -p ~/.palaia-setup && chmod 700 ~/.palaia-setup && bash -c \'del=$(printf "\\177"); '
    's=; printf "Tailscale auth key: "; while IFS= read -rsn1 c; do if [ -z "$c" ]; then '
    'break; elif [ "$c" = "$del" ]; then [ -n "$s" ] && s=${s%?} && printf "\\b \\b"; '
    'else s=$s$c; printf "*"; fi; done; echo; case $s in tskey-auth-*) (umask 077; '
    'printf "%s" "$s" > ~/.palaia-setup/tskey); echo "Saved (${#s} characters).";; *) '
    'echo "That is not an auth key (it starts with tskey-auth-). Nothing was saved; run this '
    "line again.\";; esac'": (
        "the key fallback's Run line: a private file, a star per character (#558)"
    ),
    "ssh root@<address> 'umask 077; cat > /root/.palaia-tskey' < ~/.palaia-setup/tskey": (
        "copies the key file over the login's stdin — never a command-line argument (#564)"
    ),
    "rm -f ~/.palaia-setup/tskey": "deletes the local copy of the Tailscale key",
    "rm -rf ~/.palaia-setup": "deletes the setup key here when setup is done",
    # Step 2a (review of #823): after the setup file, the provider's account
    # is the one it named; the securing's state file (anchored below) says.
    "cat /etc/palaia/hardening": "reads the provider= line of the securing's state file",
    "ssh-keygen -R <address>": "forgets a reset server's old host key",
    # Step 3's user-name question (#686): where the person's own ssh setup
    # may already name the user for this server.
    "~/.ssh/config": "OpenSSH's per-user config, read for a User line, never written",
    # Step 2's Tailscale self-check (#702): Tailscale's own CLI on the
    # person's device, read only; the Mac app ships its CLI inside the bundle.
    "tailscale status": "Tailscale's own read-only status, run on the person's device",
    "/Applications/Tailscale.app/Contents/MacOS/Tailscale status": (
        "the same status from the Mac app's bundled CLI (no tailscale on PATH there)"
    ),
    # The hub's own tunnel guidance generates this line for the cloud entry the
    # installer publishes; test_the_funnel_line_is_the_hubs_own_guidance pins it.
    "sudo tailscale funnel --bg http://127.0.0.1:8422": (
        "the hub's tunnel guidance for the published cloud entry (palaia_hub.modes.tunnel)"
    ),
    "ssh -o StrictHostKeyChecking=accept-new <user>@<address>": (
        "interactive first login, for a provider that forces a password change"
    ),
    # Step 3d (#733): the installer ends only after setup on its page, so the
    # assistant runs it in the background with its output in a file and waits
    # in the foreground, bounded, for the page's address and code. Plain shell
    # on the person's computer; test_the_installer_is_never_waited_on_to_its_end
    # runs both lines against the installer's own output lines. The log holds
    # the setup code, so folder and log are the person's alone (#1177,
    # test_the_setup_code_in_the_log_is_readable_only_by_the_person).
    "umask 077; mkdir -p ~/.palaia-setup && chmod 700 ~/.palaia-setup; "
    "<login> '<line>' >~/.palaia-setup/install.log 2>&1 </dev/null &": (
        "starts the installer line through the login, its output in a private local file"
    ),
    "i=0; until grep -qE '^ +Code |palaia: done|ERROR:' ~/.palaia-setup/install.log "
    "|| [ $i -ge 60 ]; do sleep 5; i=$((i+1)); done; date +%H:%M; "
    "cat ~/.palaia-setup/install.log": (
        "waits at most five minutes for the setup page's code, the end or an error"
    ),
    # Step 1's Raspberry Pi path (#651): the release asset and the release
    # page, both made by palaia's workflows rather than shipped in v3/deploy;
    # test_the_pi_path_names_what_the_release_workflows_make checks them.
    "palaia-appliance-v<version>.img.xz": "the Pi image build.sh names for a release",
    # Step 3's Claude-app path (#656): the setup extension's release asset;
    # test_setup_extension_release.py checks the workflow attaches exactly it.
    "palaia-setup.mcpb": "the setup extension v3-setup-extension-release.yml attaches",
    "https://github.com/byte5ai/palaia/releases/tag/v3.<version>": (
        "the release page v3-cut-release.yml creates; GitHub's 'latest' is a v2 release"
    ),
    # Step 5's last question (#745) hands a yes to the migration guide the
    # hub serves with each memory (#744): a tool and a resource, the hub's,
    # not deploy files. test_the_last_question_hands_over_to_the_hubs_migration_guide
    # checks both against a built gateway.
    "<ns>_import_guide": "each memory's migration guide tool, <ns> its tool namespace",
    "migration_guide": "the name of the migration guide resource the hub lists",
    # Securing a new server (#823): the person's own key on their computer,
    # OpenSSH's default files, read for its public half; made only when there
    # is none (no passphrase, since the assistant cannot type one).
    "~/.ssh/id_ed25519.pub": "OpenSSH's default public key file on the person's computer",
    "~/.ssh": "OpenSSH's per-user folder on the person's computer, read for a .pub file",
    'ssh-keygen -q -t ed25519 -N "" -f ~/.ssh/id_ed25519 </dev/null': (
        "makes the person's own key where they have none, never overwriting one"
    ),
    "ssh-keygen -t ed25519": "the same on Windows, typed by the person at ssh-keygen's prompts",
    # Step 5's closing tour (#746): each item's page on palaia's docs site;
    # test_the_tour_names_real_places_and_pages checks every page it names.
    "https://palaia.byte5.ai/docs/<page>/": "the docs site's page address (astro.config.mjs)",
    "https://palaia.byte5.ai/docs/<language>/<page>/": (
        "the same page in another language of the docs site (scripts/lib/locales.mjs)"
    ),
    # PowerShell hosts (#720): the lines above that are POSIX shell, in the
    # form PowerShell runs. test_powershell_hosts_get_their_own_form_of_every_posix_line
    # and the pwsh tests below check what each one does.
    "ssh -i ~/.palaia-setup/key -o IdentitiesOnly=yes -o BatchMode=yes <user>@<address> "
    "'sed -i ''/ palaia-setup$/d'' .ssh/authorized_keys'": (
        "the setup key's removal as PowerShell passes it: '' is one quote in 5.1 and 7"
    ),
    "Get-Content ~/.palaia-setup/install.pid -ErrorAction Ignore | ForEach-Object { $id, $t = "
    "-split $_; Get-Process -Id $id -ErrorAction Ignore | Where-Object { "
    "[Math]::Abs($_.StartTime.Ticks - $t) -lt 1e7 } } | Stop-Process -PassThru | Wait-Process; "
    "Remove-Item -Recurse -Force ~/.palaia-setup": (
        "deletes the setup key here (PowerShell), after ending 3d's ssh if it still runs: "
        "Windows deletes no file a process holds open (#1130). The start time (within a "
        "second: Linux pwsh computes it anew each time) tells that ssh from a later process "
        "that got its id again"
    ),
    "Remove-Item -Force ~/.palaia-setup/tskey": (
        "deletes the local copy of the Tailscale key (PowerShell)"
    ),
    '$d = "$HOME/.palaia-setup"; $null = New-Item -ItemType Directory -Force $d; '
    "$p = Start-Process ssh -WindowStyle Hidden -PassThru -RedirectStandardOutput "
    '"$d/install.log" -RedirectStandardError "$d/install.err" '
    "-ArgumentList '-n <options> <user>@<address> \"<line>\"'; "
    'Add-Content "$d/install.pid" "$($p.Id) $($p.StartTime.Ticks)"': (
        "starts the installer line through the login, its output in two local files, "
        "and notes which ssh that is, for the cleanup (#1130)"
    ),
    "$i = 0; while (-not (Select-String -Quiet -Pattern '^ +Code |palaia: done|ERROR:' "
    '-Path "$d/install.log", "$d/install.err") -and $i -lt 60) { Start-Sleep 5; $i++ }; '
    'Get-Date -Format HH:mm; Get-Content -Encoding UTF8 "$d/install.log", "$d/install.err"': (
        "waits at most five minutes for the setup page's code, the end or an error"
    ),
    'Get-Content -Encoding UTF8 "$HOME/.palaia-setup/install.log", '
    '"$HOME/.palaia-setup/install.err"': "reads the installer's output again (PowerShell)",
    '& { $d = "$HOME/.palaia-setup"; $null = New-Item -ItemType Directory -Force $d; '
    "$k = [Net.NetworkCredential]::new('', (Read-Host -AsSecureString 'Tailscale auth key'))"
    ".Password; if ($k -clike 'tskey-auth-*') { [IO.File]::WriteAllText(\"$d/tskey\", $k); "
    '"Saved ($($k.Length) characters)." } else { \'That is not an auth key (it starts with '
    "tskey-auth-). Nothing was saved; run this line again.' } }": (
        "the key fallback's line in PowerShell: a star per character, only in this block"
    ),
    "Get-Content -Raw ~/.palaia-setup/tskey | ssh root@<address> "
    "'umask 077; tr -d ''\\r\\n'' > /root/.palaia-tskey'": (
        "copies the key file over the login's stdin (PowerShell has no <), "
        "without the line end PowerShell adds"
    ),
}

#: Tokens inside a quote that name something palaia ships: absolute paths,
#: the installer's environment variables, the port.
_ANCHOR_RE = re.compile(r"(/(?:var|opt|etc)/[\w./-]+|\bPALAIA_[A-Z_]+|\b8420\b)")

#: The container a quoted `docker <verb> [options] <name>` line talks to. Its
#: name is a plain word (`palaia`), so it is anchored to the installer's own
#: default (`PALAIA_CONTAINER_NAME:-<name>}`), not to the word's mere presence.
_CONTAINER_RE = re.compile(r"\bdocker\s+\w+(?:\s+--?[\w-]+(?:\s+\d+)?)*\s+([a-z][\w.-]*)\s*$")

_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_FENCE_RE = re.compile(r"^```[^\n]*\n(.*?)^```", re.MULTILINE | re.DOTALL)
_PLACEHOLDER_RE = re.compile(r"<[a-z][a-z-]*>")
_CURL_ASSIGNMENT_RE = re.compile(r"\|\s*((?:[A-Z_]+=\S+\s+)*)sh\s*$")


def _skill_body() -> str:
    skill, issues = parse_skill(SKILL_DIR)
    assert issues == [], issues
    assert skill is not None
    return skill.body


def _corpus() -> str:
    return "\n".join((DEPLOY_ROOT / name).read_text(encoding="utf-8") for name in _CORPUS_FILES)


def _quoted_literals(body: str) -> list[str]:
    """Every inline code span and every non-empty fenced line in the body."""
    literals: list[str] = []
    for fence in _FENCE_RE.findall(body):
        literals.extend(line.strip() for line in fence.splitlines() if line.strip())
    without_fences = _FENCE_RE.sub("", body)
    literals.extend(span.strip() for span in _INLINE_CODE_RE.findall(without_fences))
    return literals


def _header_command() -> str:
    match = _GET_PALAIA_HEADER_RE.search(GET_PALAIA_PATH.read_text(encoding="utf-8"))
    assert match, (
        "get-palaia.sh's header no longer documents a `curl … get.palaia.ai` command — "
        "update this extractor (and deploy-snippets.mjs's) to match, never hand-copy it"
    )
    return match.group(1).strip()


def _placeholder_pattern(literal: str) -> re.Pattern[str]:
    pieces = _PLACEHOLDER_RE.split(literal)
    return re.compile(r"\S+".join(re.escape(piece) for piece in pieces))


def _anchor_tokens(literal: str) -> list[str]:
    tokens: list[str] = _ANCHOR_RE.findall(literal)
    container = _CONTAINER_RE.search(literal)
    if container:
        tokens.append(f"PALAIA_CONTAINER_NAME:-{container.group(1)}}}")
    return tokens


#: A command run on the server through a login: the checked one, or (Windows,
#: #653) one where the person types the password at ssh's own prompt (`-t`).
_SSH_WRAPPED_RE = re.compile(r"ssh (?:-t )?(?:root|<user>)@<address> '(.+)'")


def _check_literal(literal: str, corpus: str, header: str) -> str | None:
    """``None`` if ``literal`` is grounded in what ships, else why it is not."""
    if literal in corpus:
        return None
    if literal == _STABLE_VERSION_URL:
        return None
    if literal in _CLEAN_URLS:
        if not (REPO_ROOT / _CLEAN_URLS[literal]).exists():
            return f"serves {_CLEAN_URLS[literal]!r}, which is not in the repository"
        return None
    wrapped = _SSH_WRAPPED_RE.fullmatch(literal)
    if wrapped:
        # The same command, run on the server through the checked login.
        return _check_literal(wrapped.group(1), corpus, header)
    if "get.palaia.ai" in literal:
        match = _CURL_ASSIGNMENT_RE.search(literal)
        if match is None:
            return "a get.palaia.ai command that does not end in `| [VAR=value ...] sh`"
        reduced = literal[: match.start()] + "| sh"
        if reduced != header:
            return f"reduces to {reduced!r}, but get-palaia.sh's header says {header!r}"
        for assignment in match.group(1).split():
            name = assignment.split("=", 1)[0]
            if f"${{{name}" not in corpus:
                return f"sets {name}, which get-palaia.sh never reads"
        return None
    if literal.startswith("v3/"):
        if not (REPO_ROOT / literal).exists():
            return f"names {literal!r}, which does not exist"
        return None
    if literal in _NOT_FROM_DEPLOY:
        missing = [token for token in _anchor_tokens(literal) if token not in corpus]
        if missing:
            return f"its palaia-specific part(s) {missing} are not in v3/deploy"
        return None
    if _PLACEHOLDER_RE.search(literal):
        if _placeholder_pattern(literal).search(corpus) is None:
            return "a placeholder form that matches nothing in v3/deploy"
        return None
    return "not found in v3/deploy and not in this test's reasoned allow-list"


def test_every_quoted_literal_matches_what_ships() -> None:
    body = _skill_body()
    corpus = _corpus()
    header = _header_command()
    literals = _quoted_literals(body)
    assert literals, "found no quoted literals in the install skill — the extractor broke"

    problems = [
        f"`{literal}`: {why}"
        for literal in dict.fromkeys(literals)
        if (why := _check_literal(literal, corpus, header)) is not None
    ]
    assert not problems, (
        "palaia-install/SKILL.md quotes something that no longer matches v3/deploy:\n  "
        + "\n  ".join(problems)
    )


def test_allow_list_entries_are_still_used() -> None:
    """An allow-list entry the skill no longer quotes is dead weight that
    would quietly excuse the next, different use of the same text."""
    literals = set(_quoted_literals(_skill_body()))
    stale = sorted(set(_NOT_FROM_DEPLOY) - literals)
    assert not stale, f"_NOT_FROM_DEPLOY entries the skill no longer quotes: {stale}"


def test_skill_points_at_every_file_it_derives_from() -> None:
    literals = set(_quoted_literals(_skill_body()))
    for relative in (
        "v3/deploy/cloud-init.yaml",
        "v3/deploy/get-palaia.sh",
        "v3/deploy/README.md",
        "v3/deploy/setup-key.sh",
        "v3/deploy/setup-key.ps1",
    ):
        assert relative in literals, f"the skill no longer tells the assistant to read {relative}"
    for url, relative in _CLEAN_URLS.items():
        assert url in literals, f"the skill no longer gives the clean address for {relative}"


def test_the_version_in_download_links_is_the_latest_stable_release() -> None:
    """#1396: ``v3/VERSION`` can be a test version, and only a stable release
    ships the setup extension and the card image the links name."""
    body = _skill_body()
    assert _STABLE_VERSION_URL in _quoted_literals(body)
    assert "v3/VERSION" not in body


def test_the_skill_never_points_at_raw_github() -> None:
    """Clean URLs only: an assistant must never be sent to — or show the
    person — a raw GitHub address."""
    assert "raw.githubusercontent.com" not in _skill_body()


def test_the_get_palaia_command_is_the_headers_own() -> None:
    """The skill's bare command must be the header's, character for character
    — the same thing the onboarding page shows via loadGetPalaiaCommand()."""
    header = _header_command()
    assert header in _quoted_literals(_skill_body())


def test_the_image_tag_is_never_named_by_the_skill() -> None:
    """Issue #449: the skill hardcodes no image tag. The installer and
    the setup file choose it themselves (get-palaia.sh's resolve_image: the
    newest release, or the newest test version while there is none — issue
    #783, run for real in deploy/test_get_palaia_sh.py), so the skill names
    no tag and adds no channel to the installer line — the literal published
    command installs the right release as it is."""
    body = _skill_body()
    assert not re.search(r"palaia:[A-Za-z0-9]", body), (
        "the skill hardcodes an image tag — the installer chooses it"
    )
    assert "PALAIA_CHANNEL" not in body
    get_palaia = GET_PALAIA_PATH.read_text(encoding="utf-8")
    assert 'CHANNEL="${PALAIA_CHANNEL:-$DEFAULT_CHANNEL}"' in get_palaia
    assert 'IMAGE_REPO="ghcr.io/byte5ai/palaia"' in get_palaia
    assert 'IMAGE="${IMAGE_REPO}:${CHANNEL}"' in get_palaia


def test_the_skill_never_puts_a_key_into_a_command_line() -> None:
    """Issue #564: no `PALAIA_TSKEY=<key>` in a remote command string."""
    body = _skill_body()
    assert "PALAIA_TSKEY=" not in body
    assert "PALAIA_TSKEY_FILE=/root/.palaia-tskey" in body


# --- the setup-code substitution, applied to the real file ------------------


def _substitute(cloud_init: str, code: str) -> str:
    """The edit Step 2a prescribes: replace the code line's exact text."""
    return cloud_init.replace(_CODE_LINE, _CODE_LINE_FILLED.replace("<code>", code))


def _setup_script(cloud_init: str) -> str:
    document = yaml.safe_load(cloud_init)
    assert isinstance(document, dict)
    for entry in document.get("write_files", []):
        if entry.get("path") == _SETUP_SCRIPT_PATH:
            return str(entry["content"])
    raise AssertionError(f"cloud-init.yaml no longer writes {_SETUP_SCRIPT_PATH}")


def test_the_skill_prescribes_exactly_this_edit() -> None:
    literals = _quoted_literals(_skill_body())
    assert _CODE_LINE in literals
    assert _CODE_LINE_FILLED in literals


def test_the_substituted_file_is_a_valid_cloud_config() -> None:
    template = CLOUD_INIT_PATH.read_text(encoding="utf-8")
    filled = _substitute(template, "K7QM-R2XD-9FTP")

    assert filled.startswith("#cloud-config")
    assert yaml.safe_load(filled) is not None
    # Only the code line changed: it was actually present, and every other
    # line is untouched.
    changed = [
        (old, new)
        for old, new in zip(template.splitlines(), filled.splitlines(), strict=True)
        if old != new
    ]
    assert changed, f"{_CODE_LINE!r} is not in cloud-init.yaml any more"
    assert all(_CODE_LINE in old for old, _ in changed), changed
    assert 'PALAIA_SETUP_CODE="K7QM-R2XD-9FTP"' in _setup_script(filled)


@pytest.mark.skipif(shutil.which("sh") is None, reason="sh not on PATH")
def test_the_guard_passes_the_substituted_code_and_stops_the_unedited_file(tmp_path: Path) -> None:
    """Run the real guard: the skill's edit must pass it (setup-page path);
    the unedited file must be stopped."""
    template = CLOUD_INIT_PATH.read_text(encoding="utf-8")
    cases = {
        "skill's edit": (_substitute(template, "K7QM-R2XD-9FTP"), 0),
        "unedited": (template, 1),
    }
    for label, (text, expected) in cases.items():
        script = _setup_script(text)
        guard = script[: script.index("# --- Run the installer")]
        path = tmp_path / f"{label.replace(' ', '_').replace("'", '')}.sh"
        path.write_text(guard, encoding="utf-8")
        result = subprocess.run(
            ["sh", str(path)], capture_output=True, text=True, timeout=30, check=False
        )
        assert result.returncode == expected, (label, result.stdout, result.stderr)


def test_the_funnel_line_is_the_hubs_own_guidance() -> None:
    """The skill's Funnel command is what the dashboard's tunnel guidance
    shows for the cloud entry, and the port is the one the installer
    publishes on loopback."""
    from palaia_hub.modes.tunnel import DEFAULT_CLOUD_HOST_PORT, tailscale_guidance

    guidance = tailscale_guidance(mode="cloud", local_port=DEFAULT_CLOUD_HOST_PORT)
    assert guidance.commands == ("sudo tailscale funnel --bg http://127.0.0.1:8422",)
    assert 'CLOUD_PORT="${PALAIA_CLOUD_PORT:-8422}"' in GET_PALAIA_PATH.read_text(encoding="utf-8")


def test_the_skill_names_the_add_to_claude_button_the_dashboard_shows() -> None:
    """Step 5 tells the person to look for a button by its label; the label
    is the dashboard's own, so renaming one without the other turns this red."""
    label = "Add to Claude"
    assert f"**{label}**" in _skill_body()
    components = V3_ROOT / "web" / "src" / "components"
    # The button reads its label from its catalog (issue 704), English first.
    assert "{t.label}" in (components / "AddToClaudeButton.tsx").read_text(encoding="utf-8")
    texts = (components / "AddToClaudeButton.messages.ts").read_text(encoding="utf-8")
    assert f'en: {{ label: "{label}" }}' in texts, (
        f"the dashboard's button no longer says {label!r} — change the skill's Step 5 to match"
    )


# --- ChatGPT's plan limits: one source, one date, three places (#648) -------

WEB_SRC = V3_ROOT / "web" / "src"
_CLIENTS_TS = WEB_SRC / "lib" / "clients.ts"
_CONNECT_STEP = WEB_SRC / "routes" / "onboarding" / "ConnectStep.tsx"
#: The connect step's texts, English first (issue 704).
_CONNECT_STEP_TEXTS = WEB_SRC / "routes" / "onboarding" / "ConnectStep.messages.tsx"
_CONNECT_PANEL = WEB_SRC / "components" / "ConnectPanel.tsx"
_CONNECT_PANEL_TEXTS = WEB_SRC / "components" / "ConnectPanel.messages.ts"
_TROUBLESHOOTING = V3_ROOT / "site" / "docs" / "src" / "content" / "docs" / "troubleshooting.md"


def _ts_constant(name: str) -> str:
    match = re.search(
        rf'^export const {name} = "([^"]+)";$',
        _CLIENTS_TS.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    assert match, f"clients.ts no longer exports {name} as a plain string"
    return match.group(1)


def test_chatgpt_plan_limits_cite_one_source_and_date_everywhere() -> None:
    """The skill, the dashboard and the docs state which ChatGPT plans can
    save notes. They must agree on where that comes from and when it was
    checked: re-checking it means changing all three, not one of them."""
    source = _ts_constant("CHATGPT_PLANS_SOURCE")
    checked = _ts_constant("CHATGPT_PLANS_CHECKED")
    assert source.startswith("https://help.openai.com/")
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", checked)
    for path, text in (
        (SKILL_DIR / "SKILL.md", _skill_body()),
        (_TROUBLESHOOTING, _TROUBLESHOOTING.read_text(encoding="utf-8")),
    ):
        assert source in text, f"{path.name} does not cite {source}"
        assert f"checked {checked}" in text, f"{path.name} does not say it was checked {checked}"
    body = _skill_body()
    for plan in ("Business", "Enterprise", "Edu", "Pro", "Plus"):
        assert plan in body, f"the skill no longer names ChatGPT's {plan} plan"


def test_the_skill_quotes_the_connect_steps_status_label() -> None:
    """Step 5's read-only check tells the person to look for "Connected" —
    the label the setup's connect step shows once palaia saw a request: for
    a cloud app or the extension in the step itself, for an app connected
    with a key or a sign-in in its connect panel (issue 703)."""
    assert '"Connected"' in _skill_body()
    assert ">{t.connected}</StatusPill>" in _CONNECT_STEP.read_text(encoding="utf-8")
    english = _CONNECT_STEP_TEXTS.read_text(encoding="utf-8").split("  de: {")[0]
    assert 'connected: "Connected",' in english
    assert re.search(
        r'<StatusPill tone="ok">\s*(?:<CheckIcon[^>]*/>\s*)?\{t\.connected\}\s*</StatusPill>',
        _CONNECT_PANEL.read_text(encoding="utf-8"),
    )
    panel_english = _CONNECT_PANEL_TEXTS.read_text(encoding="utf-8").split("  de: {")[0]
    assert 'connected: "Connected",' in panel_english


# --- Claude's own menu, named alike everywhere (#714) ------------------------

#: How Claude names the way to a custom connector, per language, as
#: Anthropic's help pages name it (checked 2026-11-29): support.claude.com
#: articles 11176164 ("Custom connectors") and 11175166 ("For Pro and Max
#: plans") in English and German, and claude.com/docs/connectors/custom/
#: add-unlisted ("On a Free, Pro, Max, or Ultra plan"). After **Add** the
#: pages give two ways, "Add custom connector" (11175166, add-unlisted) and
#: "Custom" then "Web" (11176164), so the steps name both. The help pages
#: write "Customize > Connectors"; palaia writes the arrow it uses elsewhere.
#: Issue 718: Spanish, French and Italian as the same two articles name the
#: labels there (checked 2026-12-15); they name the connectors page only by
#: its link, not by a menu label, so palaia's steps do the same.
_CLAUDE_MENU: dict[str, tuple[str, ...]] = {
    "en": (
        "Customize → Connectors",
        "Add",
        "Add custom connector",
        "Custom → Web",
        "Continue",
        "Connect",
    ),
    "de": (
        "Anpassen → Connectors",
        "Hinzufügen",
        "Benutzerdefinierten Connector hinzufügen",
        "Benutzerdefiniert → Web",
        "Weiter",
        "Verbinden",
    ),
    "es": (
        "página de conectores",
        "Añadir",
        "Añadir conector personalizado",
        "Personalizado → Web",
        "Continuar",
        "Conectar",
    ),
    "fr": (
        "page des connecteurs",
        "Ajouter",
        "Ajouter un connecteur personnalisé",
        "Personnalisé → Web",
        "Continuer",
        "Connecter",
    ),
    "it": (
        "pagina dei connettori",
        "Aggiungi",
        "Aggiungi connettore personalizzato",
        "Personalizzato → Web",
        "Continua",
        "Connetti",
    ),
}
#: Where palaia used to send people; Claude shows no such menu any more.
_CLAUDE_MENU_GONE = ("Settings → Connectors", "Einstellungen → Connectors")
_CLAUDE_DOCS_PAGE = (
    V3_ROOT / "site" / "docs" / "src" / "content" / "docs" / "connect" / "clients" / "claude-ai.md"
)
_CATALOG_TOKEN_RE = re.compile(r'"((?:[^"\\]|\\.)*)"|([,+])')


def _catalog_entries(path: Path, key: str) -> dict[str, list[str]]:
    """A catalog key's text per language, as the page shows it: the pieces
    of a string joined, and one entry per item of a list of steps."""
    source = path.read_text(encoding="utf-8")
    starts = list(_CATALOG_LOCALE_RE.finditer(source))
    assert starts, f"{path.name} has no language blocks"
    found: dict[str, list[str]] = {}
    for start, end in zip(starts, [*starts[1:], None], strict=True):
        block = source[start.end() : end.start() if end else len(source)]
        match = re.search(rf"^    {key}:(.*?)^    \w+:", block, re.DOTALL | re.MULTILINE)
        assert match, f"{path.name} has no {start.group(1)!r} text {key!r}"
        entries, current = [], ""
        for text, mark in _CATALOG_TOKEN_RE.findall(match.group(1)):
            if mark == ",":
                entries.append(current)
                current = ""
            elif not mark:
                current += json.loads(f'"{text}"')
        found[start.group(1)] = [entry for entry in [*entries, current] if entry]
    return found


def _names(label: str, text: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(label)}(?!\w)", text) is not None


def test_claudes_steps_by_hand_name_claudes_menu_in_each_language() -> None:
    """The connect step's steps for adding palaia to Claude by hand name
    Claude's menu as Claude shows it today, in the language the page shows,
    and the docs page says the same: a renamed menu in one place, or the old
    Settings path anywhere, turns this red."""
    steps = {
        lang: " ".join(texts)
        for lang, texts in _catalog_entries(_CONNECT_STEP_TEXTS, "claudeSteps").items()
    }
    assert set(steps) == set(_CLAUDE_MENU), "the connect step's languages changed"
    for lang, labels in _CLAUDE_MENU.items():
        missing = [label for label in labels if not _names(label, steps[lang])]
        assert not missing, f"the {lang!r} steps no longer name Claude's {missing}"
        foreign = {
            label
            for other, others in _CLAUDE_MENU.items()
            if other != lang
            for label in others
            if label not in labels and _names(label, steps[lang])
        }
        assert not foreign, f"the {lang!r} steps name Claude's menu in another language: {foreign}"
    # The prefilled dialog ends on the same button.
    opens = {
        lang: " ".join(texts)
        for lang, texts in _catalog_entries(_CONNECT_STEP_TEXTS, "opensClaude").items()
    }
    for lang, labels in _CLAUDE_MENU.items():
        assert _names(labels[1], opens[lang]), f"{lang!r} opensClaude does not say {labels[1]!r}"
    # The docs page, generated from clients.ts, names the English menu.
    docs = _CLAUDE_DOCS_PAGE.read_text(encoding="utf-8")
    for label in _CLAUDE_MENU["en"][:4]:
        assert _names(label, docs), f"the Claude docs page does not name {label!r}"
    for path in (_CONNECT_STEP_TEXTS, _CLIENTS_TS, _CLAUDE_DOCS_PAGE, SKILL_DIR / "SKILL.md"):
        text = path.read_text(encoding="utf-8")
        gone = [label for label in _CLAUDE_MENU_GONE if label in text]
        assert not gone, f"{path.name} still names {gone}, which Claude no longer shows"


# --- cloud access without a shell on the server (#649) ----------------------

_CLOUD_STEP = WEB_SRC / "routes" / "onboarding" / "CloudStep.tsx"
#: The cloud step's texts in every language (issue 704); Tailscale's labels
#: stay as its admin console shows them.
_CLOUD_STEP_TEXTS = WEB_SRC / "routes" / "onboarding" / "CloudStep.messages.tsx"

#: What Tailscale's admin console calls the two settings Funnel needs, as the
#: skill and the dashboard's cloud step both name them (tailscale.com/kb/1153
#: and kb/1223, checked 2026-11-26).
_FUNNEL_ADMIN_LABELS = ("DNS", "Enable HTTPS", "Access controls", "Add Funnel to policy")


def test_cloud_access_without_a_shell_is_the_installer_line_in_both_places() -> None:
    """Step 5 and the dashboard's cloud step offer the same way to turn on
    cloud access without a shell: the installer line, run again in the
    provider's web console. It must be the header's own command with
    PALAIA_CLOUD=1 (the plain line keeps a server private that chose "Keep it
    private" before), next to the Funnel line for those who do have a shell."""
    header = _header_command()
    assert header.endswith(" | sh"), header
    line = header.removesuffix(" | sh") + " | PALAIA_CLOUD=1 sh"
    cloud_step = _CLOUD_STEP.read_text(encoding="utf-8")
    assert f'const INSTALLER_LINE = "{line}";' in cloud_step
    body = _skill_body()
    step5 = body[body.index("## Step 5") : body.index("## Step 6")]
    assert f"`{line}`" in step5
    assert "web console" in step5
    assert "`sudo tailscale funnel --bg http://127.0.0.1:8422`" in step5
    english, german = _CLOUD_STEP_TEXTS.read_text(encoding="utf-8").split("  de: {")
    for label in _FUNNEL_ADMIN_LABELS:
        assert f"**{label}**" in step5, f"Step 5 no longer names Tailscale's {label!r}"
        for texts in (english, german):
            assert f"<strong>{label}</strong>" in texts, f"CloudStep no longer names {label!r}"
    # Run again with PALAIA_CLOUD=1, the installer turns cloud access on, for
    # the loopback cloud entry only (test_get_palaia_sh.py runs that choice).
    get_palaia = GET_PALAIA_PATH.read_text(encoding="utf-8")
    assert 'choice="${PALAIA_CLOUD:-}"' in get_palaia
    assert 'CLOUD_TARGET="http://127.0.0.1:${CLOUD_PORT}"' in get_palaia


# --- Step 1's side paths lead somewhere that exists (#651) -------------------

_WORKFLOWS = REPO_ROOT / ".github" / "workflows"
_PI_IMAGE = DEPLOY_ROOT / "pi-image"


def test_the_pi_path_names_what_the_release_workflows_make() -> None:
    """The Pi image is attached to the release `v3.<version>` (GitHub's
    "latest" release is a v2 one) under the name build.sh gives it. Since
    #668 the image's service follows the release's channel, so every image
    pulls a tag that exists; what it still lacks is a first boot on real
    hardware (#280, #443). Owner decision for 3.0.0: the image ships as
    experimental, and until that boot test has passed the skill recommends
    Raspberry Pi OS with Docker and says why."""
    body = _skill_body()
    step1 = body[body.index("## Step 1") : body.index("## Step 2")]
    assert "`palaia-appliance-v<version>.img.xz`" in step1
    assert "`https://github.com/byte5ai/palaia/releases/tag/v3.<version>`" in step1
    build = (_PI_IMAGE / "build.sh").read_text(encoding="utf-8")
    assert 'OUT_NAME="palaia-appliance-v${VERSION}"' in build
    assert '> "${OUTPUT_DIR}/${OUT_NAME}.img.xz"' in build
    cut = (_WORKFLOWS / "v3-cut-release.yml").read_text(encoding="utf-8")
    assert 'tag="v3.${version}"' in cut
    pi_workflow = (_WORKFLOWS / "v3-pi-image.yml").read_text(encoding="utf-8")
    assert 'gh release upload "${tag}"' in pi_workflow
    unit = (_PI_IMAGE / "systemd" / "palaia.service").read_text(encoding="utf-8")
    assert "ghcr.io/byte5ai/palaia:@PALAIA_CHANNEL@" in unit
    pi = step1[step1.index("**A Raspberry Pi**") : step1.index("**Their own computer**")]
    assert "**experimental**" in pi and "never been started on a real Pi" in pi
    # The recommendation comes before the image, and leads to the existing-server path.
    assert pi.index("Raspberry Pi OS with Docker") < pi.index("palaia-appliance")
    assert "Step 3" in pi


def test_the_own_computer_path_points_at_one_line_desktop_commands() -> None:
    """Mac or Windows: the skill sends them to the Docker Desktop block of the
    README's Quick start, pasted as it is into Terminal or PowerShell — so it
    must exist, hold only single-line commands (PowerShell does not continue
    a line ending in a backslash): the hub, which publishes the port the skill
    then opens, and the add-on supervisor (ADR-008)."""
    body = _skill_body()
    step1 = body[body.index("## Step 1") : body.index("## Step 2")]
    assert 'two Docker Desktop lines of "Quick start" in `v3/deploy/README.md`' in step1
    assert "`http://localhost:8420/`" in step1
    readme = (DEPLOY_ROOT / "README.md").read_text(encoding="utf-8")
    start = readme.index("## Quick start")
    quick_start = readme[start : readme.index("\n## ", start + 1)]
    desktop = [
        fence.strip()
        for fence in re.findall(r"```bash\n(.*?)```", quick_start, re.DOTALL)
        if fence.startswith("docker run") and "-p 8420:8420" in fence
    ]
    assert len(desktop) == 1, desktop
    lines = desktop[0].splitlines()
    assert len(lines) == 2, desktop[0]
    assert all(line.startswith("docker run ") and not line.endswith("\\") for line in lines)
    assert "-p 8420:8420" in lines[0] and "docker.sock" not in lines[0]
    assert " supervisor" in lines[1] and "docker.sock" in lines[1]
    assert "http://localhost:8420/" in quick_start


def test_the_nas_path_names_no_app_store_listing() -> None:
    """No NAS app store lists palaia (the packages in v3/deploy/stores are
    unsubmitted drafts), so the skill must not send anyone to one."""
    body = _skill_body()
    step1 = body[body.index("## Step 1") : body.index("## Step 2")]
    nas = step1[step1.index("**A home NAS**") : step1.index("**A Raspberry Pi**")]
    assert "no NAS app store lists palaia" in nas
    assert "rented server" in nas


# --- the server part in a desktop app that runs commands (#653) -------------


def _step3() -> str:
    body = _skill_body()
    return body[body.index("## Step 3") : body.index("## Step 4")]


def test_step3_moves_the_server_part_to_a_desktop_app_that_runs_commands() -> None:
    """Without a shell on their computer, Step 3 first offers the Claude app's
    Code tab and Codex in the ChatGPT app, handing over this very page to
    continue there, and keeps the web console (3c) as the fallback."""
    step3 = _step3()
    assert "**Code** tab" in step3 and "**Codex**" in step3
    assert "`https://get.palaia.ai/skill`" in step3
    assert "continue at Step 3" in step3
    assert "Neither app: 3c" in step3
    # Questions come one at a time — the [openai] note says so, and Step 3
    # must not contradict it.
    assert "in one go" not in _skill_body()
    assert "one question at a time" in step3


def test_the_windows_route_runs_the_powershell_key_step() -> None:
    """#720: on a PowerShell host 3b runs setup-key.ps1 the way its header
    says (get.palaia.ai/key.ps1 serves that file from main), with the same
    answers as setup-key.sh plus its one line of its own, said when the
    computer has no ssh, in both languages. 3c's switch is the script's own.
    Only an error of PowerShell itself falls back to ssh's own prompt, where
    the line carries no password and no variable for one and runs the
    header's installer command."""
    step3 = _step3()
    windows = step3[step3.index("**On Windows**") : step3.index("**3c")]
    flat = " ".join(windows.split())
    script = (DEPLOY_ROOT / "setup-key.ps1").read_text(encoding="utf-8")
    header = script.splitlines()[3]
    assert header.startswith("#   [Net.ServicePointManager]"), header
    fences = [lit for lit in _quoted_literals(windows) if "key.ps1" in lit]
    assert fences == [header.removeprefix("#   ")], fences
    assert "3b runs this line, the same way, with the same answers" in flat
    assert '"This computer has no ssh" (de: "kein ssh")' in flat
    assert "'en:no_ssh'      = 'This computer has no ssh," in script
    assert "'de:no_ssh'      = 'Auf diesem Computer gibt es kein ssh," in script
    assert '"OpenSSH Client", you run it again' in flat
    assert "3c with `$env:PALAIA_KEY_TERMINAL = 1` and a semicolon before it" in flat
    assert "$env:PALAIA_KEY_TERMINAL" in script
    # The fallback: ssh's own prompt, for a PowerShell that cannot run the line.
    assert "An error of PowerShell's own (none of the lines above)" in flat
    line = next(lit for lit in _quoted_literals(windows) if lit.startswith("ssh -t "))
    assert "PW" not in line and "ASKPASS" not in line
    wrapped = _SSH_WRAPPED_RE.fullmatch(line)
    assert wrapped is not None
    assert _check_literal(wrapped.group(1), _corpus(), _header_command()) is None
    assert "type the server password at ssh's own prompt" in flat


# --- the assistant works the pages in a local browser (#654) ----------------

#: Labels in Steps 4 and 5 that are Tailscale's, not palaia's: its admin
#: console's key page (tailscale.com/kb/1085, checked 2026-11-26) and the two
#: Funnel settings pinned above.
_TAILSCALE_LABELS = frozenset({"Generate auth key", "Reusable", "Ephemeral", "auth key"}) | set(
    _FUNNEL_ADMIN_LABELS
)
#: Bold lead-ins that title a paragraph or item of the skill itself.
_SKILL_TITLES = frozenset(
    {
        "A browser on their computer",
        "For technical people only — a key instead of the page",
        "ChatGPT on the web",
    }
)
_EMPHASIS_RE = re.compile(r"(?<![*\w])(\*\*?)([^*\n]+?)\1(?![*\w])")


def _steps_4_and_5() -> str:
    body = _skill_body()
    return body[body.index("## Step 4") : body.index("## Step 6")]


_ONBOARDING = WEB_SRC / "routes" / "onboarding"
_COMPONENT_IMPORT_RE = re.compile(r'from "\.\./\.\./components/(\w+)"')
_COMMENT_LINE_RE = re.compile(r"^\s*(?:#|//|/?\*).*$", re.MULTILINE)


def _ui_source() -> str:
    """What the person and the assistant see on the two pages Steps 4 and 5
    walk through: the setup page the installer serves, and palaia's own
    setup (the onboarding routes and the components they import), without
    tests, stories or comments; with the text catalogs those read from."""
    files = [GET_PALAIA_PATH]
    files += [
        path
        for path in sorted(_ONBOARDING.glob("*.ts*"))
        if ".test." not in path.name and ".stories." not in path.name
    ]
    imported = {
        name
        for path in files[1:]
        for name in _COMPONENT_IMPORT_RE.findall(path.read_text(encoding="utf-8"))
    }
    files += [WEB_SRC / "components" / f"{name}.tsx" for name in sorted(imported)]
    # A component's texts live in its catalog next to it (issue 704).
    files += [
        catalog
        for name in sorted(imported)
        for catalog in sorted((WEB_SRC / "components").glob(f"{name}.messages.ts*"))
    ]
    return "\n".join(_COMMENT_LINE_RE.sub("", path.read_text(encoding="utf-8")) for path in files)


def _shows_label(label: str, source: str) -> bool:
    """The label stands on its own as a UI string: between quotes or tags, or
    alone on a line — not merely inside a longer sentence or identifier."""
    pattern = rf"(?:[\"'>]|^\s*){re.escape(label)}(?:[\"'<]|\s*$)"
    return re.search(pattern, source, re.MULTILINE) is not None


def test_every_label_the_browser_steps_name_is_on_the_page() -> None:
    """An assistant working the setup page and palaia in a browser clicks and
    fills what Steps 4 and 5 name. Each bold button or step and each italic
    field must be a label the setup page or the dashboard really shows, so
    renaming one in the UI turns this red until the skill follows."""
    prose = _INLINE_CODE_RE.sub("", _FENCE_RE.sub("", _steps_4_and_5()))
    labels = {m.group(2).strip().rstrip(".") for m in _EMPHASIS_RE.finditer(prose)}
    labels -= _TAILSCALE_LABELS | _SKILL_TITLES
    # Guard against the regex silently matching nothing.
    assert {"Connect with Tailscale", "Keep it private", "Name", "Your account"} <= labels
    source = _ui_source()
    missing = sorted(label for label in labels if not _shows_label(label, source))
    assert not missing, f"Steps 4-5 name labels no page shows: {missing}"


# --- every label in the language the page shows (#713) -----------------------

_SETUP_PAGE = DEPLOY_ROOT / "setup-page.py"
_ONBOARDING_TEXTS = _ONBOARDING / "Onboarding.messages.tsx"
_COMPONENTS = WEB_SRC / "components"

#: Each palaia label Steps 4-6 quote, and the texts that show it: a key of the
#: setup page's ``TEXT`` or of a dashboard catalog. The labels' words in every
#: language are read from there, never from here.
_LABEL_SOURCES: dict[str, tuple[tuple[Path, str], ...]] = {
    "Connect with Tailscale": ((_SETUP_PAGE, "join_button"),),
    "Cloud access": ((_SETUP_PAGE, "step_cloud"), (_ONBOARDING_TEXTS, "stepCloud")),
    "Let ChatGPT and Claude reach palaia": ((_SETUP_PAGE, "cloud_title"),),
    "Allow in Tailscale": ((_SETUP_PAGE, "cloud_allow"),),
    "Keep it private": ((_SETUP_PAGE, "cloud_skip"),),
    "Done": ((_SETUP_PAGE, "step_done"), (_SETUP_PAGE, "done_title")),
    "That code is not right.": ((_SETUP_PAGE, "wrong_code"),),
    "How you'll use palaia": ((_ONBOARDING_TEXTS, "stepGoal"),),
    "With ChatGPT and Claude": ((_ONBOARDING_TEXTS, "goalCloudTitle"),),
    "Your first memory": ((_ONBOARDING_TEXTS, "stepMemory"),),
    "Name": ((_ONBOARDING_TEXTS, "nameLabel"),),
    "What it's for": ((_ONBOARDING_TEXTS, "purposeLabel"),),
    "More options": ((_ONBOARDING_TEXTS, "moreOptions"),),
    "Your account": ((_ONBOARDING_TEXTS, "stepAccount"),),
    "Skip": ((_ONBOARDING_TEXTS, "skip"),),
    "Turn on cloud access": ((_CLOUD_STEP_TEXTS, "turnOn"),),
    "Restart palaia": ((_COMPONENTS / "RestartHub.messages.tsx", "restart"),),
    "Connect an AI app": ((_ONBOARDING_TEXTS, "stepConnect"),),
    "Add to Claude": ((_COMPONENTS / "AddToClaudeButton.messages.ts", "label"),),
    "Connected": ((_CONNECT_STEP_TEXTS, "connected"), (_CONNECT_PANEL_TEXTS, "connected")),
    # Not a button: the sentence the setup's finished step shows for bringing
    # an existing memory in, which Step 5's last question gives too (#745).
    "bring my old memory into palaia": ((_ONBOARDING_TEXTS, "migratePhrase"),),
}

#: A label as the skill writes it: bold, italic or quoted, its text optionally
#: in quotes too (a message the page shows), then the same label in the other
#: languages, all in one parenthesis and marked alike:
#: `**Skip** (de: **Überspringen**, es: **Omitir**, fr: **Passer**, it: **Salta**)`.
_TRANSLATED_RE = re.compile(
    r'(?P<m>\*\*|\*|")"?(?P<label>[^*"]+?)"?(?P=m) '
    r'\((?P<langs>[a-z]{2}: (?P=m)"?[^*"]+?"?(?P=m)(?:, [a-z]{2}: (?P=m)"?[^*"]+?"?(?P=m))*)\)'
)


def _translations(match: re.Match[str]) -> list[tuple[str, str]]:
    """The (language, text) pairs in one `_TRANSLATED_RE` match's parenthesis."""
    mark = re.escape(match["m"])
    return re.findall(rf'([a-z]{{2}}): {mark}"?([^*"]+?)"?{mark}(?:, |$)', match["langs"])


_CATALOG_LOCALE_RE = re.compile(r"^  ([a-z]{2}): \{", re.MULTILINE)
_CATALOG_TEXT_RE = re.compile(r'(\w+): "((?:[^"\\]|\\.)*)"(?=\s*[,}])')


def _setup_page_texts() -> dict[str, dict[str, str]]:
    """The setup page's ``TEXT``, per language: every key with a plain text."""
    for node in ast.parse(_SETUP_PAGE.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "TEXT" for target in node.targets
        ):
            assert isinstance(node.value, ast.Dict)
            texts: dict[str, dict[str, str]] = {}
            for lang, table in zip(node.value.keys, node.value.values, strict=True):
                assert isinstance(lang, ast.Constant) and isinstance(lang.value, str)
                assert isinstance(table, ast.Dict)
                entries = texts.setdefault(lang.value, {})
                for key, value in zip(table.keys, table.values, strict=True):
                    if isinstance(key, ast.Constant) and isinstance(value, ast.Constant):
                        if isinstance(key.value, str) and isinstance(value.value, str):
                            entries[key.value] = value.value
            return texts
    raise AssertionError("setup-page.py no longer has its TEXT table")


def _web_catalog(path: Path) -> dict[str, dict[str, str]]:
    """A dashboard catalog (``defineMessages``), per language: every key whose
    value is one plain string."""
    source = path.read_text(encoding="utf-8")
    starts = list(_CATALOG_LOCALE_RE.finditer(source))
    assert starts, f"{path.name} has no language blocks"
    catalog: dict[str, dict[str, str]] = {}
    for start, end in zip(starts, [*starts[1:], None], strict=True):
        block = source[start.end() : end.start() if end else len(source)]
        catalog[start.group(1)] = {
            key: json.loads(f'"{text}"') for key, text in _CATALOG_TEXT_RE.findall(block)
        }
    return catalog


def _label_texts(label: str) -> dict[str, set[str]]:
    """What the pages show for ``label``, per language, from its sources."""
    texts: dict[str, set[str]] = {}
    for path, key in _LABEL_SOURCES[label]:
        catalog = _setup_page_texts() if path == _SETUP_PAGE else _web_catalog(path)
        for lang, entries in catalog.items():
            assert key in entries, f"{path.name} has no plain {lang!r} text {key!r}"
            texts.setdefault(lang, set()).add(entries[key])
    return texts


def test_the_skill_names_every_label_in_each_language_the_page_shows() -> None:
    """palaia's pages follow the browser's language (#704), so the person
    sees the setup page and palaia's setup in English, German, Spanish,
    French or Italian (#718). Wherever Steps 4-6 name a palaia label, the
    skill also gives it in every other language its page has, as that page's
    catalog says it, so the assistant names what is on their screen (#713).
    A label that reads the same in a language needs no second name there."""
    body = _skill_body()
    steps = body[body.index("## Step 4") : body.index("## Per-model notes")]
    prose = " ".join(_INLINE_CODE_RE.sub("", _FENCE_RE.sub("", steps)).split())
    named: dict[str, dict[str, set[str]]] = {}
    for match in _TRANSLATED_RE.finditer(prose):
        for lang, text in _translations(match):
            named.setdefault(match["label"], {}).setdefault(lang, set()).add(text)
    translations = {text for langs in named.values() for texts in langs.values() for text in texts}
    # Every palaia label Steps 4 and 5 put in bold or italics has its sources.
    emphasis = _INLINE_CODE_RE.sub("", _FENCE_RE.sub("", _steps_4_and_5()))
    quoted = {m.group(2).strip().rstrip(".") for m in _EMPHASIS_RE.finditer(emphasis)}
    quoted -= _TAILSCALE_LABELS | _SKILL_TITLES | translations
    unlisted = sorted(quoted - set(_LABEL_SOURCES))
    assert not unlisted, f"Steps 4-5 name labels without their page's texts: {unlisted}"
    assert set(named) <= set(_LABEL_SOURCES), sorted(set(named) - set(_LABEL_SOURCES))
    for label in _LABEL_SOURCES:
        texts = _label_texts(label)
        assert texts.pop("en") == {label}, f"the page no longer says {label!r} in English"
        assert texts, f"{label!r} has no other language to check"
        for lang, shown in texts.items():
            given = named.get(label, {}).get(lang, set())
            if shown == {label}:
                assert not given, f"{label!r} reads the same in {lang!r}; the skill says {given}"
                continue
            assert len(shown) == 1, f"the pages show {label!r} in {lang!r} as {sorted(shown)}"
            assert given == shown, (
                f"the skill names {label!r} in {lang!r} as {sorted(given)}; "
                f"the page shows {sorted(shown)}"
            )
            # Every place that names it, not one of them.
            plain = re.escape(label)
            places = re.findall(rf'(?:\*\*|\*|")"?{plain}"?(?:\*\*|\*|")(?: \(([^()]*)\))?', prose)
            assert places, f"Steps 4-6 no longer name {label!r}"
            assert all(re.search(rf"(?:^|, ){lang}: ", place) for place in places), (
                f"a place in Steps 4-6 names {label!r} without its {lang!r} text"
            )


def test_the_browser_paragraph_leaves_every_secret_to_the_person() -> None:
    """With a browser on their computer the assistant fills only what is not
    secret and stops at every sign-in; a vendor's cloud browser is ruled out
    because it cannot reach the private network the dashboard lives on."""
    step4 = " ".join(_steps_4_and_5().split())
    start = step4.index("**A browser on their computer.**")
    paragraph = step4[start : step4.index("1. ", start)]
    assert "built-in browser" in paragraph and "Claude in Chrome" in paragraph
    assert "browser extension" in paragraph
    assert "cloud: it cannot reach their private network" in paragraph
    for sign_in in ("Tailscale's login", "palaia's password", "sign-in after the restart"):
        assert sign_in in paragraph, f"the browser paragraph no longer stops at {sign_in!r}"
    assert "they type it, you never do" in paragraph
    assert "Without such a browser, ask what the page shows" in paragraph


# --- questions before the install: cloud access only (#684), user name (#686)


def test_step2_asks_only_whether_apps_on_the_internet_reach_palaia() -> None:
    """palaia connects every app on every device, so which app or plan someone
    uses changes nothing in the install (#684). Step 2 asks one question,
    cloud access, recommended yes; the app and the ChatGPT plan come up only
    when an app is connected in Step 5."""
    body = _skill_body()
    step2 = " ".join(body[body.index("## Step 2") : body.index("### Step 2a")].split())
    assert "so ask about neither" in step2
    assert '"Should your AI apps on the internet reach palaia? I recommend yes."' in step2
    assert "**Private only** is the opt-out" in step2
    step5 = " ".join(body[body.index("## Step 5") : body.index("## Step 6")].split())
    assert "first the one you run in (you know it" in step5
    assert "Ask the ChatGPT plan only when connecting ChatGPT" in step5
    # The plan limits, and the only plan question, live in Step 5 alone.
    assert body.count("help.openai.com") == step5.count("help.openai.com") == 1


def test_step3_asks_the_user_name_as_free_text_and_uses_it_everywhere() -> None:
    """#686: the user name is a plain question with root as the default, or a
    confirmation of what the person's ssh config already says — never a
    choice box. Every login line then uses that name; only the technical
    key-file fallback, which writes to /root, says it needs root."""
    step3 = " ".join(_step3().split())
    assert "(no choice list)" in step3
    assert "`~/.ssh/config`" in step3
    assert '"Which user name did your provider give you? If none, it is root."' in step3
    assert "never guess one" in step3
    root_lines = [lit for lit in _quoted_literals(_skill_body()) if "root@<address>" in lit]
    assert root_lines and all(".palaia-tskey" in line for line in root_lines), root_lines
    assert "as root (another" in " ".join(_skill_body().split())


def test_step3b_runs_the_shipped_key_script_and_shows_only_a_password_window() -> None:
    """#685, #700: with a password, the assistant runs one line itself, the
    line setup-key.sh documents in its header (get.palaia.ai/key serves that
    file from main, palaia-website's middleware), and the person sees only
    the password window it opens, after the app's own question whether the
    assistant may run a command, which the skill prepares them for. Only when
    the script says no window can be shown, or none showed, does the person
    get the line with a Run button (3c), then with the script's switch that
    skips the windows. Each message the skill reacts to is one the script
    prints, so rewording one there turns this red until the skill follows;
    the script prints them in German on a German computer (#700), so the
    skill names each in German too."""
    step3 = _step3()
    b = step3[step3.index("**3b") : step3.index("**On Windows**")]
    fences = [line for line in _quoted_literals(b) if not line.startswith("ssh ")]
    assert fences == ["curl -fsSL https://get.palaia.ai/key | bash -s <user>@<address>"]
    script = (DEPLOY_ROOT / "setup-key.sh").read_text(encoding="utf-8")
    assert "#   curl -fsSL https://get.palaia.ai/key | bash -s <user>@<address>" in script
    assert "SSH_ASKPASS" not in b and "read -rsn1" not in b
    flat = " ".join(b.split())
    assert "Run this line yourself" in flat
    # Claude's Manual mode and Codex outside its sandbox ask before the
    # command runs; the person hears that before the window.
    assert (
        'Say "If your app asks whether I may run a command, allow it. Then a palaia password '
        'window opens: type your server password there and click OK."'
    ) in flat
    assert "(Codex: outside its sandbox)" in flat
    for message, german in (
        ("Key added", "Schlüssel wurde hinzugefügt"),
        ("No password was given", "Kein Passwort eingegeben"),
        ("No password window can be shown here", "kein Passwortfenster"),
    ):
        assert f'"{message}" (de: "{german}")' in flat, f"3b no longer reacts to {message!r}"
        assert message in script, f"setup-key.sh no longer prints {message!r}"
        assert german in script, f"setup-key.sh no longer prints {german!r}"
    # A window that opened where nobody saw it also ends in "No password was
    # given"; offering it again would loop, so that goes to 3c too.
    assert (
        '"No password was given" (de: "Kein Passwort eingegeben"): offer it again if the '
        "window showed, else 3c."
    ) in flat
    assert '"No password window can be shown here" (de: "kein Passwortfenster"): 3c.' in flat
    # The Run button comes only in 3c; 3b itself shows the person no line to run.
    assert "Click Run" not in flat
    c = " ".join(step3[step3.index("**3c") : step3.index("**3d")].split())
    assert c.startswith(
        "**3c — No password window, or not on their computer.** On their computer, with a Run "
        "button or a terminal inside the chat"
    )
    assert (
        "show 3b's line with `PALAIA_KEY_TERMINAL=1` before `bash`: \"Click Run, type your "
        'server password, press Enter."'
    ) in c
    assert '[ "${PALAIA_KEY_TERMINAL:-}" != 1 ]' in script
    assert "never their own terminal" in c
    # The window closes by itself before the ten minutes the skill allows.
    assert "allowing ten minutes" in flat
    assert "WINDOW_SECONDS=300" in script


# --- securing a new server (#823) ---------------------------------------------


def _securing() -> str:
    body = _skill_body()
    return body[body.index("### Securing a new server") : body.index("## Step 4")]


def test_the_check_decides_and_a_new_server_is_secured_only_after_one_question() -> None:
    """The verdicts the skill reacts to are the ones the check's `server:`
    line prints; only `new` gets the question, `not sure` becomes new only
    on a yes, and a server set up before keeps SSH, firewall, accounts and
    updates."""
    flat = " ".join(_securing().split())
    installer = GET_PALAIA_PATH.read_text(encoding="utf-8")
    assert 'echo "palaia check: server: $(server_line)"' in installer
    for verdict, printed in (
        ("new", 'echo "new — only SSH'),
        ("not sure", 'echo "not sure — '),
        ("already set up", 'echo "already set up — '),
        ("secured by palaia", 'echo "secured by palaia: '),
        ("securing started", 'echo "securing started and not finished'),
    ):
        assert f"**{verdict}:**" in flat, verdict
        assert printed in installer, printed
    assert (
        '"This server is new, and right now anyone on the internet can try to guess its '
        "password. I recommend securing it: your own login with a key from this computer "
        "and a password you choose, password logins switched off, automatic security "
        "updates, and a firewall that lets in only SSH and your private Tailscale network. "
        "Your provider's login stays, with your key. Shall I secure the server?\""
    ) in flat
    # Without a key (no shell on their computer) it promises only what that
    # path does: password login stays (#823, product owner 2026-12-10).
    assert (
        'No shell on their computer (no key): "This server is new, and right now anyone on '
        "the internet can try to guess its password. I recommend securing it as far as I can "
        "from here: automatic security updates, blocking addresses that keep guessing, and a "
        "firewall that lets in only SSH and your private Tailscale network. Password login "
        'stays until we finish this from a computer with a terminal. Shall I secure the server?"'
    ) in flat
    assert "ask once" in flat
    assert "Only a yes makes it new." in flat
    assert "change nothing of its SSH, firewall, accounts or updates" in flat
    assert "fixed only when they ask" in flat
    # 3d sends the assistant here before the installer line.
    step3 = " ".join(_step3().split())
    assert '**Its `server:` line:** "Securing a new server" below, before the installer' in step3


def test_securing_runs_the_installers_steps_in_order() -> None:
    """Own login and key first, then prepare, the password, the key login,
    the install, key only and a second key login; only then the question
    whether SSH stays reachable, and only to close it a login over Tailscale,
    close, a second check and confirm. Each step is one the installer runs."""
    securing = _securing()
    literals = _quoted_literals(securing)
    prepare = (
        "curl -fsSL https://get.palaia.ai | PALAIA_HARDEN=prepare PALAIA_HARDEN_USER=<account> "
        'PALAIA_HARDEN_KEY="<key>" sh'
    )
    password = (
        "curl -fsSL https://get.palaia.ai/key | bash -s <user>@<address> --password <account>"
    )
    keyonly = "curl -fsSL https://get.palaia.ai | PALAIA_HARDEN=keyonly sh"
    close = "curl -fsSL https://get.palaia.ai | PALAIA_HARDEN=close sh"
    confirm = "curl -fsSL https://get.palaia.ai | PALAIA_HARDEN=confirm sh"
    order = [
        "<account>",
        prepare,
        password,
        "<account>@<address>",
        keyonly,
        "Should your server stay reachable",
        "Only to close it",
        "tailscale ip -4",
        "<account>@<tailnet-ip>",
        close,
        confirm,
    ]
    positions = [securing.index(item) for item in order]
    assert positions == sorted(positions), list(zip(order, positions, strict=True))
    assert prepare in literals and password in literals
    flat = " ".join(securing.split())
    assert f"run `{keyonly}` and check 3a's line as `<account>@<address>` again" in flat
    assert flat.index(f"`{close}`, check again") < flat.index(f"`{confirm}`")
    assert "never the setup key" in flat
    installer = GET_PALAIA_PATH.read_text(encoding="utf-8")
    for step in ("prepare", "keyonly", "close", "confirm"):
        assert f"        {step}) harden_{step} ;;" in installer, step
    script = (DEPLOY_ROOT / "setup-key.sh").read_text(encoding="utf-8")
    assert f"#   {password}" in script
    assert "Password set for" in script and "gesetzt" in script
    # After close the public address no longer answers SSH; a failed check
    # waits for the installer's own undo, never a fix by hand.
    assert "which every login uses from now on" in flat
    assert "touch nothing, SSH reopens by itself within 10 minutes" in flat
    assert "HARDEN_UNDO_SECONDS=600" in installer
    # Review of #823, finding 4: the person's own account has sudo only
    # with its password, which no step can type; every step and the install
    # run through the provider's login, theirs only after setup.
    assert (
        "every step and the install run through the checked login of `<user>`" in flat
        and "their own login only after setup, as its `sudo` asks its password" in flat
    )
    assert "then install through `<user>` (3d, Step 4)" in flat
    assert f"`{confirm}` through `<user>`'s login at `<tailnet-ip>`" in flat


def test_whether_ssh_stays_reachable_is_asked_once_with_keeping_it_recommended() -> None:
    """#823 item 5, product owner 2026-12-10: the person decides; no opinion
    or no idea keeps SSH reachable by key, their way in when Tailscale
    fails. keyonly leaves SSH in the firewall; only close takes it out."""
    flat = " ".join(_securing().split())
    assert (
        'ask once: "Should your server stay reachable over the internet with your key, or '
        "only through your private Tailscale network? I recommend keeping it reachable with "
        'your key: if Tailscale ever fails, your key still gets you in." No opinion or not '
        "sure: keep."
    ) in flat
    installer = GET_PALAIA_PATH.read_text(encoding="utf-8")
    assert "harden_set ssh internet" in installer
    assert "so ${user}'s key is the way in even when Tailscale fails" in installer


def test_without_a_key_only_prepare_runs_and_password_login_stays() -> None:
    """#823, product owner 2026-12-10: without a key (no shell on the
    person's computer) the server gets updates, fail2ban and the firewall;
    password login stays, no step closes anything, and no provider console
    is assumed anywhere in the guide's securing."""
    securing = _securing()
    flat = " ".join(securing.split())
    without = flat[flat.index("**Without a key**") : flat.index("**Closing summary**")]
    assert "(no shell on their computer: 3c, or the setup file without `<key>`)" in without
    assert "`curl -fsSL https://get.palaia.ai | PALAIA_HARDEN=prepare sh`" in without
    assert "No other step." in without
    assert "web console" not in flat
    installer = GET_PALAIA_PATH.read_text(encoding="utf-8")
    assert "SSH keeps password login for now" in installer
    assert "PALAIA_HARDEN_USER and PALAIA_HARDEN_KEY go together" in installer


def test_the_closing_summary_says_how_to_get_in_and_what_a_no_means() -> None:
    """#823 item 7: what was secured, how to log in (account and key, over
    the internet or only over Tailscale, as they chose), the way back in if
    Tailscale fails (their key if SSH stayed open; if closed, Tailscale and
    only a console the provider really offers); without a key, plainly that
    password guessing goes on and the offer to finish later; after a no,
    that the server stays open and what that means."""
    flat = " ".join(_securing().split())
    summary = flat[flat.index("**Closing summary**") :]
    for part in (
        "what was secured",
        # True for a provider's root too, which keeps its key login (#13).
        "password logins off, root's included",
        "`ssh <account>@<address>` with this computer's key, or, if they closed SSH, only "
        "over Tailscale (`ssh <account>@<tailnet-ip>`)",
        "If Tailscale fails: SSH kept: their key over the internet is the way in; SSH closed: "
        "Tailscale is the only way in that setup checked, plus a console or rescue system "
        "only where their provider offers one.",
        "Without a key: updates, the firewall and the blocking of password guessers are on, "
        "but anyone on the internet can still try to guess the password; offer to finish the "
        "securing later from a computer with a terminal.",
        "the server stays open to the internet, where anyone can keep trying passwords on "
        "its login",
    ):
        assert part in summary, part
    body = " ".join(_skill_body().split())
    assert 'give the closing summary of "Securing a new server"' in body


def test_the_setup_file_carries_the_same_choice() -> None:
    """Step 2a asks the same question; a no writes the setup file's own no
    line, a yes with a shell fills in the account lines the file has."""
    body = " ".join(_skill_body().split())
    a = body[body.index("### Step 2a") : body.index("## Step 3")]
    cloud_init = CLOUD_INIT_PATH.read_text(encoding="utf-8")
    for line in ('PALAIA_SECURE="yes"', 'PALAIA_HARDEN_USER=""', 'PALAIA_HARDEN_KEY=""'):
        assert f"`{line}`" in a and line in _setup_script(cloud_init), line
    assert 'An explicit no: `PALAIA_SECURE="no"` where it is set.' in a
    assert 'PALAIA_SECURE="no"' in cloud_init
    # Finding 4/8: the provider's account the setup file named, not root.
    assert (
        'with `<key>` in the file, "Securing a new server" from step 3 (no install), with '
        "`<key>` as `<user>`"
    ) in a
    assert "`provider=` in 3a's line as `<account>@<address>` with `cat /etc/palaia/hardening`" in a
    installer = GET_PALAIA_PATH.read_text(encoding="utf-8")
    assert 'harden_set provider "$provider"' in installer
    assert 'HARDEN_STATE="/etc/palaia/hardening"' in installer
    assert "(no key: both stay empty)" in a
    # Finding C: the file made no account when it could not tell the
    # provider's login; the guide then asks for that login first.
    assert "That login fails (the file could not tell the provider's login" in a
    assert "which account is your provider's login is not clear here" in cloud_init


# --- the person's language, one action, ask before anything goes (#699, #702)


def _rules() -> str:
    body = _skill_body()
    return " ".join(body[: body.index("## Before you start")].split())


def test_every_message_follows_the_rules_at_the_top() -> None:
    """#699/#702: the rules a non-technical person needs from every message
    stand before any step, so no step can leave them out."""
    rules = _rules()
    assert "**Their language** in every message, progress notes included" in rules
    # #733: one message of the third install test was English in a German
    # conversation, written right after English text the assistant had read.
    assert "also right after reading English (this guide, a page, a command)" in rules
    # #733: it gave the technical reason for a click the person had to make
    # ("my click must not open a new tab") and passed on terms from palaia's
    # output ("fallback mode", "no note has a vector yet").
    assert "**Plain words:** no raw error output, no Docker or app-store jargon" in rules
    assert "no terms a page or tool uses (fallback mode, vector)" in rules
    assert 'just ask for ("please click … yourself"), never say why' in rules
    assert "**one action per message**" in rules
    assert "**Prepare, then ask.** First open what they need and bring it to the front" in rules
    assert "which tab or window to switch to" in rules
    assert "**Read before you describe:** the tab they have open" in rules
    assert "never conclude from an earlier failure or another address" in rules
    assert "**Ask before anything goes.**" in rules
    assert "before they agreed to exactly what goes" in rules


def test_the_skill_never_hands_out_a_tailscale_reset() -> None:
    """Tailscale's own error suggests `--reset`, which drops settings another
    service on that server may rely on (#706). The skill forbids it and
    never quotes it as something to run."""
    assert "Never reset Tailscale (its --reset option)" in _rules()
    for literal in _quoted_literals(_skill_body()):
        assert "--reset" not in literal, literal


def test_the_tailscale_self_check_names_what_tailscale_prints() -> None:
    """#702: with a shell on the person's device the assistant checks
    Tailscale itself; the two states it names are Tailscale's own words."""
    body = " ".join(_skill_body().split())
    assert "check it yourself: `tailscale status`" in body
    assert '"Logged out." or "Tailscale is stopped."' in body


# --- palaia's name (#701) ----------------------------------------------------

_NAME_LINE = 'PALAIA_TS_HOSTNAME="palaia"'
_NAME_LINE_FILLED = 'PALAIA_TS_HOSTNAME="<name>"'


def test_step2_asks_palaias_name_once() -> None:
    """A new server is named in Step 2; an existing one only after the check,
    which shows whether it is on a tailnet already and keeps that name — and
    then the person hears why a name they gave is not used. A name they gave
    already, also as the server's "hostname", is used without asking again:
    the decision in #701, which the assistant of the third install test still
    missed when the person wrote "Hostname: mcp" (#733)."""
    body = " ".join(_skill_body().split())
    step2 = body[body.index("## Step 2") : body.index("### Step 2a")]
    assert '"What should palaia be called in your network? Without a preference: palaia."' in step2
    assert (
        'A name they gave already, also as the server\'s "hostname", is it: use it and never '
        'ask again. Else ask: "What should palaia be called'
    ) in step2
    assert "(an existing server: in 3d, after the check)" in step2
    step3 = " ".join(_step3().split())
    assert "palaia's name if given, and their Step 2 choice" in step3
    d = step3[step3.index("**3d") :]
    named = d.index(
        "**Already on a Tailscale network:** it keeps the name the check shows (other services"
        " use it): ask none, say why a name they gave is unused. Else Step 2's name: theirs, or"
        " ask."
    )
    assert d.index("PALAIA_CHECK=1 sh") < named < d.index("PALAIA_TS_HOSTNAME=<name> sh")


def test_the_installer_line_carries_the_name_and_the_installer_reads_it() -> None:
    lines = [lit for lit in _quoted_literals(_step3()) if "PALAIA_TS_HOSTNAME=<name>" in lit]
    assert lines == [
        "ssh -t <user>@<address> 'curl -fsSL https://get.palaia.ai | PALAIA_TS_HOSTNAME=<name> sh'",
        "curl -fsSL https://get.palaia.ai | PALAIA_TS_HOSTNAME=<name> sh",
    ], lines
    assert 'HOSTNAME_TS="${PALAIA_TS_HOSTNAME:-palaia}"' in GET_PALAIA_PATH.read_text(
        encoding="utf-8"
    )


def test_no_command_on_the_server_carries_the_setup_code() -> None:
    """#1131, the skill's side of #1093: a command's words are the server
    process's arguments, which every user of the server can read while the
    install runs. So no line the skill runs there sets the setup code: the
    installer makes it and shows it, and the person hears it from that. Only
    the setup file (2a), which no process list shows, carries one."""
    body = _skill_body()
    on_the_server = [
        lit for lit in _quoted_literals(body) if re.search(r'PALAIA_SETUP_CODE=(?!")', lit)
    ]
    assert on_the_server == [], on_the_server
    flat = " ".join(body.split())
    assert "For the setup file (2a), make one up" in flat
    assert "On an existing server (Step 3) the installer makes it and shows it." in flat
    assert (
        "Run it with palaia's name, never a setup code: the installer makes one, and a code in "
        "the line is readable by every user of the server."
    ) in flat
    assert "within five they show the page's `Open` address and `Code`; tell them at once." in flat
    # A new code each run of the installer line, the same one from the setup file.
    assert "installer line again (it shows a new code)" in flat
    # The installer makes a code when it is given none (test_setup_page.py
    # checks the page prints it); an unset variable reaches the page empty.
    installer = GET_PALAIA_PATH.read_text(encoding="utf-8")
    assert 'os.environ.get("PALAIA_SETUP_CODE", "").strip() or new_code()' in installer
    assert 'export PALAIA_SETUP_CODE="${PALAIA_SETUP_CODE:-}"' in installer


@pytest.mark.parametrize(
    ("cloud_init_says", "provider"),
    [("ubuntu", "ubuntu"), (None, "")],
    ids=["cloud-init names the default user", "cloud-init has no answer"],
)
def test_the_setup_file_name_edit_reaches_the_installer(
    tmp_path: Path, cloud_init_says: str | None, provider: str
) -> None:
    """Step 2a's name edit, applied to the real file in both places, changes
    those two lines only, and the setup script hands the name to the
    installer (run here with the download stubbed).

    The script also asks the machine for its provider's account (``cloud-init``
    and ``getent``); both are stubbed too, so the test runs the same on every
    machine and never starts the real cloud-init."""
    literals = _quoted_literals(_skill_body())
    assert _NAME_LINE in literals and _NAME_LINE_FILLED in literals
    template = CLOUD_INIT_PATH.read_text(encoding="utf-8")
    filled = _substitute(template, "K7QM-R2XD-9FTP").replace(
        _NAME_LINE, _NAME_LINE_FILLED.replace("<name>", "work-hub")
    )
    assert yaml.safe_load(filled) is not None
    changed = [
        old
        for old, new in zip(template.splitlines(), filled.splitlines(), strict=True)
        if old != new and _CODE_LINE not in old
    ]
    assert len(changed) == 2 and all(_NAME_LINE in old for old in changed), changed

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    curl = bin_dir / "curl"
    # The stub "downloads" an installer that only reports what it was given.
    curl.write_text(
        '#!/bin/sh\nwhile [ "$#" -gt 0 ]; do [ "$1" = "-o" ] && out="$2"; shift; done\n'
        "printf '%s\\n' 'echo \"name=${PALAIA_TS_HOSTNAME:-}\"' "
        '\'echo "provider=${PALAIA_HARDEN_PROVIDER:-}"\' > "$out"\n',
        encoding="utf-8",
    )
    curl.chmod(0o755)
    cloud_init = bin_dir / "cloud-init"
    cloud_init.write_text(
        f"#!/bin/sh\necho {cloud_init_says}\n" if cloud_init_says else "#!/bin/sh\nexit 1\n",
        encoding="utf-8",
    )
    cloud_init.chmod(0o755)
    # Accounts: the default user exists; besides it one person's account, so a
    # missing answer from cloud-init is "not clear", not "no person at all".
    getent = bin_dir / "getent"
    getent.write_text(
        '#!/bin/sh\n[ "$1" = passwd ] || exit 2\n'
        'if [ -n "$2" ]; then [ "$2" = ubuntu ] && echo "ubuntu:x:1000:1000::/home/ubuntu:/bin/sh"'
        " || exit 2; exit; fi\n"
        'echo "root:x:0:0::/root:/bin/sh"\necho "ubuntu:x:1000:1000::/home/ubuntu:/bin/sh"\n',
        encoding="utf-8",
    )
    getent.chmod(0o755)
    script = _setup_script(filled).replace("/opt/palaia/", f"{tmp_path}/")
    path = tmp_path / "setup.sh"
    path.write_text(script, encoding="utf-8")
    result = subprocess.run(
        ["sh", str(path)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        env={"PATH": f"{bin_dir}:/usr/bin:/bin"},
    )
    assert result.returncode == 0, result.stderr
    assert "name=work-hub" in result.stdout
    assert f"provider={provider}" in result.stdout


# --- look first: update or start fresh, other services (#706) ---------------


def test_step3_checks_the_server_before_it_installs() -> None:
    """The check line comes before the installer line, starting fresh needs a
    yes to exactly that, and a firewall is never switched on unasked."""
    step3 = _step3()
    flat = " ".join(step3.split())
    check = "curl -fsSL https://get.palaia.ai | PALAIA_CHECK=1 sh"
    install = "curl -fsSL https://get.palaia.ai | PALAIA_TS_HOSTNAME=<name> sh"
    assert check in _quoted_literals(step3)
    # In 3d, the check's own line comes before the installer's own line.
    d = step3[step3.index("**3d") :]
    assert d.index(f"\n{check}\n") < d.index(f"\n{install}\n")
    assert (
        "\"Update palaia (keeps everything) or start fresh (deletes palaia's memories, "
        'settings and account; a backup file comes first)?"' in flat
    )
    assert "`PALAIA_FRESH=1` only after a yes to exactly that" in flat
    assert "they keep running unchanged and palaia moves aside" in flat
    assert "add its `options:` line to the installer line" in flat
    assert "Never add `PALAIA_FIREWALL=on` there without asking" in flat
    # What the skill tells the assistant to read is what the check prints.
    installer = GET_PALAIA_PATH.read_text(encoding="utf-8")
    assert 'echo "palaia check: options: ' in installer
    assert "other services: as before" in installer


def test_a_taken_port_is_answered_with_the_port_the_installer_names() -> None:
    body = " ".join(_skill_body().split())
    step6 = body[body.index("## Step 6") :]
    assert "`is used by` — another program holds palaia's port" in step6
    assert "never stop the other program" in step6
    assert "`WARNING: other services`" in step6
    installer = GET_PALAIA_PATH.read_text(encoding="utf-8")
    assert "is used by" in installer and "WARNING: other services" in installer


# --- one address, the person's browser, the Claude app (#704, #705) ---------


def test_step5_keeps_one_address_and_suggests_the_usual_browser() -> None:
    body = " ".join(_skill_body().split())
    step5 = body[body.index("## Step 5") : body.index("## Step 6")]
    assert "keep to that one address" in step5
    assert "Suggest their usual browser for it, whose password manager saves a strong" in step5
    assert "the same address there resumes at this step" in step5
    steps4 = body[body.index("## Step 4") : body.index("## Step 5")]
    assert "The setup code goes into the page's field, never the address bar" in steps4
    assert "never reload a page that has moved on" in steps4


def test_the_claude_app_connects_with_the_button_or_the_exact_address() -> None:
    body = " ".join(_skill_body().split())
    step5 = body[body.index("## Step 5") : body.index("## Step 6")]
    # The button's German name sits between these two (#713).
    assert (
        "The Claude app (desktop, phone, claude.ai) uses the prefilled **Add to Claude** " in step5
    )
    assert "button, or the exact address the page shows, copied; never type one." in step5


# --- the setup page reported at once, the test result as a block (#733) -----

#: The setup page's banner in get-palaia.sh: the address to open and the code.
_BANNER_LINE_RE = re.compile(r'^\s*f"(   (?:Open|Code)   [^"]*?)\\n"$', re.MULTILINE)

#: Stands in for the login to the server: checks it got the installer line as
#: its remote command, prints what the installer would, then marks its end.
_FAKE_LOGIN = """\
import json, os, sys, time
assert sys.argv[-1].startswith("curl -fsSL https://get.palaia.ai | "), sys.argv
for pause, line in json.loads(os.environ["FAKE_OUTPUT"]):
    time.sleep(pause)
    print(line, flush=True)
open(os.environ["FAKE_ENDED"], "w").close()
"""


def _install_wait_lines() -> list[str]:
    """The two lines 3d runs as one command: the installer in the background
    with its output in a file, then a bounded wait for the setup page."""
    step3 = _step3()
    d = step3[step3.index("**3d") :]
    fences = [fence for fence in _FENCE_RE.findall(d) if "~/.palaia-setup/install.log" in fence]
    assert len(fences) == 1, "3d no longer runs the installer with its output in a file"
    return [line for line in fences[0].splitlines() if line.strip()]


def _installer_output(code: str, address: str) -> dict[str, str]:
    """The lines the wait reacts to, as get-palaia.sh prints them."""
    installer = GET_PALAIA_PATH.read_text(encoding="utf-8")
    banner: dict[str, str] = {}
    for line in _BANNER_LINE_RE.findall(installer):
        filled = (
            line.replace("{public_address()}", address)
            .replace("{args.port}", "8420")
            .replace("{code}", code)
        )
        assert "{" not in filled, f"the setup page's banner line {line!r} changed its shape"
        banner[filled.split()[0]] = filled
    assert set(banner) == {"Open", "Code"}, f"the setup page's banner changed: {banner}"
    assert 'log()  { echo "palaia: $*"; }' in installer
    assert 'err()  { echo "palaia: ERROR: $*" >&2; }' in installer
    done = re.search(r'log "(done ✓  Open \$\{URL\}[^"]*)"', installer)
    failed = re.search(r'die "(the setup page closed without joining[^"]*)"', installer)
    assert done and failed, "the installer's last line or its failure line changed"
    return {
        **banner,
        "done": "palaia: " + done.group(1).replace("${URL}", "http://palaia/"),
        "failed": "palaia: ERROR: " + failed.group(1),
    }


@dataclass(frozen=True)
class _WaitRun:
    stdout: str
    seconds: float
    pauses: int
    installer_ended: bool
    log: Path


def _run_install_wait(
    shell: str,
    where: Path,
    output: list[tuple[float, str]],
    *,
    umask: int = 0o022,
    setup_dir_mode: int | None = None,
) -> _WaitRun:
    """Run 3d's two lines as one command in ``shell``, with a temporary HOME,
    the fake login in place of ``<login>`` and the installer line in place of
    ``<line>``. Each ``sleep`` of the wait is counted and cut to 0.02 s. The
    shell starts with ``umask`` (the usual 022 by default); ``setup_dir_mode``
    makes ``~/.palaia-setup`` exist beforehand with that mode."""
    where.mkdir(parents=True)
    home, bin_dir = where / "home", where / "bin"
    home.mkdir()
    bin_dir.mkdir()
    if setup_dir_mode is not None:
        (home / ".palaia-setup").mkdir()
        (home / ".palaia-setup").chmod(setup_dir_mode)
    login = bin_dir / "fake-login"
    login.write_text(f"#!{sys.executable}\n{_FAKE_LOGIN}", encoding="utf-8")
    login.chmod(0o755)
    real_sleep = shutil.which("sleep")
    assert real_sleep
    pause = bin_dir / "sleep"
    pause.write_text(f'#!/bin/sh\necho . >> "$PAUSES"\nexec {real_sleep} 0.02\n', encoding="utf-8")
    pause.chmod(0o755)
    line = "curl -fsSL https://get.palaia.ai | PALAIA_TS_HOSTNAME=palaia sh"
    script = (
        "\n".join(_install_wait_lines())
        .replace("<login>", shlex.quote(str(login)))
        .replace("<line>", line)
    )
    ended, pauses = where / "ended", where / "pauses"
    env = {
        "HOME": str(home),
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        "FAKE_OUTPUT": json.dumps(output),
        "FAKE_ENDED": str(ended),
        "PAUSES": str(pauses),
    }
    start = time.monotonic()
    proc = subprocess.Popen(
        [shell, "-c", script],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
        umask=umask,
    )
    try:
        stdout, _ = proc.communicate(timeout=60)
        seconds = time.monotonic() - start
        installer_ended = ended.exists()
    finally:
        # The installer may still "run" in the background, as on a real server.
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    count = len(pauses.read_text().splitlines()) if pauses.exists() else 0
    return _WaitRun(stdout, seconds, count, installer_ended, home / ".palaia-setup" / "install.log")


_SHELLS = [shell for shell in ("sh", "bash", "zsh") if shutil.which(shell)]


@pytest.mark.parametrize("shell", _SHELLS)
def test_the_installer_is_never_waited_on_to_its_end(tmp_path: Path, shell: str) -> None:
    """#733 (Blocker): the installer ends only after setup on its page, so an
    assistant that waited for it, or left it in its tool's background and
    ended its turn, never told the person the address and code. 3d's lines
    run it in the background into a file and return as soon as the page's
    banner is there, long before the installer ends; equally when there is
    no page (already on a tailnet), on an error, and after at most 60 pauses
    of five seconds when nothing comes. Plain shell, so any assistant can."""
    out = _installer_output("K7QM-R2XD-9FTP", "203.0.113.7")

    page = _run_install_wait(
        shell,
        tmp_path / "page",
        [
            (0.2, "palaia: installing Docker ..."),
            (
                0.2,
                "palaia: starting the setup page (it closes itself once nothing has happened "
                "on it for 30 minutes) ...",
            ),
            (0.0, "  ============================================================"),
            (0.0, out["Open"]),
            (0.0, out["Code"]),
            (30.0, out["done"]),
        ],
    )
    assert page.seconds < 15 and not page.installer_ended, page
    assert out["Open"] in page.stdout and out["Code"] in page.stdout, page.stdout
    assert out["done"] not in page.stdout
    # The time it showed, for "the setup page has been ready since <time>".
    assert re.search(r"^\d\d:\d\d$", page.stdout, re.MULTILINE), page.stdout
    assert page.pauses < 60 and page.log.is_file(), page

    joined = _run_install_wait(
        shell,
        tmp_path / "joined",
        [(0.2, "palaia: already on a tailnet, skipping the join."), (0.2, out["done"])],
    )
    assert joined.installer_ended and out["done"] in joined.stdout, joined
    assert joined.pauses < 60, joined

    failed = _run_install_wait(shell, tmp_path / "failed", [(0.2, out["failed"])])
    assert out["failed"] in failed.stdout and failed.pauses < 60, failed

    silent = _run_install_wait(shell, tmp_path / "silent", [(30.0, out["done"])])
    assert silent.pauses == 60 and not silent.installer_ended, silent


@pytest.mark.parametrize("shell", _SHELLS)
@pytest.mark.parametrize("setup_dir_mode", [None, 0o755])
def test_the_setup_code_in_the_log_is_readable_only_by_the_person(
    tmp_path: Path, shell: str, setup_dir_mode: int | None
) -> None:
    """#1177: with a key of their own (3a), 3d can be the first to create
    ``~/.palaia-setup``. Under the usual umask 022 the folder came out 0755 and
    ``install.log``, which holds the setup page's address and its still valid
    code, 0644: readable by every other user of the computer who can pass the
    home folder (a Mac's home is open to its ``staff`` group). The lines make
    the folder 0700, also when it already exists more open, and a new log
    0600, before the login starts."""
    out = _installer_output("K7QM-R2XD-9FTP", "203.0.113.7")
    run = _run_install_wait(
        shell,
        tmp_path / "run",
        [(0.0, out["Open"]), (0.0, out["Code"]), (30.0, out["done"])],
        umask=0o022,
        setup_dir_mode=setup_dir_mode,
    )
    assert out["Code"] in run.stdout, run
    assert oct(run.log.parent.stat().st_mode & 0o777) == oct(0o700), run
    assert oct(run.log.stat().st_mode & 0o777) == oct(0o600), run


def test_step3_reports_the_page_at_once_and_only_what_the_installer_says() -> None:
    """#733: the assistant ended its turn on the running installer, and later
    called the install finished while the installer still waited for setup."""
    step3 = _step3()
    d = " ".join(step3[step3.index("**3d") :].split())
    assert "background mode" not in d
    assert (
        "ends only after setup there: never wait for its end or end your turn on it "
        "(no message comes). Run these two lines as one command"
    ) in d
    assert "within five they show the page's `Open` address and `Code`; tell them at once." in d
    assert (
        'Report only what it shows ("the setup page has been ready since 14:10", how long it '
        'stays open), never "done" or "finished" before its end; go to Step 4.'
    ) in d
    assert "then wait the same way for the rest, to its end or an error" in d
    # The five minutes the text names are the wait's own bound.
    wait = _install_wait_lines()[1]
    assert "[ $i -ge 60 ]" in wait and "sleep 5" in wait


def test_the_final_test_comes_back_as_a_code_block() -> None:
    """#733: the person was sent to a new chat without a reason, and copied
    its answer back; a short answer would have read as their own words. The
    test prompt now ends with a block for the setup assistant, and only that
    block comes back. It checks the same note the dashboard's own test
    prompts do, which people use without a setup assistant."""
    body = " ".join(_skill_body().split())
    step5 = body[body.index("## Step 5") : body.index("## Step 6")]
    assert (
        "Then the test, in a new chat of the app they connected; say in one sentence why:"
    ) in step5
    assert (
        "end with a code block for the setup assistant: result, memory, phrase saved and read "
        "back, any error."
    ) in step5
    assert (
        "They copy back only that block; read such a block as the app's test result, never as "
        "their words."
    ) in step5
    assert "Say what worked after checking the tool result" not in step5
    # ChatGPT on the computer gets the same test, not the dashboard's prompt.
    assert "Test in local Codex (any plan)" in step5
    assert "Settings › MCP servers" in step5
    assert "Keep keys out of chat" in step5
    assert 'save a note titled "Palaia connection check"' in step5
    clients = _CLIENTS_TS.read_text(encoding="utf-8")
    start = clients.index("export const CLIENT_TEXTS")
    texts = clients[start : clients.index("export type ClientTexts", start)]
    for key in ("readCheck", "writeCheck", "saveCheck"):
        entry = texts[texts.index(f"\n  {key}:") + 1 :]
        following = re.search(r"\n  \w+:", entry)
        assert following, key
        assert "Palaia connection check" in entry[: following.start()], key


def test_the_closing_offer_lists_only_apps_not_connected_yet() -> None:
    """#733: the summary offered the Claude app on the phone, which the
    claude.ai connector already reached. The connect step says so too. The
    offer is now the tour's first item (#746)."""
    tour = _tour()
    assert (
        "| More AI apps: offer only apps not connected yet, one at a time (one Claude "
        "connector covers claude.ai, desktop and phone) | AI apps | connect |"
    ) in tour
    steps = _catalog_entries(_CONNECT_STEP_TEXTS, "claudeSteps")["en"]
    assert any("Your phone's Claude app gets palaia from there." in step for step in steps)


# --- the closing tour of what palaia can do (#746) ---------------------------

_DOCS_CONTENT = V3_ROOT / "site" / "docs" / "src" / "content" / "docs"
_TOUR_ROW_RE = re.compile(r"^\| (?P<what>[^|]+) \| (?P<where>[^|]+) \| (?P<page>[a-z-]+) \|$")


def _tour() -> str:
    body = _skill_body()
    step5 = body[body.index("## Step 5") : body.index("## Step 6")]
    return step5[step5.index("Last, a short tour of what palaia can do") :]


def _dashboard_places() -> set[str]:
    """Every place the dashboard's menu leads to, as `Area` or `Area › Tab`:
    the menu's items, the tabs of AI apps and Memories, Settings' areas,
    and AI apps' "Manage palaia" card."""
    # The menu's and the tabs' names are catalog texts (issue 718); the tour
    # names them in English.
    nav = (WEB_SRC / "shell" / "navConfig.tsx").read_text(encoding="utf-8")
    shell = _web_catalog(WEB_SRC / "shell" / "Shell.messages.ts")["en"]
    areas = {shell[key] for key in re.findall(r'labelKey: "(\w+)"', nav)}
    assert {"Memories", "AI apps", "Add-ons", "Automations", "Settings"} <= areas, areas
    places = set(areas)
    for area, page in (("AI apps", "AiApps"), ("Memories", "Memories")):
        source = (WEB_SRC / "routes" / f"{page}.tsx").read_text(encoding="utf-8")
        texts = _web_catalog(WEB_SRC / "routes" / f"{page}.messages.ts")["en"]
        tabs = [texts[key] for key in re.findall(r'\{ to: "[^"]+", label: t\.(\w+)', source)]
        assert tabs, page
        places |= {f"{area} › {tab}" for tab in tabs}
    settings_dir = WEB_SRC / "routes" / "settings"
    areas_source = (settings_dir / "settingsAreas.ts").read_text(encoding="utf-8")
    area_texts = _web_catalog(settings_dir / "settingsAreas.messages.ts")["en"]
    tabs = [area_texts[key] for key in re.findall(r'\{ to: "[^"]+", key: "(\w+)"', areas_source)]
    assert tabs, "settingsAreas.ts"
    places |= {f"Settings › {tab}" for tab in tabs}
    card = (WEB_SRC / "routes" / "ManagePalaiaCard.tsx").read_text(encoding="utf-8")
    assert "title={t.title}" in card
    manage = _web_catalog(WEB_SRC / "routes" / "ManagePalaiaCard.messages.ts")["en"]["title"]
    assert manage == "Manage palaia", manage
    places.add(f"AI apps › {manage}")
    return places


def test_the_tour_names_real_places_and_pages() -> None:
    """#746: setup ended on "another app?" and the person never heard what
    else palaia does. Step 5 now ends with a short tour: per item where it
    is in palaia and the docs page an assistant explains it from. Every
    place is one the dashboard's menu has, every page one the docs site
    serves, so moving either turns this red until the tour follows."""
    tour = _tour()
    flat = " ".join(tour.split())
    assert (
        "per item one or two sentences, where it is in palaia (as below), and one sentence "
        "they can send any connected AI app to try it"
    ) in flat
    assert "let them pick what to look at, and stop when they want no more" in flat
    assert "`https://palaia.byte5.ai/docs/<page>/`" in flat
    # #746: the docs in the dashboard's other languages, each in its folder.
    assert (
        "`https://palaia.byte5.ai/docs/<language>/<page>/`, with de, es, fr or it for the language"
    ) in flat
    locales = (V3_ROOT / "site" / "docs" / "scripts" / "lib" / "locales.mjs").read_text(
        encoding="utf-8"
    )
    assert 'TRANSLATED_LOCALES = ["de", "es", "fr", "it"];' in locales
    config = (V3_ROOT / "site" / "docs" / "astro.config.mjs").read_text(encoding="utf-8")
    assert 'site: "https://palaia.byte5.ai"' in config and 'const BASE = "/docs";' in config
    rows = [m for line in tour.splitlines() if (m := _TOUR_ROW_RE.match(line))]
    assert len(rows) >= 8, rows
    places = _dashboard_places()
    pages = set()
    for row in rows:
        for place in row["where"].split(", "):
            assert place in places, f"the tour names {place!r}, which the dashboard has not"
        page = row["page"]
        assert (_DOCS_CONTENT / f"{page}.md").is_file() or (
            _DOCS_CONTENT / page / "index.md"
        ).is_file(), f"the tour names the docs page {page!r}, which does not exist"
        pages.add(page)
    # What the issue found undiscovered, each named once at least.
    assert {
        "memory",
        "edit-in-obsidian",
        "agents-messages",
        "automations",
        "marketplace",
        "telegram",
        "backup-restore",
        "manage-palaia",
    } <= pages, pages


# --- the last question: an existing memory to bring along (#745) ------------


@dataclass(frozen=True)
class _Connection:
    """What an AI app connected to one memory (key ``work``) is shown."""

    namespace: str
    read_only: dict[str, bool | None]  # tool name: its readOnlyHint
    resources: dict[str, str]  # resource name: its address
    instructions: str


def _connection() -> _Connection:
    import asyncio

    from fastmcp import Client

    from palaia_hub.gateway.build import build_gateway
    from palaia_hub.gateway.config import GatewayConfig, ProfileConfig, VaultMountConfig
    from palaia_hub.gateway.fake_vault import FakeVaultService

    work = VaultMountConfig(key="work", name="work", purpose="Work notes.")
    config = GatewayConfig(vaults=[work], profiles=[ProfileConfig(path="default", vaults=["work"])])
    server = build_gateway(config, {"work": FakeVaultService()}).profile_servers["default"]

    async def listing() -> _Connection:
        async with Client(server) as client:
            tools = await client.list_tools()
            resources = await client.list_resources()
            init = client.initialize_result
        return _Connection(
            namespace=work.namespace,
            read_only={
                t.name: t.annotations.readOnlyHint if t.annotations else None for t in tools
            },
            resources={r.name: str(r.uri) for r in resources},
            instructions=(init.instructions or "") if init else "",
        )

    return asyncio.run(listing())


def test_the_last_question_hands_over_to_the_hubs_migration_guide() -> None:
    """#745: once a note was saved and read back and the further apps are
    connected, Step 5 asks once about an existing memory. A yes goes to the
    migration guide the hub serves with each memory (#744): its read-only
    import_guide tool, which every client can call, or its resource, or the
    palaia-migrate skill. Everything else gets the sentence that starts it
    later, which the setup's finished step shows too (the label test above
    reads it from that catalog, in each language), and which a new chat must
    recognise from the hub's own instructions. get.palaia.ai/skill serves
    this page from main at once, while a released hub may not have the guide
    yet, so an older palaia without the tool gets the sentence only."""
    body = " ".join(_skill_body().split())
    step5 = body[body.index("## Step 5") : body.index("## Step 6")]
    assert body.count("Then, unless they said there is nothing to bring, ask once:") == 1
    last = step5[
        step5.index("Then, unless they said there is nothing to bring") : step5.index(
            "Last, a short tour"
        )
    ]
    assert step5.index('give the closing summary of "Securing a new server"') < step5.index(last)
    assert "(Claude, ChatGPT, Obsidian, another memory tool)?" in last
    assert (
        "Yes, and palaia's tools work in this chat: call the memory's `<ns>_import_guide` tool "
        "(or its `migration_guide` resource, or the palaia-migrate skill) and follow it: a dry "
        "run, their go, the import."
    ) in last
    assert "Otherwise (not now, no, an older palaia without that tool)" in last
    assert "any time, in a new chat, by telling any AI app connected to palaia" in last
    assert "nothing in the old tool changes" in last
    assert "A failed or unsupported import: say so; setup is finished all the same." in last

    hub = _connection()
    tool = "<ns>_import_guide".replace("<ns>", hub.namespace)
    assert hub.read_only.get(tool) is True, (
        f"the hub lists no read-only {tool!r}; Step 5 tells the assistant to call it"
    )
    assert hub.resources.get("migration_guide", "").endswith("/work/migration_guide"), hub.resources
    phrases = {
        lang: texts["migratePhrase"] for lang, texts in _web_catalog(_ONBOARDING_TEXTS).items()
    }
    assert set(phrases) == {"en", "de", "es", "fr", "it"}, phrases
    for lang, phrase in phrases.items():
        assert phrase in hub.instructions, (
            f"the hub's instructions do not name the {lang!r} sentence {phrase!r}, so a new "
            "chat given only that sentence would not find the migration guide"
        )
    assert "palaia-migrate" in {path.name for path in discover_skills()}


# --- PowerShell hosts: every POSIX line in PowerShell's form (#720) ----------

#: PowerShell 7; GitHub's ubuntu runners have it, so CI runs these. Windows
#: PowerShell 5.1 passes arguments to programs the way pwsh's "Legacy" mode
#: does, so the quoting tests run in both modes.
_PWSH = shutil.which("pwsh")
needs_pwsh = pytest.mark.skipif(_PWSH is None, reason="needs pwsh (PowerShell 7)")


def _literal(section: str, start: str) -> str:
    found = [lit for lit in _quoted_literals(section) if lit.startswith(start)]
    assert len(found) == 1, (start, found)
    return found[0]


def _ps_cleanup() -> tuple[str, str]:
    """Step 3's removal of the setup key, on Windows: the two lines that
    follow the POSIX pair in the same block."""
    step3 = _step3()
    fence = next(f for f in _FENCE_RE.findall(step3) if "Remove-Item" in f)
    lines = [line for line in fence.splitlines() if line.strip()]
    assert len(lines) == 4 and lines[1] == "rm -rf ~/.palaia-setup", lines
    return lines[2], lines[3]


def _ps_wait_lines() -> list[str]:
    step3 = _step3()
    d = step3[step3.index("**3d") :]
    fences = [fence for fence in _FENCE_RE.findall(d) if "Start-Process" in fence]
    assert len(fences) == 1, "3d has no PowerShell form of its two lines"
    return [line for line in fences[0].splitlines() if line.strip()]


def _step4() -> str:
    body = _skill_body()
    return body[body.index("## Step 4") : body.index("## Step 5")]


def _run_pwsh(
    script: str, env: dict[str, str], timeout: float = 60
) -> subprocess.CompletedProcess[str]:
    assert _PWSH is not None
    return subprocess.run(
        [_PWSH, "-NoProfile", "-NonInteractive", "-Command", script],
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
        check=False,
    )


#: Stands in for ssh: records its arguments and what came on its stdin, then
#: runs the remote command with sh, as the server would, with /root/ moved
#: into the test's folder.
_FAKE_SSH = """\
import json, os, subprocess, sys
data = sys.stdin.buffer.read() if os.environ.get("FAKE_STDIN") else b""
with open(os.environ["FAKE_ARGS"], "w") as out:
    json.dump({"argv": sys.argv[1:], "stdin": data.decode("latin-1")}, out)
if os.environ.get("FAKE_RUN"):
    remote = sys.argv[-1].replace("/root/", os.environ["FAKE_ROOT"] + "/")
    sys.exit(subprocess.run(["sh", "-c", remote], input=data).returncode)
"""


def _pwsh_sandbox(tmp_path: Path) -> tuple[dict[str, str], Path]:
    home, bin_dir = tmp_path / "home", tmp_path / "bin"
    home.mkdir()
    bin_dir.mkdir()
    ssh = bin_dir / "ssh"
    ssh.write_text(f"#!{sys.executable}\n{_FAKE_SSH}", encoding="utf-8")
    ssh.chmod(0o755)
    env = {
        "HOME": str(home),
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "FAKE_ARGS": str(tmp_path / "ssh.json"),
        "FAKE_ROOT": str(tmp_path / "root"),
    }
    return env, home


def test_powershell_hosts_get_their_own_form_of_every_posix_line() -> None:
    """#749's follow-up: the lines Step 3 and Step 4 run on the person's
    computer are POSIX shell (`&`, `until`, `<`, `bash -c`, `sed -i "…"`),
    which PowerShell cannot run. Each has its PowerShell twin, doing the
    same with the same bounds, files and messages."""
    ssh_line, remove = _ps_cleanup()
    assert ssh_line == (
        "ssh -i ~/.palaia-setup/key -o IdentitiesOnly=yes -o BatchMode=yes <user>@<address> "
        "'sed -i ''/ palaia-setup$/d'' .ssh/authorized_keys'"
    )
    assert remove.endswith(
        "| Stop-Process -PassThru | Wait-Process; Remove-Item -Recurse -Force ~/.palaia-setup"
    )
    assert "on Windows with the last two lines instead" in " ".join(_step3().split())

    posix_start, posix_wait = _install_wait_lines()
    ps_start, ps_wait = _ps_wait_lines()
    pattern = re.search(r"grep -qE '([^']+)'", posix_wait)
    assert pattern is not None
    assert f"Select-String -Quiet -Pattern '{pattern.group(1)}'" in ps_wait
    assert "[ $i -ge 60 ]" in posix_wait and "$i -lt 60" in ps_wait
    assert "sleep 5" in posix_wait and "Start-Sleep 5" in ps_wait
    assert "date +%H:%M" in posix_wait and "Get-Date -Format HH:mm" in ps_wait
    # Start-Process takes no single file for both streams: two files, both
    # searched and both shown.
    files = '"$d/install.log", "$d/install.err"'
    assert f"-Path {files}" in ps_wait and f"Get-Content -Encoding UTF8 {files}" in ps_wait
    assert '-RedirectStandardOutput "$d/install.log"' in ps_start
    assert '-RedirectStandardError "$d/install.err"' in ps_start
    # ssh's own -n is the POSIX line's </dev/null; the installer line stays one argument.
    assert "</dev/null &" in posix_start
    assert "-ArgumentList '-n <options> <user>@<address> \"<line>\"'" in ps_start

    step4 = _step4()
    posix_key = _literal(step4, "mkdir -p ~/.palaia-setup && chmod 700")
    ps_key = _literal(step4, "& { $d = ")
    for message in (
        "That is not an auth key (it starts with tskey-auth-). Nothing was saved; run this "
        "line again.",
        "Saved (",
    ):
        assert message in posix_key and message in ps_key, message
    assert "tskey-auth-*)" in posix_key and "-clike 'tskey-auth-*'" in ps_key
    assert "Read-Host -AsSecureString" in ps_key
    copy = _literal(step4, "Get-Content -Raw ~/.palaia-setup/tskey | ")
    assert copy.endswith(" > /root/.palaia-tskey'")
    assert "PALAIA_TSKEY_FILE=/root/.palaia-tskey" in step4
    assert "`Remove-Item -Force ~/.palaia-setup/tskey` deletes the copy" in " ".join(step4.split())


@needs_pwsh
@pytest.mark.parametrize("passing", ["Standard", "Legacy"])
def test_the_powershell_cleanup_hands_ssh_the_posix_command(tmp_path: Path, passing: str) -> None:
    """Windows PowerShell 5.1 drops the inner double quotes of the POSIX
    line on the way to ssh (pwsh's Legacy passing does the same); the
    PowerShell line's doubled single quotes reach ssh as the very command
    the POSIX line sends, in both modes. Then the local copy goes."""
    env, home = _pwsh_sandbox(tmp_path)
    (home / ".palaia-setup").mkdir()
    (home / ".palaia-setup" / "key").write_text("k", encoding="utf-8")
    ssh_line, remove = _ps_cleanup()
    line = ssh_line.replace("<user>@<address>", "root@203.0.113.7")
    result = _run_pwsh(f"$PSNativeCommandArgumentPassing = '{passing}'; {line}; {remove}", env)
    assert result.returncode == 0, result.stderr
    argv = json.loads((tmp_path / "ssh.json").read_text(encoding="utf-8"))["argv"]
    assert argv[-1] == "sed -i '/ palaia-setup$/d' .ssh/authorized_keys", argv
    # pwsh expands a leading ~ for programs off Windows; Windows' ssh does it itself.
    assert argv[1] in ("~/.palaia-setup/key", f"{home}/.palaia-setup/key"), argv
    assert argv[:1] + argv[2:-1] == [
        "-i",
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "BatchMode=yes",
        "root@203.0.113.7",
    ], argv
    assert not (home / ".palaia-setup").exists()


#: Read-Host stands in for the person: it answers what the test says, as
#: the masked prompt would after they typed it.
_FAKE_READ_HOST = (
    "function Read-Host { param([string]$Prompt, [switch]$AsSecureString) "
    'Set-Content -Path $env:FAKE_PROMPT -Value "$Prompt|$AsSecureString"; '
    "ConvertTo-SecureString $env:FAKE_KEY -AsPlainText -Force }"
)


@needs_pwsh
@pytest.mark.parametrize("passing", ["Standard", "Legacy"])
def test_the_powershell_key_lines_save_and_copy_only_an_auth_key(
    tmp_path: Path, passing: str
) -> None:
    """Step 4 on Windows: the key line asks with a masked prompt, keeps only
    an auth key, in a file of its own with nothing appended, and leaves no
    variable behind; the copy line sends that file over the login's stdin
    (PowerShell has no `<`), and the server's file holds exactly the key,
    private, without the line end PowerShell's pipe adds."""
    env, home = _pwsh_sandbox(tmp_path)
    step4 = _step4()
    key_line = _literal(step4, "& { $d = ")
    copy = _literal(step4, "Get-Content -Raw ~/.palaia-setup/tskey | ").replace(
        "<address>", "203.0.113.7"
    )
    (tmp_path / "root").mkdir()
    secret = "tskey-auth-kABCDEF1CNTRL-0123456789abcdef"
    env |= {"FAKE_KEY": secret, "FAKE_PROMPT": str(tmp_path / "prompt"), "FAKE_STDIN": "1"}
    env["FAKE_RUN"] = "1"
    result = _run_pwsh(
        f"$PSNativeCommandArgumentPassing = '{passing}'; {_FAKE_READ_HOST}; {key_line}; "
        "if (Get-Variable -Name k, d -ErrorAction SilentlyContinue) { 'LEAKED' }; "
        f"{copy}",
        env,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == f"Saved ({len(secret)} characters).", result.stdout
    assert (tmp_path / "prompt").read_text(encoding="utf-8").strip() == "Tailscale auth key|True"
    saved = home / ".palaia-setup" / "tskey"
    assert saved.read_bytes() == secret.encode()
    sent = json.loads((tmp_path / "ssh.json").read_text(encoding="utf-8"))
    assert sent["argv"][:-1] == ["root@203.0.113.7"], sent["argv"]
    assert secret not in " ".join(sent["argv"])
    assert sent["stdin"].rstrip("\r\n") == secret
    on_server = tmp_path / "root" / ".palaia-tskey"
    assert on_server.read_bytes() == secret.encode()
    assert on_server.stat().st_mode & 0o077 == 0

    saved.unlink()
    env["FAKE_KEY"] = "tskey-api-kABCDEF1CNTRL-0123456789abcdef"
    result = _run_pwsh(f"{_FAKE_READ_HOST}; {key_line}", env)
    assert result.stdout.strip() == (
        "That is not an auth key (it starts with tskey-auth-). Nothing was saved; run this "
        "line again."
    ), result.stdout
    assert not saved.exists()


#: Stands in for the login, started by Start-Process: like _FAKE_LOGIN, but
#: the installer's error lines go to stderr, as get-palaia.sh's `err` does.
_FAKE_PS_LOGIN = """\
import json, os, sys, time
assert sys.argv[1] == "-n", sys.argv
assert sys.argv[-1].startswith("curl -fsSL https://get.palaia.ai | "), sys.argv
for pause, line in json.loads(os.environ["FAKE_OUTPUT"]):
    time.sleep(pause)
    stream = sys.stderr if "ERROR:" in line else sys.stdout
    print(line, file=stream, flush=True)
open(os.environ["FAKE_ENDED"], "w").close()
"""

#: Start-Sleep counts its pauses and cuts each to 0.02 s; a function wins
#: over the cmdlet of the same name.
_FAKE_START_SLEEP = (
    "function Start-Sleep { param([double]$Seconds) "
    "Add-Content -Path $env:PAUSES -Value $Seconds; [Threading.Thread]::Sleep(20) }"
)


def _run_ps_install_wait(where: Path, output: list[tuple[float, str]]) -> _WaitRun:
    where.mkdir(parents=True)
    home, bin_dir = where / "home", where / "bin"
    home.mkdir()
    bin_dir.mkdir()
    login = bin_dir / "fake-login"
    login.write_text(f"#!{sys.executable}\n{_FAKE_PS_LOGIN}", encoding="utf-8")
    login.chmod(0o755)
    line = "curl -fsSL https://get.palaia.ai | PALAIA_TS_HOSTNAME=palaia sh"
    start, wait = _ps_wait_lines()
    # -WindowStyle exists on Windows only; everything else runs as written.
    start = (
        start.replace("Start-Process ssh -WindowStyle Hidden ", f"Start-Process {login} ")
        .replace("<options>", "-i ~/.palaia-setup/key -o BatchMode=yes")
        .replace("<user>@<address>", "root@203.0.113.7")
        .replace("<line>", line)
    )
    assert str(login) in start, start
    ended, pauses = where / "ended", where / "pauses"
    env = {
        "HOME": str(home),
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "FAKE_OUTPUT": json.dumps(output),
        "FAKE_ENDED": str(ended),
        "PAUSES": str(pauses),
    }
    assert _PWSH is not None
    begin = time.monotonic()
    proc = subprocess.Popen(
        [
            _PWSH,
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            f"{_FAKE_START_SLEEP}\n{start}\n{wait}",
        ],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        start_new_session=True,
    )
    try:
        stdout, _ = proc.communicate(timeout=60)
        seconds = time.monotonic() - begin
        installer_ended = ended.exists()
    finally:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    lines = pauses.read_text().split() if pauses.exists() else []
    assert set(lines) <= {"5"}, lines
    return _WaitRun(
        stdout, seconds, len(lines), installer_ended, home / ".palaia-setup" / "install.log"
    )


@needs_pwsh
def test_the_powershell_install_is_never_waited_on_to_its_end(tmp_path: Path) -> None:
    """#733 on a PowerShell host: Start-Process runs the login in the
    background with both streams in files, and the wait returns as soon as
    the page's banner is there, on an error the installer prints to stderr,
    and after at most 60 pauses of five seconds when nothing comes."""
    out = _installer_output("K7QM-R2XD-9FTP", "203.0.113.7")
    page = _run_ps_install_wait(
        tmp_path / "page",
        [
            (0.2, "palaia: installing Docker ..."),
            (0.0, out["Open"]),
            (0.0, out["Code"]),
            (30.0, out["done"]),
        ],
    )
    assert page.seconds < 30 and not page.installer_ended, page
    assert out["Open"] in page.stdout and out["Code"] in page.stdout, page.stdout
    assert out["done"] not in page.stdout
    assert re.search(r"^\d\d:\d\d$", page.stdout, re.MULTILINE), page.stdout
    assert page.pauses < 60 and page.log.is_file(), page

    failed = _run_ps_install_wait(tmp_path / "failed", [(0.2, out["failed"])])
    assert out["failed"] in failed.stdout and failed.pauses < 60, failed

    silent = _run_ps_install_wait(tmp_path / "silent", [(30.0, out["done"])])
    assert silent.pauses == 60 and not silent.installer_ended, silent


#: Stands in for 3d's ssh while the install still runs: it holds its output
#: files open (Start-Process's redirection) until it is ended.
_FAKE_HELD_LOGIN = """\
import time
print("palaia: installing Docker ...", flush=True)
time.sleep(120)
"""


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # An ended child of a process that is gone is a zombie until reaped.
    stat = Path(f"/proc/{pid}/stat")
    return not (stat.exists() and stat.read_text().rsplit(")", 1)[1].split()[0] == "Z")


@needs_pwsh
def test_the_powershell_cleanup_ends_3ds_ssh_before_it_deletes_the_folder(
    tmp_path: Path,
) -> None:
    """#1130: on Windows, 3d's hidden ssh holds install.log and install.err
    open while the install runs, and Windows deletes no open file, so a
    person who stopped halfway kept a folder with the page's address and
    code. 3d's line notes which ssh it started (its id and start time); the
    cleanup ends exactly that one, waits for it to be gone, then deletes the
    folder. A process that only has the same id (an id Windows gave again
    later) is left running. Each line runs as its own command, as an app
    runs them."""
    env, home = _pwsh_sandbox(tmp_path)
    login = tmp_path / "bin" / "fake-held-login"
    login.write_text(f"#!{sys.executable}\n{_FAKE_HELD_LOGIN}", encoding="utf-8")
    login.chmod(0o755)
    start, _ = _ps_wait_lines()
    start = (
        start.replace("Start-Process ssh -WindowStyle Hidden ", f"Start-Process {login} ")
        .replace("<options>", "-i ~/.palaia-setup/key -o BatchMode=yes")
        .replace("<user>@<address>", "root@203.0.113.7")
        .replace("<line>", "curl -fsSL https://get.palaia.ai | PALAIA_TS_HOSTNAME=palaia sh")
    )
    _, remove = _ps_cleanup()
    folder = home / ".palaia-setup"
    stranger = subprocess.Popen(["sleep", "120"], start_new_session=True)
    held: list[int] = []
    try:
        result = _run_pwsh(start, env)
        assert result.returncode == 0, result.stderr
        noted = (folder / "install.pid").read_text(encoding="utf-8").split()
        assert len(noted) == 2 and all(word.isdigit() for word in noted), noted
        held.append(int(noted[0]))
        assert _alive(held[0])
        # The same id with another start time: not the ssh 3d started.
        with (folder / "install.pid").open("a", encoding="utf-8") as pids:
            pids.write(f"{stranger.pid} 1\n")

        result = _run_pwsh(remove, env)
        assert result.returncode == 0 and result.stderr == "", result.stderr
        assert not _alive(held[0])
        assert not folder.exists()
        assert stranger.poll() is None

        # Stopped before 3d, or its ssh already ended: nothing to end, no error.
        folder.mkdir()
        (folder / "key").write_text("k", encoding="utf-8")
        result = _run_pwsh(remove, env)
        assert result.returncode == 0 and result.stderr == "", result.stderr
        assert not folder.exists()
    finally:
        stranger.kill()
        for pid in held:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
