#!/bin/sh
# Installs the palaia command on this computer and signs it in to your
# palaia hub. Served by the hub at /gateway/v1/install.sh; run it with
#   curl -fsSL <hub>/gateway/v1/install.sh | sh
#
# What it does: downloads the palaia command of the hub's own version from
# the palaia release on GitHub, checks its SHA-256 checksum, puts it into
# your own bin folder (no administrator rights), then runs
# `palaia signin --hub <hub>`.
#
# PALAIA_DEVICE_DOWNLOAD  download from this address instead of GitHub
#                         (test and development builds)
# PALAIA_INSTALL_DIR      install into this folder instead of ~/.local/bin
#
# Everything is inside main(), called on the last line, so a download cut
# off halfway runs nothing.

set -eu

PALAIA_HUB=@@PALAIA_HUB@@
PALAIA_VERSION=@@PALAIA_VERSION@@
PALAIA_RELEASE_DOWNLOAD=@@PALAIA_DOWNLOAD@@

say() {
    printf '%s\n' "$*"
}

fail() {
    printf 'palaia: %s\n' "$*" >&2
    exit 1
}

detect_os() {
    case "$(uname -s)" in
        Linux) printf 'linux' ;;
        Darwin) printf 'darwin' ;;
        *) fail "this computer runs $(uname -s), which this installer does not support. On Windows, use the PowerShell line from the dashboard." ;;
    esac
}

detect_arch() {
    case "$(uname -m)" in
        x86_64 | amd64) printf 'amd64' ;;
        aarch64 | arm64) printf 'arm64' ;;
        *) fail "this computer's processor ($(uname -m)) is not supported." ;;
    esac
}

download() {
    # download <url> <file>
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL --proto '=https,http' -o "$2" "$1"
    elif command -v wget >/dev/null 2>&1; then
        wget -q -O "$2" "$1"
    else
        fail "neither curl nor wget is installed; install one of them and run this line again."
    fi
}

sha256_of() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | cut -d ' ' -f 1
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$1" | cut -d ' ' -f 1
    elif command -v openssl >/dev/null 2>&1; then
        openssl dgst -sha256 "$1" | sed 's/^.*= *//'
    else
        fail "no tool to check a SHA-256 checksum was found (sha256sum, shasum or openssl)."
    fi
}

main() {
    os=$(detect_os)
    arch=$(detect_arch)
    base=${PALAIA_DEVICE_DOWNLOAD:-$PALAIA_RELEASE_DOWNLOAD}
    base=${base%/}
    asset="palaia_${PALAIA_VERSION}_${os}_${arch}"
    sums="palaia_${PALAIA_VERSION}_checksums.txt"
    bin_dir=${PALAIA_INSTALL_DIR:-"$HOME/.local/bin"}

    work=$(mktemp -d 2>/dev/null || mktemp -d -t palaia)
    trap 'rm -rf "$work"' EXIT
    trap 'exit 130' INT TERM

    say "Downloading the palaia command $PALAIA_VERSION for $os/$arch ..."
    download "$base/$asset" "$work/$asset" ||
        fail "could not download $base/$asset. Check this computer's internet connection and run the line again."
    download "$base/$sums" "$work/$sums" ||
        fail "could not download $base/$sums."

    expected=$(awk -v name="$asset" '$2 == name || $2 == "*" name { print $1; exit }' "$work/$sums")
    [ -n "$expected" ] || fail "the checksum list has no entry for $asset."
    actual=$(sha256_of "$work/$asset")
    expected=$(printf '%s' "$expected" | tr 'A-F' 'a-f')
    actual=$(printf '%s' "$actual" | tr 'A-F' 'a-f')
    [ "$actual" = "$expected" ] ||
        fail "the download is damaged or not the published file (SHA-256 does not match). Nothing was installed."

    mkdir -p "$bin_dir"
    chmod 0755 "$work/$asset"
    mv -f "$work/$asset" "$bin_dir/palaia" ||
        fail "could not write $bin_dir/palaia."
    say "Installed the palaia command at $bin_dir/palaia."

    case ":$PATH:" in
        *":$bin_dir:"*) ;;
        *) say "Note: $bin_dir is not on your PATH yet. Add it in your shell's settings to type 'palaia' directly." ;;
    esac

    say "Signing this computer in to $PALAIA_HUB ..."
    # The script itself arrives on standard input (curl ... | sh); give the
    # sign-in the terminal instead, where there is one.
    if (: </dev/tty) 2>/dev/null; then
        "$bin_dir/palaia" signin --hub "$PALAIA_HUB" </dev/tty
    else
        "$bin_dir/palaia" signin --hub "$PALAIA_HUB" </dev/null
    fi
}

main "$@"
