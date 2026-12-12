#!/usr/bin/env bash
# palaia setup key: lets this computer log in to a server with a key, using
# the server's password exactly once (issue #685, after #631).
#
#   curl -fsSL https://get.palaia.ai/key | bash -s <user>@<address>
#
# Runs on the person's own computer, never on the server; the install guide's
# assistant starts it itself (v3/clients/skills/palaia-install/SKILL.md, 3b).
# It makes a key for this install only (~/.palaia-setup/key, comment
# "palaia-setup") and asks for the server password in a password window of
# the operating system (issue #700): macOS a system dialog (osascript), Windows
# a window shown by Windows PowerShell (Git Bash), a Linux desktop zenity or
# kdialog. Where no window can be shown, it says so in one line and asks on
# the terminal instead, with a star per character; with no terminal either it
# stops and says so. PALAIA_KEY_TERMINAL=1 before bash skips the windows and
# asks on the terminal straight away, for a window that opened where nobody
# saw it (the install guide's 3c). The password reaches this script only on the window's
# stdout or from the terminal, never through a command line, a file or an
# environment variable, and is handed to ssh once, through SSH_ASKPASS as an
# environment variable of that one command (OpenSSH 8.4+, no sshpass). ssh
# adds the key on the server; every later login uses the key. The install
# guide removes the key from the server and here once setup is done
# (SKILL.md, Step 3).
#
# The window and every line it prints speak the computer's language: German
# when the computer is set to German, English otherwise (issue #700), so the
# text matches the window's own buttons. Only the usage line stays English.
#
# The same windows set the password of the person's own account on a server
# palaia secures (issue #823; SKILL.md, "Securing a new server"):
#
#   curl -fsSL https://get.palaia.ai/key | bash -s <user>@<address> --password <account>
#
# It asks for the new password twice and hands "<account>:<password>" to
# chpasswd on the server through ssh's stdin, logged in as <user> with the
# setup key when this computer has one, else with its own keys; never through
# a command line, a file or an environment variable. The server sets it only
# for the account palaia made there (user=<account> in /etc/palaia/hardening),
# never for the provider's account.
#
# Exit status: 0 key added (password set); 1 no key added (password not set:
# the login failed, the window was cancelled or left open too long, the two
# entries differ or are shorter than 8 characters); 2 usage; 3 there is
# nowhere to ask for the password here (no window and no terminal).
#
# Everything runs from main at the very end, so a download cut short runs
# nothing.
set -uo pipefail

# How long a password window waits before it closes by itself.
WINDOW_SECONDS=300

# The password, once a window or the terminal gave it. A plain shell
# variable: never exported, so no other process sees it.
PW=""

# The person's language, de or en; ui_language sets it before anything is
# shown, and on Windows the window's own answer may correct it.
UI_LANG=en

# What a window shows (msg names): the server password for the setup key, or
# the new password of the person's own account NEW_USER and its repeat.
WINDOW_MSG=window
TITLE_MSG=title
NEW_USER=""
# Set once the person answered on the terminal, so the repeat asks there too.
ON_TERMINAL=0

# The shortest password the person's own account takes.
MIN_PASSWORD=8

usage() {
    echo "Usage: curl -fsSL https://get.palaia.ai/key | bash -s <user>@<address>" >&2
    echo "       curl -fsSL https://get.palaia.ai/key | bash -s <user>@<address> --password <account>" >&2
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

# Everything the person reads, in English and German: msg <language> <name>
# [<user>@<address>]. window is the text above a window's password field,
# title zenity's title (its password window has no text of its own).
msg() {
    case "$1:$2" in
        en:window) printf 'Server password for %s. palaia uses it once to add a setup key and does not save it.' "$3" ;;
        de:window) printf 'Server-Passwort für %s. palaia nutzt es einmal für einen Setup-Schlüssel und speichert es nicht.' "$3" ;;
        en:title) printf 'palaia: server password for %s' "$3" ;;
        de:title) printf 'palaia: Server-Passwort für %s' "$3" ;;
        en:prompt) printf 'Server password for %s: ' "$3" ;;
        de:prompt) printf 'Server-Passwort für %s: ' "$3" ;;
        en:no_password) printf 'No password was given, so no key was added. Nothing was saved.' ;;
        de:no_password) printf 'Kein Passwort eingegeben, also kein Schlüssel hinzugefügt. Es wurde nichts gespeichert.' ;;
        en:no_window) printf 'No password window can be shown here, so the password is asked in the terminal.' ;;
        de:no_window) printf 'Hier kann kein Passwortfenster angezeigt werden, also wird das Passwort im Terminal abgefragt.' ;;
        en:no_terminal) printf 'There is no terminal here to type the password into either. Run this line in a terminal.' ;;
        de:no_terminal) printf 'Hier gibt es auch kein Terminal, in das du das Passwort eingeben kannst. Führ diese Zeile in einem Terminal aus.' ;;
        en:added) printf 'Key added. Your password was not saved.' ;;
        de:added) printf 'Der Schlüssel wurde hinzugefügt. Dein Passwort wurde nicht gespeichert.' ;;
        en:not_added) printf 'No key added. Nothing was saved.' ;;
        de:not_added) printf 'Kein Schlüssel hinzugefügt. Es wurde nichts gespeichert.' ;;
        en:pw_window) printf 'New password for %s on %s, at least %s characters. palaia does not save it.' "${NEW_USER}" "${3#*@}" "${MIN_PASSWORD}" ;;
        de:pw_window) printf 'Neues Passwort für %s auf %s, mindestens %s Zeichen. palaia speichert es nicht.' "${NEW_USER}" "${3#*@}" "${MIN_PASSWORD}" ;;
        en:pw_title) printf 'palaia: new password for %s' "${NEW_USER}" ;;
        de:pw_title) printf 'palaia: neues Passwort für %s' "${NEW_USER}" ;;
        en:pw_prompt) printf 'New password for %s: ' "${NEW_USER}" ;;
        de:pw_prompt) printf 'Neues Passwort für %s: ' "${NEW_USER}" ;;
        en:again_window) printf 'Type the new password for %s again.' "${NEW_USER}" ;;
        de:again_window) printf 'Gib das neue Passwort für %s noch einmal ein.' "${NEW_USER}" ;;
        en:again_title) printf 'palaia: the password for %s again' "${NEW_USER}" ;;
        de:again_title) printf 'palaia: das Passwort für %s noch einmal' "${NEW_USER}" ;;
        en:again_prompt) printf 'Again: ' ;;
        de:again_prompt) printf 'Noch einmal: ' ;;
        en:pw_none) printf 'No password was given, so nothing was changed.' ;;
        de:pw_none) printf 'Kein Passwort eingegeben, also wurde nichts geändert.' ;;
        en:pw_differ) printf 'The two passwords differ, so nothing was changed. Run this line again.' ;;
        de:pw_differ) printf 'Die beiden Passwörter sind verschieden, also wurde nichts geändert. Führ diese Zeile noch einmal aus.' ;;
        en:pw_short) printf 'The password has fewer than %s characters, so nothing was changed. Run this line again.' "${MIN_PASSWORD}" ;;
        de:pw_short) printf 'Das Passwort hat weniger als %s Zeichen, also wurde nichts geändert. Führ diese Zeile noch einmal aus.' "${MIN_PASSWORD}" ;;
        en:pw_set) printf 'Password set for %s. palaia did not save it.' "${NEW_USER}" ;;
        de:pw_set) printf 'Passwort für %s gesetzt. palaia hat es nicht gespeichert.' "${NEW_USER}" ;;
        en:pw_not_set) printf 'The password was not set: the login or the server refused it. Nothing was changed.' ;;
        de:pw_not_set) printf 'Das Passwort wurde nicht gesetzt: die Anmeldung oder der Server hat es abgelehnt. Es wurde nichts geändert.' ;;
    esac
}

# Prints the line <name> in the person's language.
say() {
    msg "${UI_LANG}" "$1"
    printf '\n'
}

# macOS: the first of the preferred languages (System Settings, Language &
# Region), which the system dialog's own buttons follow. defaults prints the
# list as an old-style property list, quoting only entries that are not
# plain letters and digits:
#   (
#       "de-DE",
#       "en-DE"
#   )
apple_language() {
    command -v defaults >/dev/null 2>&1 || return 1
    local list
    list="$(defaults read NSGlobalDomain AppleLanguages </dev/null 2>/dev/null)" || return 1
    list=${list//[[:space:]\"]/}
    list=${list#\(}
    list=${list%%[,\)]*}
    [ -n "${list}" ] || return 1
    printf '%s' "${list}"
}

# Elsewhere: the language gettext picks for programs' messages, the first
# entry of LANGUAGE, unless the locale is C, which ignores it; else the
# locale from LC_ALL, LC_MESSAGES or LANG, the first one set and not empty.
env_language() {
    local name="${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}" first="${LANGUAGE:-}"
    first="${first%%:*}"
    case "${name}" in
        "" | C | C.* | POSIX) ;;
        *) [ -z "${first}" ] || name="${first}" ;;
    esac
    printf '%s' "${name}"
}

# Sets UI_LANG once: German for de, de-* and de_*, English for anything else.
# Windows tells its display language only in the window's own PowerShell
# (window_windows), which saves a second, slow PowerShell start.
ui_language() {
    local name
    name="$(apple_language)" || name="$(env_language)"
    case "${name}" in
        de | de[-_.@]*) UI_LANG=de ;;
        *) UI_LANG=en ;;
    esac
}

# Each window_* function takes the target, asks for its password in a window
# and returns 0 with PW set, 1 when the person cancelled, closed the window or
# let it time out, or 3 when this computer cannot show that window. The window
# prints the password on its stdout, which only this script reads.

# macOS: a system dialog with a hidden field (AppleScript's display dialog,
# StandardAdditions). activate brings osascript itself to the front first, so
# the dialog does not open behind the app that started it; it sends no event
# to another app, so macOS asks no permission for it. Cancel raises error
# -128; giving up after a timeout returns "gave up". The text and the timeout
# reach osascript as arguments of its run handler; the password only on its
# stdout.
window_macos() {
    command -v osascript >/dev/null 2>&1 || return 3
    local out
    out="$(osascript \
        -e 'on run argv' \
        -e 'activate' \
        -e 'try' \
        -e 'set r to display dialog (item 1 of argv) default answer "" with hidden answer with title "palaia" giving up after ((item 2 of argv) as integer)' \
        -e 'on error number -128' \
        -e 'return "cancel:"' \
        -e 'end try' \
        -e 'if gave up of r then return "cancel:"' \
        -e 'return "ok:" & (text returned of r)' \
        -e 'end run' \
        "$(msg "${UI_LANG}" "${WINDOW_MSG}" "$1")" "${WINDOW_SECONDS}" </dev/null 2>/dev/null)" || return 3
    case "${out}" in
        ok:*) PW="${out#ok:}" ;;
        cancel:) return 1 ;;
        *) return 3 ;;
    esac
}

# Windows (Git Bash): a small password window shown by Windows PowerShell
# 5.1, which every Windows 10 and 11 has. Not Get-Credential: its dialog
# returns nothing both on Cancel and when it finds no window to belong to,
# as in a shell an app started, so a cancel could not be told from a window
# that never showed; and in PowerShell 6+ it asks in the console. It reads
# the display language (Get-UICulture) and shows the text and the Cancel
# button in German or English by it; its answer starts with that language,
# de or en, which the lines after the window then use. Both texts come in
# through environment variables, so the command stays fixed, Base64-encoded
# as UTF-8 like the password it writes back, so no code page changes a
# character on the way; base64 -d decodes the password from a pipe. The
# command holds no slash and no double quote, which Git Bash would rewrite
# on the way to a Windows program.
window_windows() {
    command -v powershell.exe >/dev/null 2>&1 || return 3
    command -v base64 >/dev/null 2>&1 || return 3
    local ps out lang en de
    IFS= read -r -d '' ps <<'POWERSHELL'
$ErrorActionPreference = 'Stop'
$lang = ''
try {
  $lang = 'en'
  $text = $env:PALAIA_KEY_TEXT_EN
  $cancel = 'Cancel'
  if ((Get-UICulture).Name -match '^de(-|$)') {
    $lang = 'de'
    $text = $env:PALAIA_KEY_TEXT_DE
    $cancel = 'Abbrechen'
  }
  Add-Type -AssemblyName System.Windows.Forms
  Add-Type -AssemblyName System.Drawing
  $f = New-Object Windows.Forms.Form
  $f.Text = 'palaia'
  $f.FormBorderStyle = 'FixedDialog'
  $f.StartPosition = 'CenterScreen'
  $f.MaximizeBox = $false
  $f.MinimizeBox = $false
  $f.TopMost = $true
  $f.ClientSize = New-Object Drawing.Size(380, 140)
  $l = New-Object Windows.Forms.Label
  $l.Text = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($text))
  $l.SetBounds(12, 12, 356, 40)
  $t = New-Object Windows.Forms.TextBox
  $t.UseSystemPasswordChar = $true
  $t.SetBounds(12, 58, 356, 24)
  $ok = New-Object Windows.Forms.Button
  $ok.Text = 'OK'
  $ok.DialogResult = 'OK'
  $ok.SetBounds(212, 100, 75, 26)
  $no = New-Object Windows.Forms.Button
  $no.Text = $cancel
  $no.DialogResult = 'Cancel'
  $no.SetBounds(293, 100, 75, 26)
  $f.Controls.AddRange(@($l, $t, $ok, $no))
  $f.AcceptButton = $ok
  $f.CancelButton = $no
  $timer = New-Object Windows.Forms.Timer
  $timer.Interval = [int]$env:PALAIA_KEY_SECONDS * 1000
  $timer.Add_Tick({ $f.DialogResult = 'Cancel'; $f.Close() })
  $f.Add_Shown({ $f.Activate(); $t.Focus(); $timer.Start() })
  if ($f.ShowDialog() -eq 'OK') {
    [Console]::Out.Write($lang + ':ok:' + [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($t.Text)))
  } else {
    [Console]::Out.Write($lang + ':cancel:')
  }
} catch {
  [Console]::Out.Write($lang + ':none:')
}
POWERSHELL
    en="$(msg en "${WINDOW_MSG}" "$1" | base64)" && de="$(msg de "${WINDOW_MSG}" "$1" | base64)" || return 3
    out="$(PALAIA_KEY_TEXT_EN="${en//$'\n'/}" PALAIA_KEY_TEXT_DE="${de//$'\n'/}" \
        PALAIA_KEY_SECONDS="${WINDOW_SECONDS}" \
        powershell.exe -NoProfile -NoLogo -Command "${ps}" </dev/null 2>/dev/null)" || return 3
    out="${out%$'\r'}"
    # <language>:<answer>; the language is empty when PowerShell could not
    # tell it, and then the one ui_language found stays.
    lang="${out%%:*}"
    out="${out#*:}"
    case "${lang}" in
        de | en) UI_LANG="${lang}" ;;
    esac
    case "${out}" in
        ok:*) PW="$(printf '%s' "${out#ok:}" | base64 -d)" || return 3 ;;
        cancel:) return 1 ;;
        *) return 3 ;;
    esac
}

# Runs the command for at most $1 seconds, for a computer without timeout(1):
# a watchdog ends it, and the exit status is 124 then, as timeout(1)'s. The
# command and the watchdog end with this function, also when the script is
# interrupted.
run_for() {
    local seconds="$1" pid watchdog rc
    shift
    "$@" &
    pid=$!
    (
        sleep "${seconds}" &
        nap=$!
        trap 'kill "${nap}" 2>/dev/null; exit 0' TERM
        wait "${nap}" && kill "${pid}" 2>/dev/null
    ) >/dev/null 2>&1 &
    watchdog=$!
    trap 'kill "${pid}" "${watchdog}" 2>/dev/null; exit 130' INT TERM HUP
    wait "${pid}"
    rc=$?
    kill "${watchdog}" 2>/dev/null
    wait "${watchdog}" 2>/dev/null
    # 143: killed by the watchdog's TERM.
    [ "${rc}" -eq 143 ] && rc=124
    return "${rc}"
}

# A Linux desktop: zenity (GNOME and most others), else kdialog (KDE). Both
# exit 0 on OK and 1 on Cancel; zenity 5 when its timeout ran out. kdialog
# has no timeout of its own, so timeout(1) closes it (exit 124). zenity also
# exits 1 when it cannot open the display; the install guide then asks
# whether a window showed and, if none did, uses PALAIA_KEY_TERMINAL=1.
window_linux() {
    [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] || return 3
    local out rc
    if command -v zenity >/dev/null 2>&1; then
        # zenity's password window has no text of its own, only a title.
        out="$(zenity --password --title="$(msg "${UI_LANG}" "${TITLE_MSG}" "$1")" \
            --timeout="${WINDOW_SECONDS}" </dev/null 2>/dev/null)"
        rc=$?
    elif command -v kdialog >/dev/null 2>&1; then
        if command -v timeout >/dev/null 2>&1; then
            out="$(timeout "${WINDOW_SECONDS}" kdialog --title palaia \
                --password "$(msg "${UI_LANG}" "${WINDOW_MSG}" "$1")" </dev/null 2>/dev/null)"
        elif command -v sleep >/dev/null 2>&1; then
            out="$(run_for "${WINDOW_SECONDS}" kdialog --title palaia \
                --password "$(msg "${UI_LANG}" "${WINDOW_MSG}" "$1")" </dev/null 2>/dev/null)"
        else
            # No way to end the window by itself: ask on the terminal instead.
            return 3
        fi
        rc=$?
    else
        return 3
    fi
    case "${rc}" in
        0) PW="${out}" ;;
        1 | 5 | 124) return 1 ;;
        *) return 3 ;;
    esac
}

# Asks in the first window this computer can show: 0 with PW set, 1
# cancelled, 3 no window here.
ask_in_a_window() {
    local window rc
    for window in window_macos window_windows window_linux; do
        "${window}" "$1"
        rc=$?
        [ "${rc}" -ne 3 ] && return "${rc}"
    done
    return 3
}

# Asks for one password for the target $1: a window shows the lines $2 (its
# text) and $3 (zenity's title), the terminal asks with $4, and $5 is the
# line for no password. Returns with PW set, or ends the script.
ask() {
    local asked=3
    WINDOW_MSG="$2"
    TITLE_MSG="$3"
    if [ "${PALAIA_KEY_TERMINAL:-}" != 1 ] && [ "${ON_TERMINAL}" != 1 ]; then
        ask_in_a_window "$1"
        asked=$?
    fi
    case "${asked}" in
        0) ;;
        1)
            say "$5"
            exit 1
            ;;
        *)
            if [ "${PALAIA_KEY_TERMINAL:-}" != 1 ] && [ "${ON_TERMINAL}" != 1 ]; then
                say no_window
            fi
            if ! { exec 3<>/dev/tty; } 2>/dev/null; then
                say no_terminal >&2
                exit 3
            fi
            ON_TERMINAL=1
            PW="$(read_hidden "$(msg "${UI_LANG}" "$4" "$1")")"
            exec 3>&-
            ;;
    esac
    if [ -z "${PW}" ]; then
        say "$5"
        exit 1
    fi
}

# --password <account>: the new password of the person's own account on
# the server $1, asked twice and handed to chpasswd there through ssh's
# stdin. The name follows the installer's rule (harden_user_name).
set_password() {
    local target="$1" first
    case "$2" in
        '' | root | [!a-z_]* | *[!a-z0-9_-]*) usage ;;
    esac
    [ "${#2}" -le 32 ] || usage
    NEW_USER="$2"
    ui_language
    ask "${target}" pw_window pw_title pw_prompt pw_none
    first="${PW}"
    PW=""
    ask "${target}" again_window again_title again_prompt pw_none
    if [ "${first}" != "${PW}" ]; then
        first=""
        PW=""
        say pw_differ
        exit 1
    fi
    first=""
    if [ "${#PW}" -lt "${MIN_PASSWORD}" ]; then
        PW=""
        say pw_short
        exit 1
    fi
    local key="${HOME}/.palaia-setup/key"
    local login=(ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15)
    if [ -f "${key}" ]; then
        login+=(-i "${key}")
    fi
    # Only for the account palaia made there; grep reads a file, so the
    # password on stdin reaches chpasswd alone.
    local step="sh -c 'grep -qx user=${NEW_USER} /etc/palaia/hardening && chpasswd'"
    local remote="if [ \"\$(id -u)\" = 0 ]; then ${step}; else sudo -n ${step}; fi"
    local set=1
    if printf '%s:%s\n' "${NEW_USER}" "${PW}" | "${login[@]}" "${target}" "${remote}"; then
        set=0
    fi
    PW=""
    if [ "${set}" -eq 0 ]; then
        say pw_set
    else
        say pw_not_set
        exit 1
    fi
}

main() {
    local target="${1:-}"
    case "${target}" in
        -*) usage ;;
        ?*@?*) ;;
        *) usage ;;
    esac
    if [ "$#" -gt 1 ]; then
        if [ "$#" -ne 3 ] || [ "$2" != --password ]; then
            usage
        fi
        set_password "${target}" "$3"
        return
    fi
    ui_language
    ask "${target}" window title prompt no_password

    local dir="${HOME}/.palaia-setup"
    local key="${dir}/key" askpass="${dir}/askpass"
    mkdir -p "${dir}" && chmod 700 "${dir}" || exit 1
    if [ ! -f "${key}" ]; then
        ssh-keygen -q -t ed25519 -N "" -C palaia-setup -f "${key}" </dev/null || exit 1
    fi
    # The helper prints the variable it is given; it holds no secret itself.
    printf '#!/bin/sh\nprintf "%%s\\n" "$SETUP_PW"\n' > "${askpass}" && chmod 700 "${askpass}" || exit 1

    # On the server: a last line without its line break (valid for sshd)
    # gets one first, so the setup key starts a line of its own and the key
    # before it stays whole (issue #827).
    local append="umask 077; mkdir -p .ssh && if tail -c 1 .ssh/authorized_keys 2>/dev/null | grep -q .; then echo >> .ssh/authorized_keys; fi && cat >> .ssh/authorized_keys"
    local added=1
    if SETUP_PW="${PW}" SSH_ASKPASS="${askpass}" SSH_ASKPASS_REQUIRE=force \
        ssh -o StrictHostKeyChecking=accept-new \
            -o PreferredAuthentications=password,keyboard-interactive \
            -o NumberOfPasswordPrompts=1 -o ConnectTimeout=15 "${target}" \
            "${append}" < "${key}.pub"; then
        added=0
    fi
    PW=""
    if [ "${added}" -eq 0 ]; then
        say added
    else
        say not_added
        exit 1
    fi
}

main "$@"
