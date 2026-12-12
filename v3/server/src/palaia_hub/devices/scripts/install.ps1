# Installs the palaia command on this computer and signs it in to your
# palaia hub. Served by the hub at /gateway/v1/install.ps1; run it with
#   irm <hub>/gateway/v1/install.ps1 | iex
# in Windows PowerShell 5.1 or PowerShell 7.
#
# What it does: downloads the palaia command of the hub's own version from
# the palaia release on GitHub, checks its SHA-256 checksum, puts it into
# your own programs folder (no administrator rights), adds that folder to
# your PATH, then runs `palaia signin --hub <hub>`.
#
# PALAIA_DEVICE_DOWNLOAD  download from this address instead of GitHub
#                         (test and development builds)
# PALAIA_INSTALL_DIR      install into this folder instead of
#                         %LOCALAPPDATA%\Programs\palaia
#
# Everything runs inside one script block, so nothing is left behind in
# your PowerShell session, and an error stops the installer without
# closing your window.

& {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'

    $hub = @@PALAIA_HUB@@
    $version = @@PALAIA_VERSION@@
    $releaseDownload = @@PALAIA_DOWNLOAD@@

    $archName = $env:PROCESSOR_ARCHITEW6432
    if (-not $archName) { $archName = $env:PROCESSOR_ARCHITECTURE }
    switch ($archName) {
        'AMD64' { $arch = 'amd64' }
        'ARM64' { $arch = 'arm64' }
        default { throw "palaia: this computer's processor ($archName) is not supported." }
    }

    $base = $releaseDownload
    if ($env:PALAIA_DEVICE_DOWNLOAD) { $base = $env:PALAIA_DEVICE_DOWNLOAD }
    $base = $base.TrimEnd('/')
    $asset = "palaia_${version}_windows_${arch}.exe"
    $sums = "palaia_${version}_checksums.txt"

    $binDir = $env:PALAIA_INSTALL_DIR
    if (-not $binDir) { $binDir = Join-Path $env:LOCALAPPDATA 'Programs\palaia' }

    # Windows PowerShell 5.1 may still default to TLS 1.0.
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

    $work = Join-Path ([IO.Path]::GetTempPath()) ('palaia-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $work | Out-Null
    try {
        Write-Host "Downloading the palaia command $version for windows/$arch ..."
        try {
            Invoke-WebRequest -UseBasicParsing -Uri "$base/$asset" -OutFile (Join-Path $work $asset)
            Invoke-WebRequest -UseBasicParsing -Uri "$base/$sums" -OutFile (Join-Path $work $sums)
        } catch {
            throw "palaia: could not download from $base. Check this computer's internet connection and run the line again."
        }

        $expected = $null
        foreach ($line in Get-Content -LiteralPath (Join-Path $work $sums)) {
            $parts = $line.Trim() -split '\s+'
            if ($parts.Count -ge 2 -and ($parts[1] -eq $asset -or $parts[1] -eq "*$asset")) {
                $expected = $parts[0].ToLowerInvariant()
                break
            }
        }
        if (-not $expected) { throw "palaia: the checksum list has no entry for $asset." }
        $actual = (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $work $asset)).Hash.ToLowerInvariant()
        if ($actual -ne $expected) {
            throw 'palaia: the download is damaged or not the published file (SHA-256 does not match). Nothing was installed.'
        }

        New-Item -ItemType Directory -Force -Path $binDir | Out-Null
        $exe = Join-Path $binDir 'palaia.exe'
        Move-Item -Force -LiteralPath (Join-Path $work $asset) -Destination $exe
        Write-Host "Installed the palaia command at $exe."
    } finally {
        Remove-Item -Recurse -Force -LiteralPath $work -ErrorAction SilentlyContinue
    }

    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    if (-not $userPath) { $userPath = '' }
    if (-not (($userPath -split ';') -contains $binDir)) {
        $newPath = (@($userPath.TrimEnd(';'), $binDir) | Where-Object { $_ }) -join ';'
        [Environment]::SetEnvironmentVariable('Path', $newPath, 'User')
        Write-Host "Added $binDir to your PATH (new windows will find 'palaia')."
    }
    if (-not (($env:Path -split ';') -contains $binDir)) { $env:Path = "$binDir;$env:Path" }

    Write-Host "Signing this computer in to $hub ..."
    & $exe signin --hub $hub
}
