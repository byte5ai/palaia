---
id: SPEC-601
title: Cloud-init template — VPS install with Tailscale, no terminal
phase: 6
depends_on: [SPEC-501, SPEC-504]
model: sonnet-5
effort: medium
status: ready
---

# SPEC-601: Cloud-init VPS install

## Goal
Owner decision 2026-08-31: every install path reaches "onboarding and
operation maximally easy". For rented cloud servers the vehicle is
cloud-init — paste one file into the provider's user-data field at server
creation (Hetzner Cloud "Cloud config", DigitalOcean, AWS, …), enter one
Tailscale auth key, and the server sets itself up with the hub never
exposed to the public internet.

## Deliverables
1. `v3/deploy/cloud-init.yaml`: installs Docker and Tailscale, joins the
   tailnet with the user's auth key (one clearly marked `REPLACE_ME`
   placeholder, nothing else to edit), starts the hub with the same
   hardened flags as `install.sh` (same source of truth, never a fork of
   the flag list), and firewalls the hub port so it is reachable via the
   tailnet only. Idempotent on re-run; cloud-init's own logging tells the
   user where to look if something failed.
2. Onboarding page: the "rented server" entry gains this as its primary
   path ("paste this file when creating the server"), with the copy
   button pattern already used there; the one-liner stays as the
   alternative for servers that already exist.
3. `v3/deploy/README.md` section: what the file does, where the data
   lives, how to update/back up — same honesty rules as the rest.

## Amendment 2026-12-10: the setup file secures the new server (issue #823)

A server made with this file is new by definition, so it gets the securing of
SPEC-605's amendment of the same day, where it applies without a person at a
terminal. The file switches the firewall on no longer by itself
(`PALAIA_FIREWALL=on` is gone from it) but through that securing:

- `PALAIA_SECURE="yes"` is the recommended default; the install guide asks
  first and writes `no` on an explicit no, which leaves the server as the
  provider made it (no firewall, no other change).
- With yes, the file runs the installer's `PALAIA_HARDEN=prepare` before the
  install: automatic security updates, fail2ban for SSH, and ufw on with
  `tailscale0`, `41641/udp` and SSH let in. When the guide can read the
  person's key (a shell on their computer), it fills in
  `PALAIA_HARDEN_USER` (their account) and `PALAIA_HARDEN_KEY` together;
  `prepare` then makes that account with the key, and puts the key on the
  provider's account too. Without a key both stay empty (a filled-in
  account without a key is left out, and the log says so): SPEC-605's path
  without a key, where password login stays for now.
- The provider's account is the image's initial account, which the file
  names (`PALAIA_HARDEN_PROVIDER`): the one cloud-init reports as its
  default user, `root` included, when that account exists; else root when
  no person's account exists at all. Anything else is not clear (no
  answer and one or more person's accounts): the file does not guess. It
  makes no account and puts no key anywhere, runs `prepare` without them,
  and says why in its log; the guide adds account and key later through
  the provider's login.
- The file keeps the two parts apart: securing that did not finish (a
  package mirror down, say) is tried again at the next start, even after
  palaia installed; palaia's install is never run twice for it.
- Switching SSH to key only needs the account's password first, which the
  file cannot set, and a key login from the person's computer: the install
  guide runs `keyonly` (and, if the person chooses, `close` and `confirm`)
  after setup through the provider's login. Until then SSH stays open with
  password login as the provider set it up, and the closing summary says
  so.

## Acceptance criteria
- [ ] amendment 2026-12-10: the file carries `PALAIA_SECURE`, the account
      lines and runs `PALAIA_HARDEN=prepare` before the installer only on
      `yes`; it never sets `PALAIA_FIREWALL=on` (test)
- [ ] amendment 2026-12-10: `prepare` gets the image's initial account as
      the provider's, `root` included; when that is not clear it runs
      without account and key; a failed `prepare` runs again at the next
      start, the install does not (test)
- [ ] cloud-init file passes `cloud-init schema --config-file` validation
      in CI (add to the python or e2e job the cheapest clean way)
- [ ] drift test: the docker-run flags inside cloud-init.yaml are checked
      verbatim against `install.sh`'s flag list (same pattern as the
      onboarding snippets drift test)
- [ ] onboarding page builds, links resolve, jargon lint green
- [ ] the full-VM boot test is explicitly an owner action: a short
      checklist at the end of the deploy README section (create server,
      paste, wait, open) — never claimed as CI-proven

## Non-goals
Provider-specific marketplace listings; the real Hetzner boot test
(owner); non-Tailscale VPN variants (the file's comments may point at the
firewall line to adapt).
