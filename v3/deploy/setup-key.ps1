# palaia setup key for PowerShell: lets this computer log in to a server with
# a key, using the server's password exactly once (issue #720, after #700).
#
#   [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12; & ([scriptblock]::Create((irm https://get.palaia.ai/key.ps1))) <user>@<address>
#
# The PowerShell twin of setup-key.sh (get.palaia.ai/key), for Windows
# computers whose shell is PowerShell: Codex's default shell on Windows, and
# the Claude app's Code tab without Git for Windows. It runs on the person's
# own computer, never on the server; the install guide's assistant starts it
# itself (v3/clients/skills/palaia-install/SKILL.md, 3b). The line works in
# Windows PowerShell 5.1 and PowerShell 7 and needs no change to the
# execution policy: that policy covers script files, and this one arrives as
# text that the line turns into a script block (about_Execution_Policies).
# A script block also takes the <user>@<address> argument, which a plain
# `irm ... | iex` could not. The first part of the line adds TLS 1.2 to what
# Windows PowerShell 5.1 offers: by default it offers only SSL 3 and TLS 1.0
# where the computer does not turn on strong cryptography for .NET Framework,
# and get.palaia.ai takes TLS 1.2 and 1.3 only. Microsoft's own one-line
# installers do the same (dotnet-install.ps1); PowerShell 7 runs it as well.
#
# It does what setup-key.sh does, the same way: it makes a key for this
# install only (~/.palaia-setup/key, comment "palaia-setup"), asks for the
# server password in the same palaia password window (the Windows window of
# setup-key.sh, shown by Windows PowerShell 5.1), says so in one line where no
# window can be shown and asks on the terminal instead, with a star per
# character, and stops with a line of its own where there is no terminal
# either. $env:PALAIA_KEY_TERMINAL = 1 skips the window, as PALAIA_KEY_TERMINAL=1
# does there. ssh then adds the key on the server with the password, once;
# every later login uses the key, and the install guide removes the key from
# the server and here once setup is done (SKILL.md, Step 3). The window and
# every line it prints speak the computer's language: German when the display
# language (Get-UICulture) is German, English otherwise; only the usage line
# stays English.
#
# The password reaches this script only from the window's stdout or from the
# terminal, never through a command line, a file, an environment variable of
# this PowerShell or its history, and is handed to ssh once, in the
# environment of that one ssh process: SETUP_PW, which ssh passes on to its
# askpass helper, the only program that reads it (SSH_ASKPASS with
# SSH_ASKPASS_REQUIRE=force, OpenSSH 8.4+). Windows' own ssh needs three
# things more, all read from Win32-OpenSSH's source (PowerShell/openssh-
# portable, readpass.c and contrib/win32/win32compat):
#  - DISPLAY. The ssh of Windows 10 (7.7p1, 8.1p1) knows no
#    SSH_ASKPASS_REQUIRE and uses the helper only when DISPLAY is set and it
#    cannot open /dev/tty, which on Windows it never can.
#  - A helper that is a command, not a file name: Windows starts the helper
#    with CreateProcess, which runs no script. SSH_ASKPASS names Windows
#    PowerShell with -File and the helper script; ssh adds its prompt as one
#    more argument, which reaches the helper as data. A .cmd helper would let
#    cmd.exe parse that prompt, and with keyboard-interactive the server
#    writes it.
#  - The key in the command instead of on ssh's stdin: the helper inherits
#    ssh's stdin, and a PowerShell that reads it would take the key. So ssh's
#    stdin is empty, and the remote command appends the very line the key
#    file holds.
#
# Status: the last line says what happened, and $LASTEXITCODE holds 0 key
# added; 1 no key added (the login failed, the window was cancelled or left
# open too long, or there is no ssh); 2 usage; 3 there is nowhere to ask for
# the password here (no window and no terminal). It never calls exit: the
# line runs inside the caller's PowerShell, which exit would close.
#
# The file is plain ASCII, the German letters written as \u escapes, so that
# no code page on the way changes one (irm in Windows PowerShell 5.1 reads a
# download that names no charset as ISO-8859-1). Everything runs from the
# last line.

Set-StrictMode -Version 3.0
$ErrorActionPreference = 'Stop'

# How long the password window waits before it closes by itself.
$WindowSeconds = 300

# Everything the person reads, in English and German, with {0} for
# <user>@<address>; setup-key.sh's texts word for word, plus no_ssh.
$Messages = @{
    'en:window'      = 'Server password for {0}. palaia uses it once to add a setup key and does not save it.'
    'de:window'      = 'Server-Passwort f\u00fcr {0}. palaia nutzt es einmal f\u00fcr einen Setup-Schl\u00fcssel und speichert es nicht.'
    'en:prompt'      = 'Server password for {0}: '
    'de:prompt'      = 'Server-Passwort f\u00fcr {0}: '
    'en:no_password' = 'No password was given, so no key was added. Nothing was saved.'
    'de:no_password' = 'Kein Passwort eingegeben, also kein Schl\u00fcssel hinzugef\u00fcgt. Es wurde nichts gespeichert.'
    'en:no_window'   = 'No password window can be shown here, so the password is asked in the terminal.'
    'de:no_window'   = 'Hier kann kein Passwortfenster angezeigt werden, also wird das Passwort im Terminal abgefragt.'
    'en:no_terminal' = 'There is no terminal here to type the password into either. Run this line in a terminal.'
    'de:no_terminal' = 'Hier gibt es auch kein Terminal, in das du das Passwort eingeben kannst. F\u00fchr diese Zeile in einem Terminal aus.'
    'en:added'       = 'Key added. Your password was not saved.'
    'de:added'       = 'Der Schl\u00fcssel wurde hinzugef\u00fcgt. Dein Passwort wurde nicht gespeichert.'
    'en:not_added'   = 'No key added. Nothing was saved.'
    'de:not_added'   = 'Kein Schl\u00fcssel hinzugef\u00fcgt. Es wurde nichts gespeichert.'
    'en:no_ssh'      = 'This computer has no ssh, so no key was added. Nothing was saved.'
    'de:no_ssh'      = 'Auf diesem Computer gibt es kein ssh, also wurde kein Schl\u00fcssel hinzugef\u00fcgt. Es wurde nichts gespeichert.'
}

# The password window: setup-key.sh's Windows window, character for
# character (the tests compare the two). Windows PowerShell 5.1 shows it in a
# process of its own: WinForms needs a single-threaded apartment, which
# PowerShell 7 does not promise, and a stand-in for powershell.exe can take
# its place in the tests. It reads the display language itself, picks the
# text (Base64 of UTF-8, from PALAIA_KEY_TEXT_EN and _DE) and its Cancel
# button by it, closes itself after PALAIA_KEY_SECONDS, and answers on its
# stdout with <language>:ok:<password as Base64 of UTF-8>, <language>:cancel:
# or <language>:none: when it could not show a window. Not Get-Credential:
# its dialog returns nothing both on Cancel and when it finds no window to
# belong to, and in PowerShell 7 it asks in the console.
$WindowScript = @'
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
'@

# ssh's askpass helper on Windows, run by Windows PowerShell with -File: it
# prints the password ssh hands it in SETUP_PW, as UTF-8 so that every
# letter reaches the server as typed, and holds no secret itself.
$WindowsHelper = @'
# palaia setup key: ssh runs this to read the server password from SETUP_PW.
$bytes = [Text.Encoding]::UTF8.GetBytes([string]$env:SETUP_PW + "`n")
$out = [Console]::OpenStandardOutput()
$out.Write($bytes, 0, $bytes.Length)
$out.Flush()
'@

# Elsewhere (macOS, Linux) the helper of setup-key.sh.
$PosixHelper = "#!/bin/sh`nprintf `"%s\n`" `"`$SETUP_PW`"`n"

function Get-Message {
    param([string] $Language, [string] $Name, [string] $Target = '')
    [regex]::Unescape($Messages["${Language}:$Name"]) -f $Target
}

# Prints a line on stdout, as setup-key.sh's say does.
function Write-Line {
    param([string] $Text)
    [Console]::Out.WriteLine($Text)
}

# de when the display language is German (de, de-DE, de-AT, ...), else en.
function Get-UILanguage {
    $name = ''
    try { $name = (Get-UICulture).Name } catch { $name = '' }
    if ($name -match '^de(-|$)') { return 'de' }
    'en'
}

# The full path of a program on the PATH, or '' when there is none.
# PowerShell never looks in the current folder for it.
function Find-Program {
    param([string] $Name)
    $found = @(Get-Command -Name $Name -CommandType Application -ErrorAction SilentlyContinue)
    if ($found.Count -eq 0) { return '' }
    $found[0].Path
}

# One command line from single arguments, quoted the way Windows programs
# split it again (CommandLineToArgvW): what Windows PowerShell 5.1 does wrong
# for empty arguments and double quotes, which a key without a passphrase
# needs. .NET splits it the same way on macOS and Linux.
function Join-CommandLine {
    param([string[]] $Arguments)
    $quoted = foreach ($argument in $Arguments) {
        if ($argument -ne '' -and $argument -notmatch '[\s"]') {
            $argument
            continue
        }
        $line = New-Object Text.StringBuilder
        $null = $line.Append('"')
        $backslashes = 0
        foreach ($c in $argument.ToCharArray()) {
            if ($c -eq [char]92) {
                $backslashes++
                continue
            }
            if ($c -eq [char]34) {
                $null = $line.Append([char]92, 2 * $backslashes + 1)
            } elseif ($backslashes -gt 0) {
                $null = $line.Append([char]92, $backslashes)
            }
            $backslashes = 0
            $null = $line.Append($c)
        }
        if ($backslashes -gt 0) { $null = $line.Append([char]92, 2 * $backslashes) }
        $null = $line.Append('"')
        $line.ToString()
    }
    $quoted -join ' '
}

# Runs a program with these arguments and its stdin empty and closed, as
# setup-key.sh's </dev/null does. Environment adds variables to that one
# process only, never to this PowerShell. Capture reads its stdout and drops
# its stderr, in a process without a console window of its own; otherwise
# both go where this PowerShell's go. Returns the exit code and the output.
function Invoke-Program {
    param(
        [string] $Path,
        [string[]] $Arguments,
        [hashtable] $Environment = @{},
        [switch] $Capture
    )
    $start = New-Object Diagnostics.ProcessStartInfo
    $start.FileName = $Path
    $start.Arguments = Join-CommandLine $Arguments
    $start.UseShellExecute = $false
    $start.RedirectStandardInput = $true
    if ($Capture) {
        $start.RedirectStandardOutput = $true
        $start.RedirectStandardError = $true
        $start.CreateNoWindow = $true
    }
    foreach ($name in $Environment.Keys) {
        $start.EnvironmentVariables[$name] = $Environment[$name]
    }
    $process = [Diagnostics.Process]::Start($start)
    $process.StandardInput.Close()
    $output = ''
    if ($Capture) {
        $errors = $process.StandardError.ReadToEndAsync()
        $output = $process.StandardOutput.ReadToEnd()
        $null = $errors.Result
    }
    $process.WaitForExit()
    @{ Code = $process.ExitCode; Output = $output }
}

function ConvertTo-Base64Text {
    param([string] $Text)
    [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($Text))
}

# Asks in the password window. Status 0 with the password, 1 when the
# person cancelled, closed the window or let it time out, 3 when this
# computer cannot show it; Language is the one the window used, or '' when
# it could not tell.
function Read-WindowPassword {
    param([string] $Target)
    $none = @{ Status = 3; Secret = ''; Language = '' }
    $program = Find-Program 'powershell.exe'
    if ($program -eq '') { return $none }
    $texts = @{
        PALAIA_KEY_TEXT_EN = ConvertTo-Base64Text (Get-Message -Language 'en' -Name 'window' -Target $Target)
        PALAIA_KEY_TEXT_DE = ConvertTo-Base64Text (Get-Message -Language 'de' -Name 'window' -Target $Target)
        PALAIA_KEY_SECONDS = [string] $WindowSeconds
    }
    $arguments = @('-NoProfile', '-NoLogo', '-Command', $WindowScript)
    $window = Invoke-Program -Path $program -Arguments $arguments -Environment $texts -Capture
    if ($window.Code -ne 0) { return $none }
    $out = $window.Output.TrimEnd([char[]] "`r`n")
    $colon = $out.IndexOf(':')
    if ($colon -lt 0) { return $none }
    $language = $out.Substring(0, $colon)
    $answer = $out.Substring($colon + 1)
    if ($language -ne 'de' -and $language -ne 'en') { $language = '' }
    if ($answer -eq 'cancel:') { return @{ Status = 1; Secret = ''; Language = $language } }
    if (-not $answer.StartsWith('ok:')) { return @{ Status = 3; Secret = ''; Language = $language } }
    try {
        $secret = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($answer.Substring(3)))
    } catch {
        return @{ Status = 3; Secret = ''; Language = $language }
    }
    @{ Status = 0; Secret = $secret; Language = $language }
}

# A terminal the person can type into and read from: neither stdin nor
# stdout taken over by the program that started this PowerShell.
function Test-Terminal {
    -not [Console]::IsInputRedirected -and -not [Console]::IsOutputRedirected
}

# Reads one line on the terminal, showing a star per character and taking
# one back on Backspace, like setup-key.sh's read_hidden.
function Read-HiddenLine {
    param([string] $Prompt)
    [Console]::Out.Write($Prompt)
    $typed = New-Object Text.StringBuilder
    while ($true) {
        $key = [Console]::ReadKey($true)
        if ($key.Key -eq [ConsoleKey]::Enter) { break }
        if ($key.Key -eq [ConsoleKey]::Backspace) {
            if ($typed.Length -gt 0) {
                $typed.Length--
                [Console]::Out.Write("`b `b")
            }
            continue
        }
        if ($key.KeyChar -eq [char]0) { continue }
        $null = $typed.Append($key.KeyChar)
        [Console]::Out.Write('*')
    }
    [Console]::Out.WriteLine()
    $typed.ToString()
}

# The askpass helper for this computer: its file name and content, and what
# SSH_ASKPASS says to run it. On Windows a command, Windows PowerShell with
# -File and the helper (see the top); elsewhere the helper itself.
function Get-AskpassHelper {
    param([bool] $OnWindows, [string] $Folder, [string] $SystemRoot)
    if ($OnWindows) {
        $file = $Folder.TrimEnd('\') + '\askpass.ps1'
        $powershell = $SystemRoot.TrimEnd('\') + '\System32\WindowsPowerShell\v1.0\powershell.exe'
        return @{
            File    = $file
            Content = $WindowsHelper
            Command = $powershell + ' -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + $file + '"'
        }
    }
    $file = Join-Path -Path $Folder -ChildPath 'askpass'
    @{ File = $file; Content = $PosixHelper; Command = $file }
}

function Invoke-KeyStep {
    param([object[]] $Arguments)
    $target = ''
    if ($Arguments.Count -gt 0 -and $null -ne $Arguments[0]) { $target = [string] $Arguments[0] }
    if ($target -like '-*' -or $target -notlike '?*@?*') {
        [Console]::Error.WriteLine('Usage: [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12; & ([scriptblock]::Create((irm https://get.palaia.ai/key.ps1))) <user>@<address>')
        return 2
    }
    $language = Get-UILanguage
    $ssh = Find-Program 'ssh'
    $keygen = Find-Program 'ssh-keygen'
    if ($ssh -eq '' -or $keygen -eq '') {
        Write-Line (Get-Message $language 'no_ssh')
        return 1
    }

    $terminalOnly = $env:PALAIA_KEY_TERMINAL -eq '1'
    $asked = 3
    $secret = ''
    if (-not $terminalOnly) {
        $window = Read-WindowPassword $target
        $asked = $window.Status
        $secret = $window.Secret
        if ($window.Language -ne '') { $language = $window.Language }
    }
    if ($asked -eq 1) {
        Write-Line (Get-Message $language 'no_password')
        return 1
    }
    if ($asked -ne 0) {
        if (-not $terminalOnly) { Write-Line (Get-Message $language 'no_window') }
        if (-not (Test-Terminal)) {
            [Console]::Error.WriteLine((Get-Message $language 'no_terminal'))
            return 3
        }
        $secret = Read-HiddenLine (Get-Message -Language $language -Name 'prompt' -Target $target)
    }
    if ($secret -eq '') {
        Write-Line (Get-Message $language 'no_password')
        return 1
    }

    $onWindows = [Environment]::OSVersion.Platform -eq [PlatformID]::Win32NT
    $folder = Join-Path -Path $HOME -ChildPath '.palaia-setup'
    $key = Join-Path -Path $folder -ChildPath 'key'
    $helper = Get-AskpassHelper -OnWindows $onWindows -Folder $folder -SystemRoot ([string] $env:SystemRoot)
    try {
        $null = New-Item -ItemType Directory -Path $folder -Force
        if (-not $onWindows) { [IO.File]::SetUnixFileMode($folder, 'UserRead, UserWrite, UserExecute') }
        if (-not (Test-Path -LiteralPath $key -PathType Leaf)) {
            $made = Invoke-Program -Path $keygen -Arguments @('-q', '-t', 'ed25519', '-N', '', '-C', 'palaia-setup', '-f', $key)
            if ($made.Code -ne 0) { throw 'ssh-keygen failed' }
        }
        # The line ssh-keygen wrote; nothing else goes into the command.
        $line = ([IO.File]::ReadAllText($key + '.pub')).Trim()
        if ($line -notmatch '^ssh-ed25519 [A-Za-z0-9+/]+=* palaia-setup$') { throw 'not the setup key' }
        [IO.File]::WriteAllText($helper.File, $helper.Content)
        if (-not $onWindows) { [IO.File]::SetUnixFileMode($helper.File, 'UserRead, UserWrite, UserExecute') }
    } catch {
        Write-Line (Get-Message $language 'not_added')
        return 1
    }

    $display = [string] $env:DISPLAY
    if ($display -eq '') { $display = '1' }
    # On the server: a last line without its line break (valid for sshd) gets
    # one first, so the setup key starts a line of its own and the key before
    # it stays whole (issue #827).
    $login = Invoke-Program -Path $ssh -Arguments @(
        '-o', 'StrictHostKeyChecking=accept-new',
        '-o', 'PreferredAuthentications=password,keyboard-interactive',
        '-o', 'NumberOfPasswordPrompts=1', '-o', 'ConnectTimeout=15', $target,
        "umask 077; mkdir -p .ssh && if tail -c 1 .ssh/authorized_keys 2>/dev/null | grep -q .; then echo >> .ssh/authorized_keys; fi && echo '$line' >> .ssh/authorized_keys"
    ) -Environment @{
        SETUP_PW            = $secret
        SSH_ASKPASS         = $helper.Command
        SSH_ASKPASS_REQUIRE = 'force'
        DISPLAY             = $display
    }
    $secret = ''
    if ($login.Code -ne 0) {
        Write-Line (Get-Message $language 'not_added')
        return 1
    }
    Write-Line (Get-Message $language 'added')
    0
}

$global:LASTEXITCODE = Invoke-KeyStep $args
