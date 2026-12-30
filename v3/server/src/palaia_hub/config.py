"""Hub configuration: a single ``config.yaml`` in a platform data dir.

Precedence (lowest to highest): built-in defaults < ``config.yaml`` < env
vars (``PALAIA_*``). Zero-config first run creates a commented default file
and starts fine. An invalid file or env value fails startup with a message
naming the file, the offending key, and how to fix it.
"""

from __future__ import annotations

import base64
import binascii
import ipaddress
import logging
import os
import re
import warnings
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

import yaml
from platformdirs import user_data_dir
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

# Issue #187: the similar-note threshold's measured default. The nudges
# package imports only the stdlib — nothing from MCP, the gateway or the
# vault — so it is as safe to import this early as the modules below.
from .aitools.model_settings import ModelSettings
from .hub_time import zone_named
from .i18n import define_messages
from .netroute.settings import NetworkSettings
from .nudges.models import DEFAULT_SIMILAR_NOTE_THRESHOLD

# SPEC-502: the hub's one on-disk posture rule, applied to `config.yaml`
# below. Stdlib only, so it is safe to import this early.
from .security.files import harden_directory, harden_file
from .startup import ACCESS_PAGE, report_problem

# Issue #411: the Telegram connector's schema, imported for the same reason
# and under the same rule — `palaia_hub.telegram.models` imports nothing
# from the rest of `palaia_hub` and nothing from httpx/fastapi/fastmcp, so
# the `telegram:` section can be validated before any transport exists.
from .telegram.models import TelegramConfigError, TelegramSettings

# SPEC-302: the external-server schema, imported rather than duplicated.
# `palaia_hub.upstream.models` (and its package `__init__`) import nothing
# from the rest of `palaia_hub` and nothing from fastmcp, precisely so this
# module can use it while still loading before any transport layer exists.
from .upstream.models import UpstreamConfig as GatewayUpstreamSettings

logger = logging.getLogger("palaia_hub.config")

APP_NAME = "palaia"

# The default curator runner command, duplicated here as a plain tuple rather
# than imported from palaia_hub.curator.session: this module must stay
# importable without pulling in the curator package (which imports the
# gateway, which imports fastmcp) — config load happens first, always.
# palaia_hub.curator.session.DEFAULT_RUNNER_COMMAND is the same list (and
# says what each flag takes away), and a test asserts the two never drift
# apart.
_DEFAULT_CURATOR_COMMAND: tuple[str, ...] = (
    "claude",
    "-p",
    "--restricted",
    "--tools",
    "",
    "--mcp-config",
    "{mcp_config}",
    "--strict-mcp-config",
    "--permission-mode",
    "dontAsk",
    "--allowed-tools",
    "{allowed_tools}",
    "--output-format",
    "text",
)

# Defaults earlier releases shipped. The generated config.yaml spells the
# default out, so a hub set up by one of those releases still carries it
# verbatim; that exact list is read as "the default" and gets today's, so the
# confinement of issue #604 reaches existing hubs too. A command the owner
# changed is left alone.
_SUPERSEDED_CURATOR_COMMANDS: tuple[tuple[str, ...], ...] = (
    (
        "claude",
        "-p",
        "--mcp-config",
        "{mcp_config}",
        "--strict-mcp-config",
        "--allowed-tools",
        "{allowed_tools}",
        "--output-format",
        "text",
    ),
)

_ENV_PREFIX = "PALAIA_"

# The config keys that may be overridden by PALAIA_<KEY> env vars. Kept as an
# explicit tuple (rather than deriving from model fields at import time) so
# the mapping from env var name to config key is easy to read and to grep.
_ENV_KEYS = (
    "mode",
    "host",
    "port",
    "log_level",
    "log_format",
    "graceful_shutdown_timeout",
    "auth_enabled",
    "channel",
    "deployment",
)

#: The template's header names the env-overridable keys from ``_ENV_KEYS``
#: itself (issue #370): the file used to promise an override for *every*
#: setting, including nested ones no ``PALAIA_*`` variable has ever read.
_ENV_OVERRIDE_NOTE = (
    "# These top-level settings may also be overridden by an environment\n"
    "# variable named PALAIA_<SETTING> (e.g. PALAIA_MODE=cloud), which takes\n"
    "# precedence over whatever is written here:\n"
    + "".join(f"#   {key} -> {_ENV_PREFIX}{key.upper()}\n" for key in _ENV_KEYS)
    + "# Every other setting is read from this file only.\n"
)

DEFAULT_CONFIG_TEMPLATE = (
    """\
# palaia hub configuration
#
# Generated automatically on first run. Edit freely — invalid values are
# rejected at startup with a message naming this file, the offending key,
# and a fix.
#
"""
    + _ENV_OVERRIDE_NOTE
    + """\

# Operating mode: locked | cloud | open
#   locked (default) - MCP + dashboard reachable only over VPN/tailnet
#   cloud             - MCP reachable publicly via a tunnel (Tailscale
#                        Funnel, cloudflared) terminating on a private
#                        `host` below; dashboard stays VPN-only; auth
#                        mandatory. Binding `host` directly to a public
#                        address isn't supported yet — use 'open' for that.
#   open              - both public, `host` may be a public/wildcard bind;
#                        auth mandatory + hardening checklist
mode: locked

# Host/port the hub binds to. In 'cloud' mode this must be a private/VPN
# address (e.g. 127.0.0.1 or a tailnet IP) — see 'mode' above.
host: 127.0.0.1
port: 8420

# Logging: level is one of debug|info|warning|error; format is human|json.
log_level: info
log_format: human

# Seconds to wait for in-flight requests to finish before exiting on
# shutdown (e.g. SIGTERM).
graceful_shutdown_timeout: 30

# Whether MCP clients must present a bearer token (SPEC-108).
#   locked mode - optional; defaults to on anyway (turn off only if every
#                 client on your VPN/tailnet is already trusted).
#   cloud/open  - mandatory; the hub refuses to start MCP endpoints
#                 otherwise. Cannot be turned off in these modes.
auth_enabled: true

# Recall's decay-scoring weights (SPEC-106). Search decides which notes
# *match*; these decide which of the matches come first. Each weight is how
# much its factor may boost a result's relevance rank — with the defaults a
# result can gain at most 65%, so a clearly better textual/semantic match
# still wins. Set a weight to 0 to switch that factor off entirely.
recall:
  # How much a recently modified note is favored.
  recency_weight: 0.25
  # How much a note recall keeps serving is favored.
  access_weight: 0.15
  # How much a load-bearing note (its type, and how much points at it) is
  # favored.
  significance_weight: 0.25
  # Days after which the recency boost has halved.
  half_life_days: 30
  # Access count at which the access boost is maxed out.
  access_saturation: 20
  # Days without being recalled after which a note's access boost has
  # halved, so what nobody asks for anymore gives way. 0 = never fade.
  access_half_life_days: 90
  # Inbound-link count at which the centrality half of significance is maxed.
  centrality_saturation: 12
  # Share of significance that comes from inbound links rather than the
  # note's entry type (0 = type only, 1 = links only).
  centrality_weight: 0.35
  # Recency score for a note carrying no created/modified date at all.
  # Undated is not evidence of stale, so the default sits in the middle.
  unknown_recency: 0.5

# Smart Nudges: short, deterministic guidance attached to a memory tool's
# result. After `write`/`capture`, the hub checks whether the new note means
# nearly the same as an existing one — a possible overlap or contradiction —
# and names that note so the agent can update it instead of keeping two
# versions (issue #187). The write itself is never blocked. The check costs
# one query embedding per write and is skipped while no vectors are ready.
nudges:
  # Set to false to skip the similar-note check entirely.
  similar_note_check: true
  # Cosine similarity (0-1) at or above which a note counts as "similar".
  # 0.70 was measured on the default embedding model: notes that update or
  # contradict each other scored 0.68-0.85, notes on the same subject but
  # different aspects 0.42-0.53. Raise it for fewer, surer warnings.
  similar_note_threshold: 0.7

# OAuth 2.1 authorization server (SPEC-203). Off by default: it needs an
# `issuer` — the public https URL clients get redirected to — which cannot be
# guessed from the bind address above. Turn it on to connect claude.ai,
# ChatGPT or a phone as a remote connector; per-client `plt_` tokens keep
# working alongside it either way.
#
# Which MCP resources this server issues audience-scoped tokens for is no
# longer set here (SPEC-301): it always follows the gateway's own profiles
# below (or the single `default` profile over every vault, when no `gateway:`
# section is present) — one source of truth for "what this hub serves".
oauth:
  enabled: false
  # issuer: https://hub.example.com
  # Access tokens are short-lived JWTs verified locally by each MCP profile.
  access_token_ttl: 900
  refresh_token_ttl: 2592000
  authorization_code_ttl: 120
  # How long a spent refresh token keeps working, so a connector fanned out
  # over web/phone/desktop converges instead of tearing the grant down.
  # Setting this to 0 means strict single-use — expect re-logins.
  refresh_grace_window: 120
  session_ttl: 43200
  # Self-registered clients unused for this long are garbage-collected.
  # Admin-provisioned machine clients are never pruned.
  client_gc_ttl: 2592000
  client_gc_interval: 3600
  # Sign in with an identity provider instead of the local password
  # (SPEC-204). Uncomment ONE of the blocks below. Setting this removes the
  # password sign-in route entirely — "one door only" (MASTERPLAN §5.5):
  # two doors into the same room mean the weaker one decides how strong the
  # room is. The provider's token is used once, to read the signed-in
  # username, and is never stored.
  # idp:
  #   provider: github
  #   github:
  #     client_id: "..."
  #     client_secret: "..."
  #     allowed_users: ["your-github-username"]
  # idp:
  #   provider: oidc
  #   oidc:
  #     discovery_url: "https://accounts.example.com/.well-known/openid-configuration"
  #     client_id: "..."
  #     client_secret: "..."
  #     allowed_users: ["you@example.com"]
  #     display_name: "Example Workspace"

# The dashboard's own sign-in gate (SPEC-401). Left unset, it follows the
# operating mode above: required when the dashboard is public ('open'), on
# by default when MCP is public but the dashboard is not ('cloud'), and off
# on a private network ('locked'), where the first-run wizard has to be
# reachable before any account exists. Set it yourself to require signing in
# on a private network too — it takes effect once you have set a password
# (`palaia oauth set-password`) or configured a sign-in provider.
# dashboard:
#   require_sign_in: true
#   # Without sign-in, the dashboard answers only at an IP address, a name in
#   # your own network or, in current browsers, an https address. If you open
#   # it over plain http, with a script or with an old browser at a domain of
#   # your own, list the name here. Remove the line before you go back to 3.0.
#   trusted_hosts: [palaia.example.com]

# Public exposure (SPEC-205): how this hub is reached from outside the
# operator's own network in 'cloud'/'open' mode. Purely descriptive — it
# does not change what the hub binds to (see 'host'/'mode' above) — but the
# exposure wizard (dashboard) uses it to fill in the connect-a-client page
# and to run its honest public-URL reachability self-test.
exposure:
  # The https URL this hub is reachable at from outside (a tunnel hostname,
  # or your own reverse proxy's public name). Unset until the wizard's
  # self-test passes, or you set it here yourself.
  # public_url: https://hub.example.com
  # How the public URL above is served: 'tailscale', 'cloudflared', or
  # 'reverse_proxy' (bring-your-own). Purely informational.
  tunnel: null

# The gateway's shape (SPEC-301): which MCP profiles this hub serves, which
# vaults each one mounts, and any per-vault tool renames or per-profile
# built-ins (like the stash tools). Absent (the default, as below) — every
# registered vault is served on one profile named 'default', exactly as
# before this section existed; nothing to change for a zero-config hub.
#
# Uncomment and edit to shape it yourself, or use the dashboard's profile
# editor / `POST /api/gateway/profiles` — either way edits here are picked
# up live, no restart needed, and a REST-made edit is written back here.
#
# gateway:
#   # Per-vault identity overrides (optional — a vault not listed here uses
#   # its own name/purpose and no tool renames, same as always).
#   vaults:
#     - key: work
#       name: work
#       purpose: "Work notes and decisions."
#       tool_renames:
#         search: find
#   # Which profiles exist, and what each one mounts. A profile's `path` is
#   # its identity (the MCP URL segment, and the OAuth resource audience if
#   # OAuth is on) — set once, never renamed; give it a `label` instead if
#   # you want a friendlier display name.
#   #
#   # A vault listed here does not have to exist yet: naming it pre-declares
#   # that this profile will (eventually) serve it, so `oauth.enabled: true`
#   # can be turned on — and its scopes granted — before you have ever run
#   # the dashboard's "create a vault" wizard step. It mounts for real, with
#   # no restart, the moment that vault is created.
#   profiles:
#     - path: default
#       label: Default
#       vaults: [work]
#       stash: false
#       directory: false
#       messenger: false
#       # Other MCP servers this profile also offers, by key (see below).
#       upstreams: [linear]
#   # Other people's MCP servers, connected once here instead of in every
#   # client's own config file. `kind: http` is a server on the internet;
#   # `kind: stdio` is a program palaia starts on this machine and talks to.
#   # Their tools appear as `<namespace>_<tool>` on whichever profiles list
#   # them above, and you can rename any of them.
#   #
#   # API keys and tokens NEVER go in this file. Store the value once (the
#   # dashboard, or `PUT /api/secrets/<name>`) and refer to it by name here;
#   # it is encrypted in secrets.sqlite3 and never shown again.
#   #
#   # palaia does not log in to other services for you: if a service issues
#   # you a token, paste it in yourself. (palaia's own `oauth:` server above
#   # is a different thing — that is how your clients log in to palaia.)
#   upstreams:
#     - key: linear
#       kind: http
#       display_name: Linear
#       url: https://mcp.linear.app/mcp
#       namespace: linear
#       enabled: true
#       auth:
#         header: Authorization
#         value_template: "Bearer {secret}"
#         secret_name: linear-token
#     - key: weather
#       kind: stdio
#       display_name: Weather box
#       command: /usr/local/bin/weather-mcp
#       args: ["--stdio"]
#       env_secrets:
#         WEATHER_API_KEY: weather-key

# The curator (SPEC-206): the background job that turns inbox captures into
# well-placed vault notes. Off by default — it runs a model, which costs
# money. Adding knowledge is autonomous; rewriting, merging or retiring an
# existing note is never autonomous, it becomes a proposal in review/ that
# you approve by flipping its `status` to `approved`.
curator:
  enabled: false
  # The command that runs one curation session. The prompt arrives on the
  # command's stdin; {mcp_config}, {allowed_tools}, {endpoint}, {vault} and
  # {capture_id} are filled in per session. Any CLI that reads a prompt from
  # stdin works here — this is not tied to one provider.
  # The default gives the session nothing but palaia's curator tools: no
  # built-in tools, none of your Claude Code settings or other MCP servers.
  runner_command:
    - claude
    - -p
    - --restricted
    - --tools
    - ''
    - --mcp-config
    - '{mcp_config}'
    - --strict-mcp-config
    - --permission-mode
    - dontAsk
    - --allowed-tools
    - '{allowed_tools}'
    - --output-format
    - text
  # Seconds one session may take before it is killed.
  session_timeout: 300
  # Wait this long after a capture arrives, so a burst becomes one pass.
  debounce_seconds: 30
  # Fallback pass interval, for captures written into inbox/ by hand.
  interval_seconds: 900
  # Attempts before a capture is left alone with `status: curation-failed`.
  max_attempts: 3
  # Apply approved proposals in the same pass (no model is ever involved in
  # applying one). Turn off to apply them yourself with
  # `palaia curator apply`.
  auto_apply: true
  # The curator's own token, from `palaia curator token`. Prefer the
  # PALAIA_CURATOR_TOKEN environment variable over writing it here.
  # token:
  # Where a session reaches this hub. Defaults to http://<host>:<port>.
  # endpoint:

# The marketplace's curated add-on index (MASTERPLAN §5.3): where to fetch
# palaia's signed, curated list of add-ons from, and the Ed25519 public key
# (raw 32 bytes, base64) the document must be signed with. null uses the
# built-in defaults. Set both when you publish your own signed index (see
# v3/tools/README.md); until then the marketplace lists palaia's official add-ons
# and the entries added by hand.
# Changing index_url alone cannot make the hub trust a different signer —
# public_key is the trust anchor, which is why it lives only in this
# owner-only file and can never be set over the dashboard or REST.
market:
  index_url: null
  public_key: null

# Where this hub writes its own backups. Empty (as below) means it writes
# none by itself: you download one from the dashboard, or run
# `palaia backup` on this machine. Name a directory here and
# `palaia backup --target <name>` (or the dashboard's run action)
# writes the very same archive into it — no browser involved, which is what
# makes a mounted NAS path work.
#
# That archive is EVERYTHING, including the keys for connected tools: only
# point a target at a place you would store a password. `keep_last` deletes
# this hub's own older archives in that directory once there are more than
# that many; set it to null to keep every one of them.
#
# `interval_hours` has the running hub write to every target by itself,
# that many hours apart (at least 1). Leave it out (the default) and nothing
# is written unless you ask. The clock survives a restart: a hub that was
# down when a backup was due writes one shortly after it starts again.
#
# backup:
#   interval_hours: 24
#   targets:
#     - type: local_directory
#       name: server
#       path: /backups
#       keep_last: 7

# SPEC-501: which release stream this image came from, and how it was
# installed. Neither is meant to be hand-edited on a normal install — the
# container image bakes `channel` in at build time (baked from the image tag:
# `stable` for a release, `beta` for a pre-release, `edge` for every `main`
# build); the installer, the Raspberry Pi image and the documented
# `docker run` commands set `deployment` through PALAIA_INSTALL, the compose
# file and each app-store package through PALAIA_DEPLOYMENT. `deployment`
# decides which update command the dashboard shows where it has no update
# button; an `edge` image is never checked for updates. Neither changes how
# the hub itself runs.
#   channel: edge | beta | stable
#   deployment: installer | pi | docker | compose | umbrel | casaos |
#               runtipi | truenas | unknown
channel: edge
deployment: unknown

# Which updates this hub offers you (SPEC-501, amendment 2026-12-09) — your
# choice, changeable in the dashboard under Settings › Updates:
#   stable — releases only (the default)
#   beta   — test versions too: whichever of the newest release and the
#            newest test version is newer
# update_channel: stable

# The time zone every schedule is read in: the palaia agents' and the time
# palaia tidies up. Changeable in the dashboard next to any schedule. Without
# it, the server's own time zone applies (UTC in the container).
# timezone: Europe/Berlin
"""
)


class ConfigError(RuntimeError):
    """Raised when the hub configuration cannot be loaded or is invalid.

    The message always names the config file path, the offending key, and a
    concrete fix, per SPEC-101's acceptance criteria.
    """


# RFC 6598 shared address space (100.64.0.0/10) — the CGNAT range Tailscale
# and similar tailnets hand out. Not covered by ipaddress.is_private, so it
# is checked separately below.
_SHARED_ADDRESS_SPACE = ipaddress.ip_network("100.64.0.0/10")


def _is_private_bind_host(host: str) -> bool:
    """Is ``host`` a bind address that stays off the public internet?

    True for loopback, RFC1918 private ranges, link-local, and the
    Tailscale/tailnet CGNAT range. False for a wildcard bind (``0.0.0.0``/
    ``::`` — reachable on every interface a box has, public ones included),
    an unrecognized literal address, or anything that is not a literal IP
    (a hostname cannot be checked without a DNS lookup, so it is rejected
    rather than trusted).
    """
    if host.lower() == "localhost":
        return True
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    if addr.is_unspecified:
        return False
    if addr in _SHARED_ADDRESS_SPACE:
        return True
    return bool(addr.is_private or addr.is_loopback or addr.is_link_local)


class RecallSettings(BaseModel):
    """Decay-scoring weights for recall ranking (SPEC-106).

    Kept in the hub config rather than hardcoded because ranking quality is
    corpus-shaped: a vault of dated meeting notes wants recency to dominate,
    a vault of standing rules wants significance to. Every field maps
    one-to-one onto :class:`palaia_hub.recall.RankingWeights`; the bounds
    below are what keeps a typo from silently producing nonsense scores
    (a negative weight would *penalize* fresh notes).
    """

    model_config = ConfigDict(extra="forbid")

    recency_weight: float = Field(default=0.25, ge=0.0, le=10.0)
    access_weight: float = Field(default=0.15, ge=0.0, le=10.0)
    significance_weight: float = Field(default=0.25, ge=0.0, le=10.0)
    half_life_days: float = Field(default=30.0, gt=0.0)
    access_saturation: float = Field(default=20.0, gt=0.0)
    access_half_life_days: float = Field(default=90.0, ge=0.0)
    centrality_saturation: float = Field(default=12.0, gt=0.0)
    centrality_weight: float = Field(default=0.35, ge=0.0, le=1.0)
    unknown_recency: float = Field(default=0.5, ge=0.0, le=1.0)


class NudgeSettings(BaseModel):
    """Smart Nudge tuning (issue #301), today only the similar-note check.

    The check (issue #187) warns after ``write``/``capture`` when the new note
    means nearly the same as an existing one. The threshold is a true cosine
    similarity; the lower bound stops a typo from turning every write into a
    warning (unrelated notes score ~0.1 on the default model, ~0.5 on
    bge-small), and the default is measured — see
    :data:`palaia_hub.nudges.DEFAULT_SIMILAR_NOTE_THRESHOLD`.
    """

    model_config = ConfigDict(extra="forbid")

    similar_note_check: bool = True
    similar_note_threshold: float = Field(default=DEFAULT_SIMILAR_NOTE_THRESHOLD, ge=0.5, le=1.0)

    @property
    def effective_similar_note_threshold(self) -> float | None:
        """The threshold the vault service is built with; ``None`` = check off."""
        return self.similar_note_threshold if self.similar_note_check else None


class GitHubIdpSettings(BaseModel):
    """ "Sign in with GitHub" (SPEC-204). Zero scopes are ever requested —
    the token is used once to read the signed-in username, then discarded.
    """

    model_config = ConfigDict(extra="forbid")

    client_id: str
    client_secret: str
    #: Usernames allowed to sign in, compared case-folded (GitHub usernames
    #: are themselves case-insensitive, so this matches the provider's own
    #: notion of identity rather than a stricter one of ours).
    allowed_users: list[str] = Field(min_length=1)


class OidcIdpSettings(BaseModel):
    """A generic OpenID Connect provider (SPEC-204), discovery-configured.

    Only the discovery URL, a client id/secret and an allow-list are asked
    for — every endpoint the flow needs comes from the provider's own
    ``/.well-known/openid-configuration`` document, fetched once and reused
    for the life of the process.
    """

    model_config = ConfigDict(extra="forbid")

    discovery_url: str
    client_id: str
    client_secret: str
    allowed_users: list[str] = Field(min_length=1)
    #: The claim in the provider's user-info response that carries the
    #: username to check against ``allowed_users``. ``preferred_username``
    #: is the OIDC-standard field for this; some providers only populate
    #: ``email``, so it is configurable.
    username_claim: str = "preferred_username"
    #: The provider's plain-language name, e.g. ``"Acme Workspace"``. Shown
    #: on the sign-in button as "Sign in with {display_name}" — the jargon
    #: rule (no protocol acronyms user-facing) means this hub cannot invent
    #: a generic label on the operator's behalf.
    display_name: str = Field(min_length=1)

    @model_validator(mode="after")
    def _check_discovery_url(self) -> OidcIdpSettings:
        if not self.discovery_url.lower().startswith("https://"):
            raise ValueError(
                "oauth.idp.oidc.discovery_url must be an https URL. Fix: use the "
                "provider's `.well-known/openid-configuration` https URL."
            )
        return self


class IdpSettings(BaseModel):
    """Which identity provider (if any) fronts sign-in, and its settings.

    **One door only** (MASTERPLAN §5.5): when this is set, the local owner
    password route is not registered at all — see
    :mod:`palaia_hub.oauth.routes`. Exactly one of ``github``/``oidc`` must
    be present, matching ``provider``.
    """

    model_config = ConfigDict(extra="forbid")

    provider: Literal["github", "oidc"]
    github: GitHubIdpSettings | None = None
    oidc: OidcIdpSettings | None = None

    @model_validator(mode="after")
    def _check_matching_block(self) -> IdpSettings:
        block = self.github if self.provider == "github" else self.oidc
        if block is None:
            raise ValueError(
                f"oauth.idp.provider is {self.provider!r} but oauth.idp.{self.provider} "
                f"is not set. Fix: add an `oauth.idp.{self.provider}:` block with its "
                f"settings, or change `provider`."
            )
        other = "oidc" if self.provider == "github" else "github"
        if getattr(self, other) is not None:
            raise ValueError(
                f"oauth.idp.provider is {self.provider!r} but oauth.idp.{other} is also "
                f"set. Fix: remove the `oauth.idp.{other}:` block — only one identity "
                f"provider may be configured at a time."
            )
        return self


class OAuthSettings(BaseModel):
    """The OAuth 2.1 authorization server's settings (SPEC-203).

    Kept here, next to :class:`RecallSettings`, for the same reason: it is
    part of the hub's own ``config.yaml`` surface, and the package that
    consumes it (:mod:`palaia_hub.oauth`) must not be imported by this module
    (it imports *this* one). Every field maps one-to-one onto behaviour in
    that package.

    ``enabled`` is off by default: turning the hub into an authorization
    server requires an ``issuer`` — the public URL clients will be redirected
    to — which cannot be guessed from a bind address.
    """

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    #: Public issuer identifier, e.g. ``https://hub.example.com``. Required
    #: when ``enabled``; every metadata document, ``iss`` claim and canonical
    #: audience is derived from it.
    issuer: str | None = None
    #: Access-token lifetime. Minutes, not hours: access tokens are
    #: self-contained JWTs that the resource side verifies locally, so the
    #: only thing bounding a leaked one is its expiry.
    access_token_ttl: int = Field(default=900, ge=60, le=3600)
    #: Refresh-token lifetime (sliding — each rotation issues a fresh TTL).
    refresh_token_ttl: int = Field(default=30 * 24 * 3600, ge=300)
    #: Authorization-code lifetime. RFC 6749 §4.1.2 recommends ≤ 10 minutes;
    #: a code is exchanged within seconds in practice.
    authorization_code_ttl: int = Field(default=120, ge=10, le=600)
    #: How long a *spent* refresh token keeps working (the multi-device
    #: fan-out lesson, MASTERPLAN §5.5). 0 means strict single-use, which is
    #: exactly the setting that caused daily re-logins in the prototype.
    refresh_grace_window: int = Field(default=120, ge=0, le=3600)
    #: Browser login-session lifetime.
    session_ttl: int = Field(default=12 * 3600, ge=300)
    #: How long an unused self-registered client is kept before the GC prunes
    #: it. Machine and admin clients are never pruned.
    client_gc_ttl: int = Field(default=30 * 24 * 3600, ge=3600)
    #: Minimum interval between GC passes (it is triggered opportunistically
    #: from the token/registration endpoints).
    client_gc_interval: int = Field(default=3600, ge=60)
    #: **Deprecated (SPEC-301), ignored.** Used to be how an operator named
    #: which MCP profiles this authorization server issues tokens for — a
    #: bridge from before the gateway's own shape reached ``config.yaml``.
    #: Now the AS always reads that from the gateway's own profiles (the
    #: ``gateway:`` section below, or the single ``default`` profile when
    #: that section is absent) — one source of truth for "what this hub
    #: serves", per SPEC-301 deliverable #3. Kept only so an old
    #: ``config.yaml`` that still sets this parses without error; see
    #: :func:`load_config`'s deprecation warning. Fix: delete this key.
    profiles: list[str] = Field(default_factory=list)
    #: An identity provider fronting sign-in (SPEC-204). ``None`` (default)
    #: keeps the local owner password as the only door; setting this removes
    #: the password route entirely rather than adding a second door next to
    #: it (MASTERPLAN §5.5's "one door only" rule).
    idp: IdpSettings | None = None

    @model_validator(mode="after")
    def _warn_deprecated_profiles(self) -> OAuthSettings:
        if self.profiles:
            message = (
                "config.yaml: `oauth.profiles` is deprecated and no longer read — "
                "the OAuth server now always issues tokens for the gateway's own "
                "tool sets (`gateway.profiles`, or the single 'default' tool set "
                "when that section is absent). Fix: remove `oauth.profiles` from "
                "config.yaml."
            )
            # Issue #396: a DeprecationWarning is hidden by Python's default
            # filters outside __main__, so operators never saw it. The log
            # line is what reaches them; the warning stays for tooling.
            logger.warning(message)
            warnings.warn(message, DeprecationWarning, stacklevel=2)
        return self


class ExposureSettings(BaseModel):
    """Public-exposure metadata (SPEC-205): descriptive, not enforcing.

    Distinct from ``mode``/``host``/``auth_enabled`` above: those decide
    what the hub *does* (bind address, whether it refuses to start without
    auth); this section records what the operator has told the hub about
    how a tunnel or reverse proxy makes it reachable, so the exposure
    wizard can fill in the connect-a-client page and self-test the public
    URL without asking twice. Leaving it unset changes nothing else.
    """

    model_config = ConfigDict(extra="forbid")

    #: The https URL this hub is reachable at from outside the operator's
    #: own network. Not validated against ``host``/``mode`` here — the
    #: wizard's self-test (``palaia_hub.modes.selftest``) is what actually
    #: confirms it resolves and answers, honestly, rather than this model
    #: pretending to.
    public_url: str | None = None
    #: How ``public_url`` is served. Purely informational — it only
    #: changes which copy-paste config the wizard offers, never the hub's
    #: own behavior.
    tunnel: Literal["tailscale", "cloudflared", "reverse_proxy"] | None = None


class DashboardSettings(BaseModel):
    """The dashboard's own admin session gate (SPEC-401).

    One knob, and it is deliberately three-valued: ``None`` (the default,
    and what a config.yaml with no ``dashboard:`` section parses to) means
    "whatever this operating mode requires" — mandatory in ``open``, on in
    ``cloud``, off in ``locked``. See
    :func:`palaia_hub.admin_session.sign_in_required` for why each mode
    defaults that way; an explicit ``true``/``false`` overrides it in
    ``locked`` and ``cloud``, and ``open`` refuses ``false`` outright (a
    public dashboard with no sign-in is the one combination the masterplan's
    mode table rules out).
    """

    model_config = ConfigDict(extra="forbid")

    #: ``None`` = follow the operating mode's own policy.
    require_sign_in: bool | None = None

    #: Names besides palaia's own at which the dashboard answers without a
    #: sign-in (:mod:`palaia_hub.security.own_address`).
    trusted_hosts: list[str] = Field(default_factory=list)


class GatewayVaultSettings(BaseModel):
    """One vault's gateway identity override (SPEC-301 deliverable #1).

    A vault registered with :class:`~palaia_hub.vault.VaultRegistry` but
    absent from ``gateway.vaults`` uses its own name/purpose and no tool
    renames — exactly as before this section existed. Listing it here
    overrides the display name, one-line purpose, and/or per-tool renames
    (SPEC-105's ``tool_renames``: base action name → desired tool name,
    applied wherever this vault is mounted) that the gateway actually
    builds tools from.

    Deliberately duplicated here rather than importing
    :class:`palaia_hub.gateway.config.VaultMountConfig` directly: this
    module must stay importable without pulling in the gateway package
    (which imports fastmcp) — see :data:`_DEFAULT_CURATOR_COMMAND`'s
    comment above for the same rule applied to the curator. A test
    (``tests/gateway/test_settings_bridge.py``) asserts the two shapes
    never drift apart.
    """

    model_config = ConfigDict(extra="forbid")

    key: str
    #: Display name shown in tool names (e.g. ``work`` → ``work_memory_*``).
    #: ``None`` keeps the vault's own name (the registry key, normally).
    name: str | None = None
    #: One-line purpose leading every one of this vault's tool descriptions.
    #: ``None`` keeps whatever the vault's own manifest declares.
    purpose: str | None = None
    #: Base action name → desired tool name (pre-namespace). Invalid
    #: characters are sanitized with a warning at build time, same as any
    #: other rename (SPEC-105).
    tool_renames: dict[str, str] = Field(default_factory=dict)


class GatewayProfileSettings(BaseModel):
    """One MCP profile's shape (SPEC-301 deliverable #1).

    ``path`` is this profile's permanent identity — the MCP mount segment
    and (when OAuth is on) its resource audience. It is set once, here or
    via ``POST /api/gateway/profiles``, and never renamed afterwards; use
    ``label`` for a friendly display name instead. See
    :class:`palaia_hub.gateway.config.ProfileConfig`'s docstring for why.
    """

    model_config = ConfigDict(extra="forbid")

    path: str
    label: str | None = None
    vaults: list[str] = Field(default_factory=list)
    #: Mount the stash tool family inside this profile too (SPEC-202/301).
    stash: bool = False
    #: Mount the session directory tool family inside this profile too
    #: (SPEC-402), same opt-in shape as ``stash`` above.
    directory: bool = False
    #: Mount the messenger tool family inside this profile too (SPEC-403),
    #: same opt-in shape again. Refused on the curator profile — see
    #: ``palaia_hub.gateway.config.ProfileConfig``.
    messenger: bool = False
    #: Mount the Telegram tool family inside this profile (issue #411), same
    #: opt-in shape again. Refused on the curator profile, and it grants
    #: nothing on its own: which bots and chats the profile may address is
    #: ``telegram.grants`` below, default-deny. See
    #: ``palaia_hub.gateway.config.ProfileConfig``.
    telegram: bool = False
    #: Final (post-namespace) tool names hidden from this profile (SPEC-305
    #: deliverable #3). See ``palaia_hub.gateway.config.ProfileConfig``.
    hidden_tools: list[str] = Field(default_factory=list)
    #: Expose ``find_tool``/``invoke_tool`` instead of the full surface
    #: (SPEC-305 deliverable #4). See ``ProfileConfig``.
    semantic_routing: bool = False
    #: External MCP servers (SPEC-302) mounted into this profile, by key —
    #: each has to appear in ``gateway.upstreams`` below. Listing a server
    #: there connects it; listing it *here* is what exposes its tools to the
    #: clients using this profile.
    upstreams: list[str] = Field(default_factory=list)


class GatewaySettings(BaseModel):
    """The ``gateway:`` config.yaml section (SPEC-301): profiles as
    first-class, operator-editable configuration.

    Absent (``None`` on :class:`HubConfig`, the default) — the gateway is
    built exactly as it always has been: one profile named ``default``
    mounting every registered vault, no renames, no stash. Present with an
    empty ``profiles`` list — same default, so adding ``gateway:\\n  vaults:
    ...`` alone (identity overrides, no profile shape yet) changes nothing
    about which profiles exist. Present with ``profiles`` populated — that
    list is authoritative for which profiles exist and what each mounts;
    see :mod:`palaia_hub.gateway.settings_bridge` for how it is resolved
    against the vaults actually registered, and how a runtime
    create/edit/delete through ``POST /api/gateway/profiles`` is written
    back here.

    The curator's own profile (``/mcp/curator``, SPEC-206) is never listed
    here — it is synthesized separately from ``curator.enabled``, the same
    way it always was; this section is only ever the *ordinary* profiles.
    """

    model_config = ConfigDict(extra="forbid")

    vaults: list[GatewayVaultSettings] = Field(default_factory=list)
    profiles: list[GatewayProfileSettings] = Field(default_factory=list)
    #: External MCP servers this hub connects (SPEC-302). Unlike the two
    #: lists above, this one is **not** duplicated from the gateway package
    #: — :class:`palaia_hub.upstream.models.UpstreamConfig` is imported
    #: directly, because that module was written to be import-free with
    #: respect to the rest of ``palaia_hub`` for exactly this reason (see
    #: its docstring). One shape, no twin to keep in sync; the "duplicate it
    #: to stay fastmcp-free" rule the two settings classes above follow is
    #: satisfied here by the *model* being fastmcp-free instead.
    #:
    #: Credentials are never stored here: an entry names the secret it needs
    #: (:class:`~palaia_hub.upstream.models.UpstreamAuthConfig.secret_name`,
    #: ``env_secrets``) and the value lives encrypted in
    #: ``<home>/secrets.sqlite3``.
    upstreams: list[GatewayUpstreamSettings] = Field(default_factory=list)


class CuratorSettings(BaseModel):
    """The curator's settings (SPEC-206).

    ``enabled`` is off by default: the curator spends money. Turning it on
    mounts the curator MCP profile (``/mcp/curator``, narrowed and guarded —
    see :mod:`palaia_hub.curator.profile`) and starts the scheduled runner.

    ``runner_command`` is the provider-neutral seam the SPEC requires: the
    default is a headless ``claude -p`` reading its prompt from stdin, but
    any CLI that does the same works. Placeholders ``{mcp_config}``,
    ``{allowed_tools}``, ``{endpoint}``, ``{vault}`` and ``{capture_id}`` are
    substituted per session (:class:`palaia_hub.curator.session.
    SubprocessSessionRunner`).
    """

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    #: The command that runs one curation session. See the class docstring.
    runner_command: list[str] = Field(default_factory=lambda: list(_DEFAULT_CURATOR_COMMAND))
    #: Seconds a single session may take before it is killed.
    session_timeout: float = Field(default=300.0, gt=0.0, le=3600.0)
    #: Seconds to wait after an ``inbox.captured`` event, so a burst of
    #: captures coalesces into one curation pass.
    debounce_seconds: float = Field(default=30.0, ge=0.0, le=3600.0)
    #: Seconds between fallback passes when no event arrives (captures
    #: written into ``inbox/`` by hand produce no event).
    interval_seconds: float = Field(default=900.0, ge=60.0)
    #: Attempts before a capture is retired with ``status: curation-failed``.
    max_attempts: int = Field(default=3, ge=1, le=10)
    #: Apply approved proposals automatically in the same pass. The apply
    #: path has no model in it (SPEC-206 rule 4), so this only decides *when*
    #: an approved proposal is executed, never *whether* a human approved it.
    auto_apply: bool = True
    #: The curator token (profile ``curator``). Prefer the
    #: ``PALAIA_CURATOR_TOKEN`` environment variable — a token in a config
    #: file is a secret in a config file. Mint one with
    #: ``palaia curator token``.
    token: str | None = None
    #: The base URL a curation session reaches this hub at. Defaults to
    #: ``http://<host>:<port>`` from the settings above, which is right for
    #: the normal case (the session runs on the same machine as the hub).
    endpoint: str | None = None

    @field_validator("runner_command")
    @classmethod
    def _upgrade_superseded_default(cls, value: list[str]) -> list[str]:
        """An earlier release's default, spelled out in config.yaml, is the default."""
        if tuple(value) in _SUPERSEDED_CURATOR_COMMANDS:
            return list(_DEFAULT_CURATOR_COMMAND)
        return value


class MarketSettings(BaseModel):
    """The marketplace's curated-index source (SPEC-303 deliverable #2).

    Both the index *URL* and the Ed25519 *public key* the document must
    verify against are configurable here — and **only** here. The key is
    the trust anchor, so it is deliberately reachable through nothing but
    this owner-only (``0600``) file: no REST route, no dashboard control
    and no environment of a marketplace add-on can move it, and a
    ``config.yaml`` edit already implies control of the host.

    Both unset (the default) means **no curated index**: palaia publishes
    none for 3.0.0, and the marketplace lists palaia's official add-ons (bundled
    with the release) and manually added entries and says so (issue #409). Set
    both to follow a published index; one without the other is a configuration
    error, since a URL without its key could never verify and a key without a
    URL does nothing. See ``v3/tools/README.md`` for publishing an index of your
    own (issue #321).
    """

    model_config = ConfigDict(extra="forbid")

    #: Where the signed index lives; ``None`` = no curated index.
    index_url: str | None = None
    #: The raw 32-byte Ed25519 public key, base64, the index is signed with.
    public_key: str | None = None

    @model_validator(mode="after")
    def _check_public_key(self) -> MarketSettings:
        if (self.index_url is None) != (self.public_key is None):
            raise ValueError(
                "market.index_url and market.public_key go together: a URL without the key "
                "it is signed with could never verify, and a key without a URL does nothing. "
                "Fix: set both (v3/tools/README.md), or neither for no curated index."
            )
        if self.public_key is None:
            return self
        try:
            raw = base64.b64decode(self.public_key, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError(
                "market.public_key is not valid base64. Fix: paste the public key "
                "exactly as `sign_market_index.py gen-key` printed it."
            ) from exc
        if len(raw) != 32:
            raise ValueError(
                f"market.public_key decodes to {len(raw)} bytes, not the 32 of a raw "
                "Ed25519 public key. Fix: paste the public key exactly as "
                "`sign_market_index.py gen-key` printed it."
            )
        return self


#: A backup target's name: lowercase, digits and dashes. It is the operator's
#: handle for one destination — it appears in ``palaia backup --target``,
#: in the ``/api/backup/targets/{name}/run`` path and in every
#: ``backup.target.*`` event — so it is kept to the same slug shape every
#: other path segment in this hub uses rather than accepting spaces and
#: slashes that would have to be escaped at three call sites.
_BACKUP_TARGET_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")

#: The target kinds this release can actually write to. Issue #297 designs
#: three; only the first is implemented, and a config naming one of the
#: others is refused loudly (see :meth:`LocalDirectoryBackupTarget.
#: _reject_unimplemented_kind`) rather than accepted and silently never run.
IMPLEMENTED_BACKUP_TARGET_KINDS = ("local_directory",)


class LocalDirectoryBackupTarget(BaseModel):
    """A directory this hub writes its own archive into (issue #297).

    The first of the three targets that issue designs, and the one that
    "must always work": no browser, no network, no credentials — the hub
    writes the same ``tar.gz`` ``GET /api/backup`` streams (and
    ``palaia backup`` writes by hand) into a directory the operator
    chose, typically a mounted NAS share.

    ``path`` must be **absolute**: this runs in a container and under a
    service manager, where a relative path resolves against a working
    directory neither the operator nor this code can predict.

    ``keep_last`` is the retention half of "a simple interval/retention
    setting" the issue asks for — how many of *this target's own* archives
    to keep in that directory. Nothing else there is ever touched; see
    :meth:`palaia_hub.backup_targets.LocalDirectoryTarget.prune`.
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["local_directory"] = "local_directory"
    #: The operator's handle for this destination. Unique across targets.
    name: str
    #: The absolute directory to write into. ``~`` is expanded when the
    #: target is built (:func:`palaia_hub.backup_targets.build_targets`).
    path: str
    #: Keep this many of this target's archives, deleting the oldest beyond
    #: it. ``null`` keeps every archive forever — honest, and a real choice
    #: for a directory an operator prunes with their own tooling.
    keep_last: int | None = Field(default=7, ge=1, le=1000)

    @field_validator("type", mode="before")
    @classmethod
    def _reject_unimplemented_kind(cls, value: object) -> object:
        """Name the two targets that are designed but not built yet.

        Pydantic's own message for a ``Literal`` mismatch ("Input should be
        'local_directory'") would leave an operator who wrote
        ``type: git_remote`` — straight out of issue #297's own description
        — guessing whether they mistyped it or whether it does not exist
        yet. It does not exist yet, and this says so.
        """
        if isinstance(value, str) and value not in IMPLEMENTED_BACKUP_TARGET_KINDS:
            raise ValueError(
                f"backup target type {value!r} is not implemented in this release. The one "
                f"kind a hub can write to today is 'local_directory' — a directory on this "
                f"machine or a mounted share. A user-defined external target and a "
                f"per-vault git remote push are designed (issue #297) but not built, and "
                f"are refused here rather than accepted into a config that would then "
                f"never produce a backup."
            )
        return value

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        if not _BACKUP_TARGET_NAME_RE.match(value):
            raise ValueError(
                f"backup target name {value!r} is not usable: it names a URL path segment "
                f"and a command-line argument. Fix: use lowercase letters, digits and "
                f"dashes, starting with a letter or digit (e.g. 'nas')."
            )
        return value

    @field_validator("path")
    @classmethod
    def _check_path(cls, value: str) -> str:
        expanded = Path(value).expanduser()
        if not expanded.is_absolute():
            raise ValueError(
                f"backup target path {value!r} must be absolute — the hub runs as a "
                f"service (and in a container), where a relative path resolves against a "
                f"working directory you cannot predict. Fix: write the full path, e.g. "
                f"'/mnt/nas/palaia-backups'."
            )
        return value


class BackupSettings(BaseModel):
    """Where this hub writes its own backups (issue #297).

    Empty by default: SPEC-604's floor — the dashboard download and
    ``palaia backup`` — keeps working untouched with no ``backup:``
    section at all, and a hub only ever writes an archive somewhere on its
    own once an operator has named that somewhere here.

    **Every archive here is the full one**, secret store and key included
    (see :mod:`palaia_hub.backup` for what that means), which is why a
    target type may only carry it when it is secret-safe by construction —
    a rule enforced in code, not by a comment, in
    :meth:`palaia_hub.backup_targets.BackupTarget.run`.
    """

    model_config = ConfigDict(extra="forbid")

    targets: list[LocalDirectoryBackupTarget] = Field(default_factory=list)
    #: Issue #438: the interval half of "a simple interval/retention
    #: setting" (#297) — retention is each target's own ``keep_last``. Set,
    #: the running hub writes to every target this many hours apart
    #: (:class:`palaia_hub.backup_schedule.BackupScheduler`). ``None`` (the
    #: default) schedules nothing: a hub writes an archive by itself only once
    #: an operator has asked for it. At least one hour — every run is the
    #: *full* archive, and a shorter interval would mostly measure how fast
    #: retention can delete what the previous run just wrote.
    interval_hours: float | None = Field(default=None, ge=1.0, le=24.0 * 366)

    @model_validator(mode="after")
    def _check_schedule_has_somewhere_to_write(self) -> BackupSettings:
        """An interval with no target would validate into a hub that looks
        scheduled and never writes a byte — refused, the same way an
        unimplemented target ``type`` is."""
        if self.interval_hours is not None and not self.targets:
            raise ValueError(
                "backup.interval_hours is set, but no backup.targets are configured — the "
                "schedule would have nowhere to write, and would never produce a backup. "
                "Fix: add a target under `backup.targets`, or remove `interval_hours`."
            )
        return self

    @model_validator(mode="after")
    def _check_names_are_unique(self) -> BackupSettings:
        seen: set[str] = set()
        for target in self.targets:
            if target.name in seen:
                raise ValueError(
                    f"two backup targets are both named {target.name!r}. A name picks one "
                    f"destination on the command line and in the REST path, so it has to "
                    f"mean one thing. Fix: rename one of them."
                )
            seen.add(target.name)
        return self


class HubConfig(BaseModel):
    """Validated hub configuration, merged from defaults/file/env."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["locked", "cloud", "open"] = "locked"
    host: str = "127.0.0.1"
    #: Issue #369: out of range used to pass validation and crash at bind
    #: with a uvicorn traceback; now it is a config error naming the key.
    port: int = Field(8420, ge=1, le=65535)
    log_level: Literal["debug", "info", "warning", "error"] = "info"
    log_format: Literal["human", "json"] = "human"
    graceful_shutdown_timeout: float = Field(30.0, ge=0)
    auth_enabled: bool = True
    #: Which release stream this *image* came from (SPEC-501). Baked into
    #: the container image at build time (``PALAIA_CHANNEL``) from the GHCR
    #: tag the image was published under — a release tag becomes ``stable``
    #: (or ``beta`` for a pre-release), a plain ``main`` build stays
    #: ``edge``. Since the amendment of 2026-12-09 it no longer decides what
    #: the update check compares against (that is ``update_channel``); it
    #: stays visible as the image's own channel, and an ``edge`` image is
    #: never version-checked.
    channel: Literal["edge", "beta", "stable"] = "edge"
    #: Which updates this hub offers (SPEC-501 amendment 2026-12-09): the
    #: user's own setting, changed in Settings › Updates or through
    #: :class:`palaia_hub.update_service.UpdateService`. ``stable`` offers
    #: final releases only; ``beta`` offers the newer of the newest release
    #: and the newest test version. Deliberately not an environment
    #: override: the dashboard writes it to this file, and an environment
    #: variable would silently undo that choice on the next start.
    update_channel: Literal["stable", "beta"] = "stable"
    #: The time zone every schedule is read in (issue #1365), an IANA name;
    #: ``None`` is the server's own. Changed in the dashboard, which writes
    #: it to this file; no environment override for the same reason as above.
    timezone: str | None = None
    #: How this hub was installed (SPEC-501, issue #822) — purely
    #: descriptive, like ``exposure`` above. ``installer``, ``pi`` and
    #: ``docker`` come from ``PALAIA_INSTALL`` (``get-palaia.sh``, the
    #: Raspberry Pi image, the documented ``docker run`` commands);
    #: ``compose`` and the app stores from ``PALAIA_DEPLOYMENT`` (the shipped
    #: ``docker-compose.yml``, each store package's manifest). Only changes
    #: what the dashboard shows where it has no update button: the one
    #: command that installs the update here, or the store that does.
    deployment: Literal[
        "installer", "pi", "docker", "compose", "umbrel", "casaos", "runtipi", "truenas", "unknown"
    ] = "unknown"
    recall: RecallSettings = Field(default_factory=RecallSettings)
    #: Smart Nudge tuning — the similar-note check (issue #187).
    nudges: NudgeSettings = Field(default_factory=NudgeSettings)
    oauth: OAuthSettings = Field(default_factory=OAuthSettings)
    curator: CuratorSettings = Field(default_factory=CuratorSettings)
    #: Which model the curator and consolidation use (SPEC-701): an AI tool
    #: on the palaia server, an API key, or none. See
    #: :class:`palaia_hub.aitools.model_settings.ModelSettings`.
    model: ModelSettings = Field(default_factory=ModelSettings)
    exposure: ExposureSettings = Field(default_factory=ExposureSettings)
    market: MarketSettings = Field(default_factory=MarketSettings)
    #: Where this hub writes its own backups (issue #297). Empty by default.
    backup: BackupSettings = Field(default_factory=BackupSettings)
    #: The dashboard's admin session gate (SPEC-401).
    dashboard: DashboardSettings = Field(default_factory=DashboardSettings)
    #: The gateway's profiles/vault-identity shape (SPEC-301). ``None`` (the
    #: default, and what an old config.yaml with no ``gateway:`` section
    #: parses to) means "today's zero-config behavior": every vault on one
    #: ``default`` profile. See :class:`GatewaySettings`.
    gateway: GatewaySettings | None = None
    #: The Telegram connector (issue #411). ``None`` (the default, and what
    #: a config.yaml with no ``telegram:`` section parses to) means the
    #: connector does not exist on this hub: no poller, no webhook endpoint,
    #: and every profile's ``telegram: true`` flag mounts nothing. Bot
    #: tokens are never stored here — a bot names the *secret* that holds
    #: its token, exactly as an upstream does. See
    #: :class:`palaia_hub.telegram.models.TelegramSettings`.
    telegram: TelegramSettings | None = None
    #: How everything palaia runs reaches the internet (SPEC-709): direct,
    #: a proxy or a Tailscale exit node, server-wide with per-component
    #: overrides. Written by ``PUT /api/network``; its two credentials are
    #: secrets, never here. See :class:`palaia_hub.netroute.settings.NetworkSettings`.
    network: NetworkSettings = Field(default_factory=NetworkSettings)

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str | None) -> str | None:
        if value:
            zone_named(value)
        return value or None

    @model_validator(mode="before")
    @classmethod
    def _refuse_credential_gateway_test(cls, data: Any) -> Any:
        """SPEC-705: the gateway's test seam is never configuration.

        It redirects bound hosts to other addresses and trusts an extra CA,
        so a test target copied into a real hub's config.yaml would receive
        real credentials. Only the test entry point
        (``server/tests/credentials/seam_hub.py``) injects it, in code; a
        config naming it is refused in every mode.
        """
        if isinstance(data, dict) and "credential_gateway_test" in data:
            raise ValueError(
                "credential_gateway_test is not a setting: it would send credentials to "
                "other addresses, and palaia's automated tests set it in code. "
                "Fix: remove credential_gateway_test from config.yaml."
            )
        return data

    @model_validator(mode="after")
    def _check_telegram_references(self) -> HubConfig:
        """Refuse a ``telegram:`` section whose cross-references dangle.

        Pydantic has already checked every model's own shape by the time
        this runs; what it cannot see is a route naming a bot that is not
        configured — which is not a crash but something worse, a rule that
        silently never matches. Raised as a ``ValueError`` so it arrives
        through :func:`load_config`'s ordinary validation-error path, with
        the file path and the key named.
        """
        if self.telegram is not None:
            try:
                self.telegram.check_consistency()
            except TelegramConfigError as exc:
                raise ValueError(str(exc)) from exc
        return self

    def curator_endpoint(self) -> str:
        """The base URL a curation session reaches this hub at (SPEC-206)."""
        configured = (self.curator.endpoint or "").strip().rstrip("/")
        if configured:
            return configured
        host = "127.0.0.1" if self.host in ("0.0.0.0", "::") else self.host
        return f"http://{host}:{self.port}"

    @model_validator(mode="after")
    def _check_operating_mode_policy(self) -> HubConfig:
        """MASTERPLAN §5.5's per-mode auth policy, enforced in code (SPEC-108).

        ``cloud``/``open`` MUST have auth on — those modes exist to make MCP
        endpoints reachable off the operator's own network, and the hub must
        never serve one that way with no token check. ``cloud`` additionally
        keeps its bind address private: the hub has one listener for both
        the MCP endpoints and the admin dashboard, and the dashboard must
        stay VPN/tailnet-only in ``cloud`` mode (masterplan's mode table) —
        so for Phase 1 (no dual-listener/reverse-proxy split yet), reaching
        the public internet in ``cloud`` mode means a tunnel (Tailscale
        Funnel, cloudflared) terminating on a private address, not a direct
        public/wildcard bind. ``open`` mode has no such restriction — its
        whole point is that the dashboard itself is public too.

        SPEC-203 deliverable #6: **OAuth satisfies the auth mandate too.** The
        rule these modes enforce is "no publicly reachable MCP endpoint
        without an authentication check", and an OAuth 2.1 authorization
        server issuing audience-scoped access tokens is exactly such a check
        — so ``oauth.enabled`` is accepted in place of ``auth_enabled``.
        Turning *both* off in ``cloud``/``open`` is still refused.
        """
        if self.mode in ("cloud", "open") and not (self.auth_enabled or self.oauth.enabled):
            raise ValueError(
                f"mode '{self.mode}' requires an authentication method — MCP "
                f"endpoints would otherwise be reachable over the network with no "
                f"check at all. Fix: set `auth_enabled: true` in config.yaml (or "
                f"PALAIA_AUTH_ENABLED=true) for per-client bearer tokens, or enable "
                f"the OAuth server (`oauth.enabled: true` plus an `oauth.issuer`); "
                f"or set `mode: locked` if every client only ever reaches this hub "
                f"over your own VPN/tailnet."
            )
        if self.mode == "cloud" and not _is_private_bind_host(self.host):
            raise ValueError(
                f"mode 'cloud' requires a private/VPN bind address so the admin "
                f"dashboard never becomes reachable through the same listener "
                f"MCP is exposed on (host is currently {self.host!r}). Fix: set "
                f"`host` to a private address (e.g. 127.0.0.1, or your "
                f"tailnet/Tailscale IP) in config.yaml and reach it publicly via "
                f"a tunnel (Tailscale Funnel, cloudflared); or set `mode: open` "
                f"if you intend the dashboard itself to be public."
            )
        if self.mode == "open" and self.dashboard.require_sign_in is False:
            # SPEC-401 deliverable #4: sign-in is mandatory in `open` mode —
            # that mode puts the dashboard itself on the public internet, so
            # "public admin surface, no sign-in" is the one combination the
            # masterplan's mode table rules out. Refused loudly rather than
            # silently ignored, so an operator who wrote this never believes
            # it took effect.
            raise ValueError(
                "mode 'open' cannot set `dashboard.require_sign_in: false` — in "
                "this mode the dashboard itself is reachable from the internet, "
                "so signing in is mandatory. Fix: remove that key (or set it to "
                "true), or use `mode: cloud` if you want the dashboard to stay "
                "on your own network."
            )
        return self


def palaia_home() -> Path:
    """Return the platform data dir for the hub, honoring ``PALAIA_HOME``.

    Always absolute (issue #1178): a relative ``PALAIA_HOME`` such as
    ``./data`` is resolved against the current directory here, once, so no
    path built from the hub home later (a memory's default folder, the
    stores' files) is relative and refused or read from another place.
    """
    override = os.environ.get("PALAIA_HOME")
    if override:
        return Path(override).expanduser().absolute()
    return Path(user_data_dir(APP_NAME, appauthor=False))


def config_file_path(home: Path | None = None) -> Path:
    """Return the path to ``config.yaml`` under ``home`` (or the default)."""
    return (home or palaia_home()) / "config.yaml"


def harden_config_file(path: Path) -> None:
    """Narrow ``config.yaml`` and the hub home that holds it (SPEC-502).

    ``config.yaml`` is documentation-shaped and mostly boring — but it is
    also where an identity provider's ``client_secret`` is configured
    (:class:`IdpSettings`), and where the issuer, bind address and exposure
    URL of the hub are written down. Before this SPEC it was created with
    the process umask (usually ``0644``) inside a ``0755`` home, so on a
    shared machine any other account could read the provider secret. It now
    gets the same owner-only posture as every other file the hub writes.
    """
    harden_directory(path.parent)
    harden_file(path)


def ensure_default_config(path: Path) -> None:
    """Write a commented default config file at ``path`` if none exists.

    The file is complete and on disk before it is read, and a file that
    holds nothing (issue #829: a power cut right after the first start left
    it empty, or full of zero bytes) gets the default file again: holding
    nothing, it means the defaults anyway.
    """
    # Imported here: `palaia_hub.vault` imports this module back.
    from .vault.atomic import atomic_create_bytes, atomic_write_text, is_blank

    if path.exists():
        if is_blank(path.read_bytes()):
            try:
                atomic_write_text(path, DEFAULT_CONFIG_TEMPLATE)
            except OSError as exc:  # a read-only mount: the defaults apply anyway
                logger.warning("could not write the default %s: %s", path, exc)
        harden_config_file(path)
        return
    atomic_create_bytes(path, DEFAULT_CONFIG_TEMPLATE.encode("utf-8"))
    harden_config_file(path)


def _read_file_values(path: Path, text: str | None = None) -> dict[str, Any]:
    """The values in the config file at ``path``; ``text``: as they would be
    with that content."""
    if text is None:
        if not path.exists():
            return {}
        text = path.read_text(encoding="utf-8")
    if not text.strip(" \t\r\n\x00"):
        # Empty, or the zero bytes a crash can leave: the defaults (#829).
        return {}
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(
            f"{path}: could not parse YAML ({exc}). Fix: correct the syntax "
            f"in {path}, or delete it to regenerate the default file."
        ) from exc
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ConfigError(
            f"{path}: key '<root>' — expected a mapping of settings, got "
            f"{type(raw).__name__}. Fix: use `key: value` lines in {path}."
        )
    return raw


#: How palaia was installed, for ``deployment`` (issue #822): set by
#: ``get-palaia.sh`` (``installer``), the Raspberry Pi image (``pi``) and the
#: documented ``docker run`` commands (``docker``). Not ``PALAIA_DEPLOYMENT``:
#: palaia 3.0.0-rc15 and older refuse to start on a ``deployment`` they
#: don't know, and the installer served at get.palaia.ai and the documented
#: commands also start those versions. This variable they ignore, and a value
#: this palaia doesn't know is ignored too, never a reason not to start.
_INSTALL_ENV = f"{_ENV_PREFIX}INSTALL"
_INSTALL_KINDS = frozenset(("installer", "pi", "docker"))


def installed_with(environ: Mapping[str, str] | None = None) -> str | None:
    """How palaia was installed as ``PALAIA_INSTALL`` says (``installer``,
    ``pi`` or ``docker``); ``None`` when it is not set or not one of them."""
    value = (os.environ if environ is None else environ).get(_INSTALL_ENV, "").strip()
    return value if value in _INSTALL_KINDS else None


def environment_variables() -> dict[str, str]:
    """The settings an environment variable sets right now, by variable name."""
    names = {key: f"{_ENV_PREFIX}{key.upper()}" for key in _ENV_KEYS}
    return {key: name for key, name in names.items() if name in os.environ}


def _read_env_values() -> dict[str, Any]:
    values: dict[str, Any] = {
        key: os.environ[name] for key, name in environment_variables().items()
    }
    installed_with = os.environ.get(_INSTALL_ENV, "").strip()
    if installed_with and "deployment" not in values:
        if installed_with in _INSTALL_KINDS:
            values["deployment"] = installed_with
        else:
            logger.warning(
                "%s=%r is no install method this palaia knows; showing the general "
                "update guide instead",
                _INSTALL_ENV,
                installed_with,
            )
    return values


def network_in_config(path: Path, text: str | None = None) -> NetworkSettings:
    """The network route :func:`load_config` gets from the file at ``path``
    (or from ``text`` in its place), read the same way.

    Raises:
        ConfigError: the file is no mapping of settings.
        ValidationError: the network section is not valid.
        OSError: the file cannot be read.
    """
    values = _read_file_values(path, text)
    return NetworkSettings.model_validate(values["network"] if "network" in values else {})


def config_input(config: HubConfig) -> dict[str, Any]:
    """The input that validates back into ``config``: only what was set.

    For rebuilding a config with changes on top. A full ``model_dump``
    spells every default out, and the rebuilt model then reports each of
    them as set — but the hub tells a setting someone chose from one nobody
    set: a saved "No model" from no model ever chosen
    (:attr:`ModelSettings.declined`), a ``curator.runner_command`` from the
    default (:func:`palaia_hub.aitools.runner.runner_override`). With
    ``exclude_unset`` the dump holds, at every level, only what the file,
    the environment or a caller gave, so a rebuild keeps the rest a default.
    """
    return config.model_dump(mode="json", exclude_unset=True)


def apply_config_overrides(config: HubConfig, overrides: Mapping[str, object]) -> HubConfig:
    """Return ``config`` with ``overrides`` applied *and re-validated* (issue #327).

    ``model_copy(update=...)`` skips every validator, so ``palaia serve
    --host 0.0.0.0`` on a ``mode: cloud`` config used to start a hub the
    policy in :meth:`HubConfig._check_operating_mode_policy` exists to
    refuse — and ``deploy/entrypoint.sh`` takes exactly that path. Rebuilding
    the model from its own set values (:func:`config_input`) plus the
    overrides runs the same checks ``load_config`` runs; a refusal is a
    :class:`ConfigError` with the same "Fix:" wording, attributed to the
    command line rather than a file.

    Raises:
        ConfigError: the merged configuration is invalid.
    """
    if not overrides:
        return config
    merged = {**config_input(config), **overrides}
    try:
        return HubConfig.model_validate(merged)
    except ValidationError as exc:
        raise ConfigError(_format_validation_error(Path("<command line>"), exc)) from exc


def _format_validation_error(path: Path, exc: ValidationError) -> str:
    lines = []
    for error in exc.errors():
        loc = ".".join(str(part) for part in error["loc"]) or "<root>"
        msg = error["msg"]
        if loc == "<root>" and "Fix:" in msg:
            # A cross-field validator (e.g. _check_operating_mode_policy)
            # already spelled out its own actionable fix — appending the
            # generic "correct '<root>' ... override via PALAIA_<ROOT>"
            # suffix below would only make its message confusing.
            lines.append(f"{path}: {msg.removeprefix('Value error, ')}")
            continue
        if loc in _ENV_KEYS:
            env_name = f"{_ENV_PREFIX}{loc.upper()}"
            lines.append(
                f"{path}: key '{loc}' — {msg}. "
                f"Fix: correct '{loc}' in {path}, or override it via {env_name}."
            )
        else:
            # Issue #370: a nested key ("oauth.access_token_ttl") has no env
            # override; suggesting PALAIA_OAUTH.ACCESS_TOKEN_TTL was a lie.
            lines.append(f"{path}: key '{loc}' — {msg}. Fix: correct '{loc}' in {path}.")
    return "\n".join(lines)


#: The app stores palaia has a package for, as ``deployment`` names them.
_APP_STORES = frozenset(("umbrel", "casaos", "runtipi", "truenas"))

_T = define_messages(
    "config",
    {
        "en": {
            "mode_not_possible": (
                "The access mode saved for this palaia does not work with its current settings, "
                "so palaia started in the mode Private. Fix: choose the access mode again in "
                "Settings › Access & sign-in."
            ),
        },
        "de": {
            "mode_not_possible": (
                "Der gespeicherte Zugangsmodus passt nicht zu den aktuellen Einstellungen, deshalb "
                "ist palaia im Modus Privat gestartet. Lösung: Wähle den Zugangsmodus unter "
                "Einstellungen › Zugang & Anmeldung neu."
            ),
        },
        "es": {
            "mode_not_possible": (
                "El modo de acceso guardado no funciona con los ajustes actuales, así que palaia "
                "se inició en el modo Privado. Solución: elige de nuevo el modo de acceso en "
                "Ajustes › Acceso e inicio de sesión."
            ),
        },
        "fr": {
            "mode_not_possible": (
                "Le mode d'accès enregistré ne fonctionne pas avec les réglages actuels, donc "
                "palaia a démarré en mode Privé. Solution : choisis de nouveau le mode d'accès "
                "dans Réglages › Accès et connexion."
            ),
        },
        "it": {
            "mode_not_possible": (
                "La modalità di accesso salvata non funziona con le impostazioni attuali, quindi "
                "palaia è partito in modalità Privato. Soluzione: scegli di nuovo la modalità di "
                "accesso in Impostazioni › Accesso e login."
            ),
        },
    },
)


def load_config(home: Path | None = None, *, create_if_missing: bool = True) -> HubConfig:
    """Load and validate the hub config with defaults < file < env precedence.

    Raises:
        ConfigError: the file is unparsable, malformed, or a value (from the
            file or from an env override) fails validation. The message
            names the file, the key, and a fix.
    """
    resolved_home = home or palaia_home()
    path = config_file_path(resolved_home)
    if create_if_missing:
        ensure_default_config(path)

    file_values = _read_file_values(path)
    env_values = _read_env_values()
    merged: dict[str, Any] = {**file_values, **env_values}
    try:
        return _checked(merged, path, resolved_home)
    except ConfigError as refused:
        started = _private_instead(merged, env_values, path, resolved_home)
        if started is None:
            raise
        logger.error("starting in 'locked' mode, the stored one is refused: %s", refused)
        return started


def _private_instead(
    merged: dict[str, Any], env_values: dict[str, Any], path: Path, home: Path
) -> HubConfig | None:
    """The config in ``locked`` mode for an app-store install whose stored
    mode is refused; ``None`` where that does not apply or does not help.

    Until 3.0.0-rc24 the app-store packages set ``PALAIA_MODE=locked``, so a
    mode chosen in the dashboard was stored and never used, and a later
    change was checked without it. The first start without that variable
    would then end in an error on every try, with no dashboard to fix it.
    """
    if "mode" in env_values or merged.get("mode") not in ("cloud", "open"):
        return None
    if merged.get("deployment") not in _APP_STORES:
        return None
    try:
        config = _checked({**merged, "mode": "locked"}, path, home)
    except ConfigError:
        return None
    report_problem(_T.later("mode_not_possible"), page=ACCESS_PAGE)
    return config


def _checked(merged: dict[str, Any], path: Path, resolved_home: Path) -> HubConfig:
    """``merged`` as a valid config, or a :class:`ConfigError` saying why not."""
    try:
        config = HubConfig.model_validate(merged)
    except ValidationError as exc:
        raise ConfigError(_format_validation_error(path, exc)) from exc
    # Issue #242 / SPEC-401 deliverable #5: `open` mode's contract (the
    # masterplan mode table) is a PUBLIC dashboard with mandatory sign-in.
    # The sign-in now exists (palaia_hub.admin_session), so the blanket
    # refusal is lifted — but only for a hub that actually has a way in.
    # Without one, choosing `open` would put every admin endpoint — token
    # minting, profile editing, mode changes, vault contents — on the public
    # internet with no check at all, so that config is still refused, in the
    # same place and with a message that now names the missing piece.
    # Checked here rather than in HubConfig's own validator because the
    # answer depends on state outside the config file (whether an owner
    # account exists under `home`), which a pure model validator has no
    # business reading.
    if config.mode == "open":
        # Imported here, not at module scope: `admin_session` reads the
        # session/CSRF cookie names from `palaia_hub.oauth`, whose package
        # chain imports this module back. A function-level import keeps that
        # edge out of the import graph entirely.
        from .admin_session import sign_in_configured

        if not sign_in_configured(config, resolved_home):
            raise ConfigError(
                f"{path}: mode 'open' makes this dashboard reachable from the "
                f"internet, so it needs a way for you to sign in first — and "
                f"this hub has none configured yet. Fix: turn the sign-in "
                f"server on (`oauth.enabled: true` plus an `oauth.issuer`) and "
                f"either set your password with `palaia oauth set-password` "
                f"or configure a sign-in provider (`oauth.idp`); or use "
                f"`mode: cloud`, where clients like claude.ai and ChatGPT "
                f"connect exactly the same way and the dashboard stays on your "
                f"own network."
            )
    return config
