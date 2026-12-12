# Runs the Windows installer (src/palaia_hub/devices/scripts/install.ps1)
# for real, the way the dashboard's line does: `irm <url> | iex`, under
# Windows PowerShell 5.1 and PowerShell 7, against a fake download server
# (PALAIA_DEVICE_DOWNLOAD). The fake palaia.exe records its arguments, so
# the check sees whether `palaia signin --hub <url>` ran.
#
# Run from Windows PowerShell 5.1 (it builds the fake exe with Add-Type):
#   powershell -NoProfile -File install_ps1_check.ps1
# The v3 CI's `device-install-windows` lane does. The hub's own rendering of
# the template (quoting) is tested in test_install_scripts.py.

$ErrorActionPreference = 'Stop'

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$template = Join-Path $here '..\..\src\palaia_hub\devices\scripts\install.ps1'
$version = '9.9.9-check'
$hub = "http://hub.example.test/it's"

function Quote([string]$value) { "'" + $value.Replace("'", "''") + "'" }

function Fail([string]$message) {
    Write-Host "FAIL: $message"
    exit 1
}

$work = Join-Path ([IO.Path]::GetTempPath()) ('palaia-ps1-check-' + [guid]::NewGuid().ToString('N'))
$good = Join-Path $work 'good'
$bad = Join-Path $work 'bad'
New-Item -ItemType Directory -Path $good, $bad | Out-Null

$arch = 'amd64'
if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { $arch = 'arm64' }
$asset = "palaia_${version}_windows_${arch}.exe"
$sums = "palaia_${version}_checksums.txt"

$fake = @'
using System;
using System.IO;
public static class FakePalaia {
    public static void Main(string[] args) {
        File.WriteAllLines(Environment.GetEnvironmentVariable("PALAIA_TEST_ARGS"), args);
    }
}
'@
Add-Type -TypeDefinition $fake -OutputAssembly (Join-Path $good $asset) -OutputType ConsoleApplication
$hash = (Get-FileHash -Algorithm SHA256 (Join-Path $good $asset)).Hash.ToLowerInvariant()
Set-Content -Path (Join-Path $good $sums) -Value "$hash  $asset" -Encoding ascii
Copy-Item (Join-Path $good $asset) (Join-Path $bad $asset)
Add-Content -Path (Join-Path $bad $asset) -Value 'tampered'
Set-Content -Path (Join-Path $bad $sums) -Value "$hash  $asset" -Encoding ascii

$script = Get-Content -Raw -Path $template
$script = $script.Replace('@@PALAIA_HUB@@', (Quote $hub))
$script = $script.Replace('@@PALAIA_VERSION@@', (Quote $version))
$script = $script.Replace('@@PALAIA_DOWNLOAD@@', (Quote 'https://example.invalid/not-used'))
if ($script.Contains('@@')) { Fail 'a placeholder was left in the template' }
# As the hub serves it: UTF-8 without a byte-order mark, as text/plain.
[IO.File]::WriteAllText((Join-Path $work 'install.ps1'), $script, (New-Object Text.UTF8Encoding $false))
$serverScript = Join-Path ([IO.Path]::GetTempPath()) ('palaia-ps1-serve-' + [guid]::NewGuid().ToString('N') + '.py')
@'
import functools
import http.server
import sys


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".ps1": "text/plain; charset=utf-8",
    }

    def log_message(self, *args):
        pass


port, root = int(sys.argv[1]), sys.argv[2]
http.server.ThreadingHTTPServer(
    ("127.0.0.1", port), functools.partial(Handler, directory=root)
).serve_forever()
'@ | Set-Content -Path $serverScript -Encoding ascii

$listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
$listener.Start()
$port = $listener.LocalEndpoint.Port
$listener.Stop()
$server = Start-Process -FilePath python -ArgumentList $serverScript, $port, $work -PassThru -WindowStyle Hidden
try {
    $base = "http://127.0.0.1:$port"
    for ($i = 0; $i -lt 50; $i++) {
        try { Invoke-WebRequest -UseBasicParsing "$base/install.ps1" | Out-Null; break } catch { Start-Sleep -Milliseconds 200 }
    }

    $shells = @('powershell')
    if (Get-Command pwsh -ErrorAction SilentlyContinue) { $shells += 'pwsh' } else { Fail 'pwsh is not installed' }

    foreach ($shell in $shells) {
        foreach ($case in 'good', 'bad') {
            $bin = Join-Path $work "bin-$shell-$case"
            $argsFile = Join-Path $work "args-$shell-$case.txt"
            $env:PALAIA_DEVICE_DOWNLOAD = "$base/$case"
            $env:PALAIA_INSTALL_DIR = $bin
            $env:PALAIA_TEST_ARGS = $argsFile
            & $shell -NoProfile -NonInteractive -Command "irm $base/install.ps1 | iex"
            $code = $LASTEXITCODE
            $exe = Join-Path $bin 'palaia.exe'
            if ($case -eq 'good') {
                if ($code -ne 0) { Fail "$shell exited $code on a good download" }
                if (-not (Test-Path $exe)) { Fail "$shell did not install palaia.exe" }
                $seen = @(Get-Content $argsFile)
                if (($seen -join '|') -ne "signin|--hub|$hub") { Fail "$shell ran palaia with: $($seen -join ' ')" }
                $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
                if (-not (($userPath -split ';') -contains $bin)) { Fail "$shell did not add $bin to the user PATH" }
                Write-Host "ok: $shell installs, checks and signs in"
            } else {
                if ($code -eq 0) { Fail "$shell accepted a damaged download" }
                if (Test-Path $exe) { Fail "$shell installed a damaged download" }
                if (Test-Path $argsFile) { Fail "$shell ran a damaged download" }
                Write-Host "ok: $shell refuses a damaged download"
            }
        }
    }
} finally {
    Stop-Process -Id $server.Id -Force -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force -LiteralPath $work -ErrorAction SilentlyContinue
    Remove-Item -Force -LiteralPath $serverScript -ErrorAction SilentlyContinue
}
Write-Host 'install.ps1 check passed'
