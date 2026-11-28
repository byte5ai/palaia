"""Drift check for ``v3/clients/skills/palaia-install`` (issue #449).

The install skill walks someone through setup by *reading* what
``v3/deploy`` ships — the cloud-init file, the ``get.palaia.ai`` installer,
the deploy README and ``v3/VERSION`` — rather than restating it. That is the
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
- the image tag is never hardcoded — the skill derives it from
  ``v3/VERSION`` the same way the onboarding page and
  ``test_version_drift.py`` do;
- the setup-code substitution the skill prescribes (SPEC-605), applied to
  the real ``cloud-init.yaml``, yields a cloud-config that still parses and
  whose "forgot to fill it in" guard lets it through — executed, not just
  pattern-matched.
"""

from __future__ import annotations

import os
import pty
import re
import select
import shutil
import subprocess
import termios
import time
from pathlib import Path

import pytest
import yaml

from .skill_lint import CLIENTS_ROOT, parse_skill

V3_ROOT = CLIENTS_ROOT.parent
REPO_ROOT = V3_ROOT.parent
DEPLOY_ROOT = V3_ROOT / "deploy"
CLOUD_INIT_PATH = DEPLOY_ROOT / "cloud-init.yaml"
GET_PALAIA_PATH = DEPLOY_ROOT / "get-palaia.sh"
SKILL_DIR = CLIENTS_ROOT / "skills" / "palaia-install"

#: What the skill may quote from. The install-path files it tells the
#: assistant to read, plus ``install.sh`` (the flag list both of them mirror).
_CORPUS_FILES = ("cloud-init.yaml", "get-palaia.sh", "README.md", "install.sh")

#: The clean get.palaia.ai addresses the skill sends an assistant without a
#: checkout to, and the repo file each one serves (palaia-homepage's
#: middleware proxies them from ``main``; raw GitHub is never shown).
_CLEAN_URLS: dict[str, str] = {
    "https://get.palaia.ai/cloud-init": "v3/deploy/cloud-init.yaml",
    "https://get.palaia.ai/install": "v3/deploy/get-palaia.sh",
    "https://get.palaia.ai/deploy-notes": "v3/deploy/README.md",
    "https://get.palaia.ai/version": "v3/VERSION",
    # This skill itself: Step 3 hands it to a desktop app that can run
    # commands, to continue there (#653).
    "https://get.palaia.ai/skill": "v3/clients/skills/palaia-install/SKILL.md",
}

#: Same header regex ``deploy-snippets.mjs``'s ``loadGetPalaiaCommand`` uses.
_GET_PALAIA_HEADER_RE = re.compile(r"^#\s+(curl\s.*get\.palaia\.ai.*)$", re.MULTILINE)

#: The one edit the skill prescribes to the cloud-init file, and its result
#: (SPEC-605: a setup code the assistant makes up — no key to handle).
_CODE_LINE = 'PALAIA_SETUP_CODE="setup-code-REPLACE_ME"'
_CODE_LINE_FILLED = 'PALAIA_SETUP_CODE="<code>"'
_SETUP_SCRIPT_PATH = "/opt/palaia/cloud-init-setup.sh"

#: Step 3b's Run line (#631): the one line a person runs with their server
#: password. Named so the allow-list and the executable test below share it.
_PASSWORD_RUN_LINE = (
    'bash -c \'del=$(printf "\\177"); s=; printf "Server password: "; while IFS= read -rsn1 c; '
    'do if [ -z "$c" ]; then break; elif [ "$c" = "$del" ]; then [ -n "$s" ] && s=${s%?} && '
    'printf "\\b \\b"; else s=$s$c; printf "*"; fi; done; echo; SETUP_PW=$s '
    'SSH_ASKPASS="$HOME/.palaia-setup/askpass" SSH_ASKPASS_REQUIRE=force ssh '
    "-o StrictHostKeyChecking=accept-new "
    "-o PreferredAuthentications=password,keyboard-interactive "
    "-o NumberOfPasswordPrompts=1 -o ConnectTimeout=15 <user>@<address> "
    '"umask 077; mkdir -p .ssh && cat >> .ssh/authorized_keys" < ~/.palaia-setup/key.pub '
    '&& echo "Key added. Your password was not saved." || echo "No key added. Nothing was '
    "saved.\"'"
)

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
    # palaia ships. A password is used exactly once, to let in a setup key made
    # for this install (#631): it lives only in the Run line's shell variable
    # and reaches ssh through SSH_ASKPASS as an environment variable of that
    # one command (OpenSSH 8.4+, no sshpass) — never in a file, the chat or a
    # command line. test_the_password_line_* runs these lines.
    "ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15 "
    "<user>@<address> true": "key login check that can never hang on a prompt",
    "[ -f ~/.palaia-setup/key ] || (mkdir -p ~/.palaia-setup && chmod 700 ~/.palaia-setup "
    '&& ssh-keygen -q -t ed25519 -N "" -C palaia-setup -f ~/.palaia-setup/key)': (
        "makes the setup key once; it holds no password"
    ),
    'printf \'#!/bin/sh\\nprintf "%%s\\\\n" "$SETUP_PW"\\n\' > '
    "~/.palaia-setup/askpass && chmod 700 ~/.palaia-setup/askpass": (
        "askpass helper: prints the variable it is given, holds no secret itself"
    ),
    _PASSWORD_RUN_LINE: (
        "the user's Run line: reads the password with a star per character (#558) and "
        "uses it once to add the setup key; nothing is saved (#631)"
    ),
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
    "ssh-keygen -R <address>": "forgets a reset server's old host key",
    # Step 3's user-name question (#686): where the person's own ssh setup
    # may already name the user for this server.
    "~/.ssh/config": "OpenSSH's per-user config, read for a User line, never written",
    # The hub's own tunnel guidance generates this line for the cloud entry the
    # installer publishes; test_the_funnel_line_is_the_hubs_own_guidance pins it.
    "sudo tailscale funnel --bg http://127.0.0.1:8422": (
        "the hub's tunnel guidance for the published cloud entry (palaia_hub.modes.tunnel)"
    ),
    "ssh -o StrictHostKeyChecking=accept-new <user>@<address>": (
        "interactive first login, for a provider that forces a password change"
    ),
    # Step 1's Raspberry Pi path (#651): the release asset and the release
    # page, both made by palaia's workflows rather than shipped in v3/deploy;
    # test_the_pi_path_names_what_the_release_workflows_make checks them.
    "palaia-appliance-v<version>.img.xz": "the Pi image build.sh names for a release",
    "https://github.com/byte5ai/palaia/releases/tag/v3.<version>": (
        "the release page v3-cut-release.yml creates; GitHub's 'latest' is a v2 release"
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
        "v3/VERSION",
    ):
        assert relative in literals, f"the skill no longer tells the assistant to read {relative}"
    for url, relative in _CLEAN_URLS.items():
        assert url in literals, f"the skill no longer gives the clean address for {relative}"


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
    """Issue #449: "the image tag must follow v3/VERSION". The installer and
    the setup file choose it themselves (get-palaia.sh's DEFAULT_CHANNEL,
    which ``test_version_drift.py`` keeps in step with VERSION), so the skill
    names no tag and adds no channel to the installer line — the literal
    published command installs the matching release as it is."""
    body = _skill_body()
    assert not re.search(r"palaia:[A-Za-z0-9]", body), (
        "the skill hardcodes an image tag — it must follow v3/VERSION instead"
    )
    assert "PALAIA_CHANNEL" not in body
    get_palaia = GET_PALAIA_PATH.read_text(encoding="utf-8")
    assert 'CHANNEL="${PALAIA_CHANNEL:-$DEFAULT_CHANNEL}"' in get_palaia
    assert "ghcr.io/byte5ai/palaia:${CHANNEL}" in get_palaia


def test_the_skill_never_puts_a_key_into_a_command_line() -> None:
    """Issue #564: no `PALAIA_TSKEY=<key>` in a remote command string."""
    body = _skill_body()
    assert "PALAIA_TSKEY=" not in body
    assert "PALAIA_TSKEY_FILE=/root/.palaia-tskey" in body


# --- Step 3b: the password is used once and never saved (#631) -------------

_FAKE_SSH = """#!/bin/sh
# Stands in for ssh: records how the password and the key would reach it.
printf '%s\n' "$@" > "$CAPTURE/args"
printf '%s' "$SSH_ASKPASS_REQUIRE" > "$CAPTURE/require"
"$SSH_ASKPASS" "root@198.51.100.7's password: " > "$CAPTURE/askpass"
cat > "$CAPTURE/stdin"
exit "${FAKE_SSH_EXIT:-0}"
"""


def _setup_key_lines() -> list[str]:
    literals = _quoted_literals(_skill_body())
    return [
        next(line for line in literals if line.startswith("[ -f ~/.palaia-setup/key ]")),
        next(line for line in literals if line.startswith("printf '#!/bin/sh")),
    ]


def _run_password_line(tmp_path: Path, password: str, ssh_exit: int) -> tuple[str, Path, Path]:
    """Run 3b exactly as the skill prescribes, in a throwaway home: the
    assistant's two setup lines, then the person's Run line on a real
    terminal, typing ``password`` — against a stand-in ssh."""
    home, capture, fake_bin = tmp_path / "home", tmp_path / "capture", tmp_path / "bin"
    for directory in (home, capture, fake_bin):
        directory.mkdir()
    (fake_bin / "ssh").write_text(_FAKE_SSH, encoding="utf-8")
    (fake_bin / "ssh").chmod(0o755)
    env = {
        "HOME": str(home),
        "PATH": f"{fake_bin}:{os.environ['PATH']}",
        "CAPTURE": str(capture),
        "FAKE_SSH_EXIT": str(ssh_exit),
    }
    for line in _setup_key_lines():
        subprocess.run(["sh", "-c", line], env=env, check=True, timeout=30)

    def fill(line: str) -> str:
        return line.replace("<user>", "root").replace("<address>", "198.51.100.7")

    run_line = fill(_PASSWORD_RUN_LINE)
    assert run_line in [fill(line) for line in _quoted_literals(_skill_body())]
    primary, secondary = pty.openpty()
    process = subprocess.Popen(
        ["sh", "-c", run_line],
        stdin=secondary,
        stdout=secondary,
        stderr=secondary,
        env=env,
        start_new_session=True,
    )
    os.close(secondary)
    output = b""

    def read_until(marker: bytes, count: int = 1) -> None:
        nonlocal output
        while output.count(marker) < count:
            ready, _, _ = select.select([primary], [], [], 10)
            assert ready, f"no {marker!r} on the terminal; got {output!r}"
            try:
                chunk = os.read(primary, 1024)
            except OSError:  # the terminal closed: the line has ended
                break
            if not chunk:
                break
            output += chunk

    def wait_until_the_line_waits_for_a_key() -> None:
        # Each `read -rsn1` takes the terminal out of line mode only while it
        # waits, and bash puts line mode back in between two reads. A DEL
        # that lands in that gap only erases the empty line buffer and is
        # lost (issue #635). A person never types that fast; a test does, so
        # it sends a key only once the next read has switched line mode off.
        deadline = time.monotonic() + 10
        while termios.tcgetattr(primary)[3] & termios.ICANON:
            assert time.monotonic() < deadline, f"the line never waited for a key; got {output!r}"
            time.sleep(0.001)

    read_until(b"Server password: ")
    # Typed one key at a time, with a correction, as a person would: each key
    # after the line shows the previous one (a star, or a star taken back).
    stars = corrections = 0
    for char in password[:-1] + "x\x7f" + password[-1]:
        wait_until_the_line_waits_for_a_key()
        os.write(primary, char.encode())
        if char == "\x7f":
            corrections += 1
            read_until(b"\b \b", corrections)
        else:
            stars += 1
            read_until(b"*", stars)
    wait_until_the_line_waits_for_a_key()
    os.write(primary, b"\r")
    read_until(b"saved.")
    process.wait(timeout=30)
    os.close(primary)
    return output.decode(errors="replace"), home, capture


@pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("ssh-keygen") is None,
    reason="needs bash and ssh-keygen",
)
def test_the_password_line_uses_the_password_once_and_saves_nothing(tmp_path: Path) -> None:
    password = 'pa ss"w$rd\\1'
    output, home, capture = _run_password_line(tmp_path, password, ssh_exit=0)

    # ssh got the password through the helper, and the setup key on stdin
    # to add on the server — the key, not the password.
    assert (capture / "askpass").read_text(encoding="utf-8") == password + "\n"
    assert (capture / "require").read_text(encoding="utf-8") == "force"
    key_pub = (home / ".palaia-setup" / "key.pub").read_text(encoding="utf-8")
    assert key_pub.rstrip().endswith(" palaia-setup")
    assert (capture / "stdin").read_text(encoding="utf-8") == key_pub
    # Never in a command line, never on the screen, never in a file.
    assert password not in (capture / "args").read_text(encoding="utf-8")
    assert password not in output
    assert "\b \b" in output  # the correction took a star back
    saved = [p for p in home.rglob("*") if p.is_file() and password.encode() in p.read_bytes()]
    assert saved == [], saved
    assert "Key added. Your password was not saved." in output


@pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("ssh-keygen") is None,
    reason="needs bash and ssh-keygen",
)
def test_the_password_line_says_so_when_the_login_fails(tmp_path: Path) -> None:
    output, home, _ = _run_password_line(tmp_path, "wrong-one", ssh_exit=255)
    assert "No key added. Nothing was saved." in output
    assert "Key added." not in output.replace("No key added.", "")
    assert not [
        path for path in home.rglob("*") if path.is_file() and b"wrong-one" in path.read_bytes()
    ]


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
    button = V3_ROOT / "web" / "src" / "components" / "AddToClaudeButton.tsx"
    assert f"{label}\n" in button.read_text(encoding="utf-8"), (
        f"the dashboard's button no longer says {label!r} — change the skill's Step 5 to match"
    )


# --- ChatGPT's plan limits: one source, one date, three places (#648) -------

WEB_SRC = V3_ROOT / "web" / "src"
_CLIENTS_TS = WEB_SRC / "lib" / "clients.ts"
_CONNECT_STEP = WEB_SRC / "routes" / "onboarding" / "ConnectStep.tsx"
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
    the label the setup's connect step shows once palaia saw a request."""
    assert '"Connected"' in _skill_body()
    assert ">Connected</StatusPill>" in _CONNECT_STEP.read_text(encoding="utf-8")


# --- cloud access without a shell on the server (#649) ----------------------

_CLOUD_STEP = WEB_SRC / "routes" / "onboarding" / "CloudStep.tsx"

#: What Tailscale's admin console calls the two settings Funnel needs, as the
#: skill and the dashboard's cloud step both name them (tailscale.com/kb/1153
#: and kb/1223, checked 2026-11-26).
_FUNNEL_ADMIN_LABELS = ("DNS", "Enable HTTPS", "Access controls", "Add Funnel to policy")


def test_cloud_access_without_a_shell_is_the_installer_line_in_both_places() -> None:
    """Step 5 and the dashboard's cloud step offer the same way to turn on
    cloud access without a shell: the installer line, run again in the
    provider's web console. It must be the header's own command (which
    turns Funnel on for the cloud entry by default), next to the Funnel line
    for those who do have a shell."""
    header = _header_command()
    cloud_step = _CLOUD_STEP.read_text(encoding="utf-8")
    assert f'const INSTALLER_LINE = "{header}";' in cloud_step
    body = _skill_body()
    step5 = body[body.index("## Step 5") : body.index("## Step 6")]
    assert f"`{header}`" in step5
    assert "web console" in step5
    assert "`sudo tailscale funnel --bg http://127.0.0.1:8422`" in step5
    for label in _FUNNEL_ADMIN_LABELS:
        assert f"**{label}**" in step5, f"Step 5 no longer names Tailscale's {label!r}"
        assert f"<strong>{label}</strong>" in cloud_step, f"CloudStep no longer names {label!r}"
    # Run again, the installer turns cloud access on unless told not to, for
    # the loopback cloud entry only.
    get_palaia = GET_PALAIA_PATH.read_text(encoding="utf-8")
    assert 'CLOUD="${PALAIA_CLOUD:-1}"' in get_palaia
    assert 'CLOUD_TARGET="http://127.0.0.1:${CLOUD_PORT}"' in get_palaia


# --- Step 1's side paths lead somewhere that exists (#651) -------------------

_WORKFLOWS = REPO_ROOT / ".github" / "workflows"
_PI_IMAGE = DEPLOY_ROOT / "pi-image"


def test_the_pi_path_names_what_the_release_workflows_make() -> None:
    """The Pi image is attached to the release `v3.<version>` (GitHub's
    "latest" release is a v2 one) under the name build.sh gives it. And the
    skill's "a release candidate has no working Pi image" holds only while
    the image's service pulls `:stable`, which exists from the final release
    on. Since #668 it follows the release's channel, so an rc image pulls a
    tag that exists; what an rc still lacks is a first boot on real hardware
    (#443). Until that has passed, the skill offers the image from 3.0.0 on
    only, and says why."""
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
    assert "release candidate" in step1 and "no boot-tested Pi image" in step1


def test_the_own_computer_path_points_at_a_one_line_desktop_command() -> None:
    """Mac or Windows: the skill sends them to the Docker Desktop line of the
    README's Quick start, pasted as it is into Terminal or PowerShell — so it
    must exist, be a single line (PowerShell does not continue a line ending
    in a backslash), and publish the port the skill then opens."""
    body = _skill_body()
    step1 = body[body.index("## Step 1") : body.index("## Step 2")]
    assert 'Docker Desktop line of "Quick start" in `v3/deploy/README.md`' in step1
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
    assert "\n" not in desktop[0], desktop[0]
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


def test_the_windows_route_never_puts_the_password_anywhere_but_ssh() -> None:
    """On Windows the person types the server password at ssh's own prompt
    in the app's terminal; the line carries no password and no variable for
    one, and runs the header's installer command."""
    step3 = _step3()
    windows = step3[step3.index("**On Windows**") :]
    line = next(lit for lit in _quoted_literals(windows) if lit.startswith("ssh -t "))
    assert "PW" not in line and "ASKPASS" not in line
    wrapped = _SSH_WRAPPED_RE.fullmatch(line)
    assert wrapped is not None
    assert _check_literal(wrapped.group(1), _corpus(), _header_command()) is None
    assert "type the server password at ssh's own prompt" in " ".join(windows.split())


# --- the assistant works the pages in a local browser (#654) ----------------

#: Labels in Steps 4 and 5 that are Tailscale's, not palaia's: its admin
#: console's key page (tailscale.com/kb/1085, checked 2026-11-26) and the two
#: Funnel settings pinned above.
_TAILSCALE_LABELS = frozenset({"Generate auth key", "Reusable", "Ephemeral", "auth key"}) | set(
    _FUNNEL_ADMIN_LABELS
)
#: Bold lead-ins that title a paragraph or item of the skill itself.
_SKILL_TITLES = frozenset(
    {"A browser on their computer", "For technical people only — a key instead of the page"}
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
    tests, stories or comments."""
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
