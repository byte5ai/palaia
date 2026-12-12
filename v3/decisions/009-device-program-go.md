# ADR-009: The device program `palaia` is written in Go

- **Status:** Accepted (2026-12-12)
- **Date:** 2026-12-12
- **Deciders:** owner; drafted by Claude. Implements SPEC-705 deliverable 4.

## Context

SPEC-705 ("Programs on a device") needs a `palaia` command on the user's
own machines: it signs the device in, keeps the device key in the OS
keychain, and runs `palaia run -- <command>` with a local helper that
terminates TLS for credential hosts under a per-device CA and forwards those
requests to the hub. The spec fixes three constraints that decide the
language:

1. **One pasted line, nothing to install first.** "Add a device" shows one
   terminal line; the device needs "no language runtime to install first".
   The hub's install scripts (`/gateway/v1/install.sh`, `install.ps1`)
   download one file per OS and CPU from the GitHub release and check its
   SHA-256.
2. **macOS, Linux and Windows**, on amd64 and arm64, each with its own
   keychain (Keychain, Credential Manager, Secret Service) and its own way to
   find the system's trusted roots.
3. **A security-critical network component.** The helper is an HTTP proxy
   that issues certificates, parses untrusted HTTP/1.1 from the child, and
   must never forward to the hub anything but requests to bound hosts.

ADR-004 puts the hub in Python; that choice does not carry over, because
the hub runs in its own container while the device program runs on
machines palaia does not control.

## Decision

The device program is a Go module under `v3/device/` (own `go.mod`, the
latest stable Go). It builds with `CGO_ENABLED=0` into one static file per
OS and CPU (`palaia_<version>_<os>_<arch>[.exe]`), reproducibly
(`-trimpath`, no build id), attached to every v3 GitHub release by
`v3-device-release.yml` together with `palaia_<version>_checksums.txt`.

The standard library covers TLS, X.509 with name constraints, the proxy,
HTTP/1.1 and the Windows Credential Manager (through `syscall`). One
dependency is added: `github.com/godbus/dbus/v5` (BSD-2-Clause, maintained,
release v5.2.4 on 2026-10-13) for the Secret Service on Linux desktops, with
its own dependency `golang.org/x/sys` (BSD-3-Clause). macOS uses
`/usr/bin/security`, which ships with the OS.

## Alternatives considered

- **Python (the hub's language), shipped with PyInstaller or similar** —
  a 30–60 MB bundle per platform that unpacks an interpreter at each start,
  Gatekeeper and antivirus friction with self-extracting executables, and
  `cryptography`/keyring wheels per platform. Asking users to install Python
  first breaks constraint 1.
- **Node.js (single executable application)** — the same size problem (the
  whole Node runtime per file), and no X.509 name-constraint support in
  Node's own crypto API; generating a constrained CA would need a
  third-party ASN.1 library.
- **Rust** — also one static file, smaller than Go; but TLS, X.509
  generation, the proxy and the keychains each need third-party crates
  (rustls, rcgen, hyper, keyring), several dozen dependencies to vet and
  keep current against Go's one. Nobody else in the v3 codebase writes
  Rust.
- **A shell script (sh + PowerShell) around `openssl` and an existing
  proxy** — depends on tools that differ by OS version (LibreSSL on macOS,
  none on Windows), and cannot keep the key in the keychains.

## Consequences

- One more toolchain in the repository: Go, used only in `v3/device/`. It is
  outside the uv workspace and the npm projects and has its own CI lanes in
  `v3-ci.yml` (`device`, `device-e2e`), run only when `v3/device/**` or the
  hub's credential and device packages change.
- Releases gain six binaries and a checksum file, built on Linux by
  cross-compiling; `v3-cut-release.yml` dispatches the build on the new tag.
- macOS binaries are not signed with a Developer ID or notarized (the
  repository has no Apple signing set up). The Go linker gives darwin/arm64
  binaries the ad-hoc signature Apple silicon requires; a file fetched with
  `curl` carries no quarantine flag, so Gatekeeper does not assess it (CI
  checks both on every change: `v3/device/gatekeeper-check.sh`). A binary
  downloaded with a browser would be quarantined and blocked; the install
  scripts never do that.
- Go programs on macOS and Windows verify TLS with the OS unless they were
  built with Go 1.27 or later, which reads `SSL_CERT_FILE` there too
  (`crypto/x509.SystemCertPool`, "This changed in Go 1.27"). A program built
  with an older Go on those systems does not trust the helper's CA and fails
  (safely: it only ever sent the placeholder). SPEC-705 asks for Go and Rust
  clients on Linux; CI also runs a Go 1.27 client on macOS and Windows.
