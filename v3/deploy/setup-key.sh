#!/usr/bin/env bash
# palaia setup key: lets this computer log in to a server with a key, using
# the server's password exactly once (issue #685, after #631).
#
#   curl -fsSL https://get.palaia.ai/key | bash -s <user>@<address>
#
# Runs on the person's own computer, never on the server. It makes a key for
# this install only (~/.palaia-setup/key, comment "palaia-setup"), asks for the
# server password on the terminal with a star per character, and hands the
# password to ssh once, through SSH_ASKPASS as an environment variable of that
# one command (OpenSSH 8.4+, no sshpass): never in a file, a command line or
# the chat. ssh adds the key on the server; every later login uses the key.
# The install guide removes the key from the server and here once setup is
# done (v3/clients/skills/palaia-install/SKILL.md, Step 3).
#
# The password is read from /dev/tty, so the script works piped from curl.
# Everything runs from main at the very end, so a download cut short runs
# nothing.
set -uo pipefail

usage() {
    echo "Usage: curl -fsSL https://get.palaia.ai/key | bash -s <user>@<address>" >&2
    exit 2
}

# Reads one line from the terminal on fd 3, showing a star per character and
# taking one back on Backspace. Prints what was typed on stdout.
read_hidden() {
    local del s="" c
    del="$(printf '\177')"
    printf '%s' "$1" >&3
    while IFS= read -rsn1 c <&3; do
        if [ -z "${c}" ]; then
            break
        elif [ "${c}" = "${del}" ]; then
            if [ -n "${s}" ]; then
                s="${s%?}"
                printf '\b \b' >&3
            fi
        else
            s="${s}${c}"
            printf '*' >&3
        fi
    done
    printf '\n' >&3
    printf '%s' "${s}"
}

main() {
    local target="${1:-}"
    case "${target}" in
        -*) usage ;;
        ?*@?*) ;;
        *) usage ;;
    esac

    if ! { exec 3<>/dev/tty; } 2>/dev/null; then
        echo "There is no terminal here to type the password into. Run this line in a terminal." >&2
        exit 1
    fi

    local dir="${HOME}/.palaia-setup"
    local key="${dir}/key" askpass="${dir}/askpass"
    mkdir -p "${dir}" && chmod 700 "${dir}" || exit 1
    if [ ! -f "${key}" ]; then
        ssh-keygen -q -t ed25519 -N "" -C palaia-setup -f "${key}" </dev/null || exit 1
    fi
    # The helper prints the variable it is given; it holds no secret itself.
    printf '#!/bin/sh\nprintf "%%s\\n" "$SETUP_PW"\n' > "${askpass}" && chmod 700 "${askpass}" || exit 1

    local pw
    pw="$(read_hidden "Server password for ${target}: ")"

    if SETUP_PW="${pw}" SSH_ASKPASS="${askpass}" SSH_ASKPASS_REQUIRE=force \
        ssh -o StrictHostKeyChecking=accept-new \
            -o PreferredAuthentications=password,keyboard-interactive \
            -o NumberOfPasswordPrompts=1 -o ConnectTimeout=15 "${target}" \
            "umask 077; mkdir -p .ssh && cat >> .ssh/authorized_keys" < "${key}.pub"; then
        echo "Key added. Your password was not saved."
    else
        echo "No key added. Nothing was saved."
        exit 1
    fi
}

main "$@"
