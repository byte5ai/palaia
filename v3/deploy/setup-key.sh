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
# Exit status: 0 key added; 1 no key added (the login failed, or the window
# was cancelled or left open too long); 2 usage; 3 there is nowhere to ask
# for the password here (no window and no terminal).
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
        "$(msg "${UI_LANG}" window "$1")" "${WINDOW_SECONDS}" </dev/null 2>/dev/null)" || return 3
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
    en="$(msg en window "$1" | base64)" && de="$(msg de window "$1" | base64)" || return 3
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
        out="$(zenity --password --title="$(msg "${UI_LANG}" title "$1")" \
            --timeout="${WINDOW_SECONDS}" </dev/null 2>/dev/null)"
        rc=$?
    elif command -v kdialog >/dev/null 2>&1; then
        if command -v timeout >/dev/null 2>&1; then
            out="$(timeout "${WINDOW_SECONDS}" kdialog --title palaia \
                --password "$(msg "${UI_LANG}" window "$1")" </dev/null 2>/dev/null)"
        else
            out="$(kdialog --title palaia --password "$(msg "${UI_LANG}" window "$1")" \
                </dev/null 2>/dev/null)"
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

main() {
    local target="${1:-}"
    case "${target}" in
        -*) usage ;;
        ?*@?*) ;;
        *) usage ;;
    esac
    ui_language

    local asked=3
    if [ "${PALAIA_KEY_TERMINAL:-}" != 1 ]; then
        ask_in_a_window "${target}"
        asked=$?
    fi
    case "${asked}" in
        0) ;;
        1)
            say no_password
            exit 1
            ;;
        *)
            if [ "${PALAIA_KEY_TERMINAL:-}" != 1 ]; then
                say no_window
            fi
            if ! { exec 3<>/dev/tty; } 2>/dev/null; then
                say no_terminal >&2
                exit 3
            fi
            PW="$(read_hidden "$(msg "${UI_LANG}" prompt "${target}")")"
            exec 3>&-
            ;;
    esac
    if [ -z "${PW}" ]; then
        say no_password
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

    local added=1
    if SETUP_PW="${PW}" SSH_ASKPASS="${askpass}" SSH_ASKPASS_REQUIRE=force \
        ssh -o StrictHostKeyChecking=accept-new \
            -o PreferredAuthentications=password,keyboard-interactive \
            -o NumberOfPasswordPrompts=1 -o ConnectTimeout=15 "${target}" \
            "umask 077; mkdir -p .ssh && cat >> .ssh/authorized_keys" < "${key}.pub"; then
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
