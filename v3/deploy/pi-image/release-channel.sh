#!/usr/bin/env bash
# Issue #668: the image channel the appliance's palaia.service pulls.
#
# The Pi image runs the channel of its release: the one DEFAULT_CHANNEL="…"
# line in ../install.sh, which server/tests/test_version_drift.py keeps in
# step with v3/VERSION (`beta` for a release candidate, `stable` once final;
# RELEASING.md §3 flips it). get-palaia.sh no longer has a fixed channel per
# release: it installs the newest release and falls back to the newest test
# version itself (issue #783), which a baked-in unit cannot do.
# A fixed `:stable` in the unit pulled a tag that does not exist while v3 is
# in release candidates, so a flashed Pi never got a running hub.
#
#   release-channel.sh                 print the channel
#   release-channel.sh --render IN OUT write IN with @PALAIA_CHANNEL@ replaced
#
# build.sh renders systemd/palaia.service with --render; inspect.sh checks
# the built image against the printed channel.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_SH="${SCRIPT_DIR}/../install.sh"

channels="$(sed -n 's/^DEFAULT_CHANNEL="\([a-z]*\)"$/\1/p' "${INSTALL_SH}")"
if [ -z "${channels}" ] || [ "$(printf '%s\n' "${channels}" | wc -l)" -ne 1 ]; then
    echo "release-channel.sh: expected exactly one DEFAULT_CHANNEL=\"<channel>\" line in ${INSTALL_SH}, found: ${channels:-none}" >&2
    exit 1
fi
channel="${channels}"

case "${1:-}" in
    "")
        printf '%s\n' "${channel}"
        ;;
    --render)
        src="${2:?usage: release-channel.sh --render <unit> <out>}"
        out="${3:?usage: release-channel.sh --render <unit> <out>}"
        grep -q '@PALAIA_CHANNEL@' "${src}" \
            || { echo "release-channel.sh: ${src} has no @PALAIA_CHANNEL@ to fill in" >&2; exit 1; }
        sed "s/@PALAIA_CHANNEL@/${channel}/g" "${src}" > "${out}"
        ;;
    *)
        echo "usage: release-channel.sh [--render <unit> <out>]" >&2
        exit 2
        ;;
esac
