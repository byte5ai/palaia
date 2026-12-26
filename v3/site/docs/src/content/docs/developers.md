---
title: For developers
description: The file format, the connection protocol, and the SDK for building your own tool — the technical detail this guide otherwise skips.
---

The rest of this site is written for someone using palaia, on purpose —
this page is the exception, for anyone building against it, extending it,
or just curious what's actually happening under the plain-language
explanations elsewhere.

## The memory's file format

What this guide calls a memory is what the engineering documentation calls
a `vault`: a directory of Markdown files with a small YAML block at the top
of each one, notes linking each other by name with `[[Note name]]`, and the whole
thing versioned with `git`. The full, normative format — every field,
every rule for what makes a file valid — is in the repository:

- [`v3/docs/`](https://github.com/byte5ai/palaia/tree/main/v3/docs) — the
  format itself is fully specified in the file named `vault-format.md`
  there.
- [`v3/decisions/`](https://github.com/byte5ai/palaia/tree/main/v3/decisions)
  — the recorded decisions behind it, including why it's clean-room rather
  than derived from any existing project's code.

Because it's just files, you can read, script against, or version-control a
memory with ordinary tools — nothing here requires palaia's own code to be
running.

## The connection protocol

Every AI tool in [Connect your AI](/connect/) talks to palaia over `MCP`
(the Model Context Protocol) — an open, cross-vendor standard for how an AI
tool discovers and calls tools, not something specific to palaia. Anything
that speaks it can connect, including a tool you write yourself; see
[Any other AI app](/connect/clients/generic/) for the bare connection
details a new client needs.

Sign-in for tools that connect from outside your own network follows the
standard `OAuth 2.1` flow — again, not a palaia invention, so any client
library that already speaks it works without palaia-specific code.

A few details a client author runs into:

- The main way to sign in is a client ID that is the `https://` address of
  the client's own published metadata document, the way Claude, Claude
  Code and ChatGPT do. Dynamic client registration still works, kept for
  older clients.
- Every client that signs in this way is a public client, with `PKCE` and
  no secret or key of its own. A metadata document that lists
  `token_endpoint_auth_methods_supported` must include `none` there (without
  that list, it must not name another `token_endpoint_auth_method`); a
  sign-in request that sends a secret anyway gets `invalid_client`.
- The one exception is a machine client the server's operator sets up with
  `palaia oauth machine-client --name <name> --profile <tool set>` (for
  example `default` for `/mcp/default`): it gets a secret and signs in with
  the `client_credentials` grant, tied to that one connection, without a
  person signing in.
- palaia issues and accepts a `refresh_token` only for a client whose
  registration includes that grant, or names no `grant_types` at all.
  Without it, the client signs in again when its access token runs out
  (after 15 minutes by default).
- The sign-in details for a connection address are published at
  `/.well-known/oauth-protected-resource/mcp/<tool set>`, and every
  connection address answers with or without a slash at the end.

## Building an add-on

The marketplace's tools are built against a small, independently
installable SDK — it has no dependency on the hub's own code, so it stays
usable even if you're not running palaia's server at all. It covers what a
tool declares about itself (what it needs from a user, what it's allowed to
touch) and the submission checks a listing has to pass, including the same
plain-language check this whole site is written to satisfy.

- [`v3/sdk/`](https://github.com/byte5ai/palaia/tree/main/v3/sdk) — the SDK
  itself, the `palaia-addon-sdk` package with its `palaia-addon` command.
  It is not published yet; until it is, run it from a checkout of the
  repository with `uv run --project v3/sdk palaia-addon --help`.
- [`v3/docs/addon-submission.md`](https://github.com/byte5ai/palaia/blob/main/v3/docs/addon-submission.md)
  — the submission process end to end.

## Automating and reacting to activity

Everything that happens in a hub — a note saved, a proposal created, a
session connecting — is published as an event a script or an automation
can react to, including outbound messages to another system. The event
shapes and the safe subset of conditions an automation can express (never
a general scripting language — a deliberate limit) are documented at
[`v3/docs/events.md`](https://github.com/byte5ai/palaia/blob/main/v3/docs/events.md).

## Coming from the previous version

The version before this one is retired: it gets no new features, and only
a critical fix (security, data loss, a broken release) can still land on
its own separate branch. If you're one of its users, start
with the [migration guide](https://github.com/byte5ai/palaia/blob/main/v3/docs/migrate-from-v2.md)
instead — it covers what carries over, what changes, and what this version
doesn't do yet.

## Running the server yourself

The hub itself — the program this whole site is documentation *for* — is
open source. Its own engineering documentation, architecture notes, and
the full specification set that built it live in the repository's `v3/`
folder:

- [`v3/MASTERPLAN.md`](https://github.com/byte5ai/palaia/blob/main/v3/MASTERPLAN.md)
  — what it is and why it's built the way it is.
- [`v3/docs/`](https://github.com/byte5ai/palaia/tree/main/v3/docs) — every
  subsystem's own reference.
- [`v3/specs/`](https://github.com/byte5ai/palaia/tree/main/v3/specs) — the
  work packages, if you want the full history of a decision rather than
  just its outcome.
