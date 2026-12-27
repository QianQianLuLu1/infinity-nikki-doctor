# Run from a trusted local Skill. No installs, registry changes, network or PATH edits.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false

function Find-NikkiPython {
    $paths = @()
    foreach ($name in 'python.exe', 'python3.exe', 'py.exe') {
        foreach ($app in @(Get-Command -Name $name -CommandType Application -All -ErrorAction SilentlyContinue)) {
            $exe = $app.Source
            if ($exe -notmatch '^[A-Za-z]:\\' -or $exe -match '\\WindowsApps\\') { continue }
            if ($name -eq 'py.exe') {
                # List installed interpreters only. Never request a version from an installer.
                try {
                    foreach ($line in (& $exe -0p 2>$null)) {
                        if ($line -match '\s([A-Za-z]:\\.*?\\python(?:3(?:\.\d+)?)?\.exe)\s*$') { $paths += $Matches[1] }
                    }
                } catch { continue }
            } else { $paths += $exe }
        }
    }
    foreach ($file in ($paths | Select-Object -Unique)) {
        try {
            if ($file -match '\\WindowsApps\\' -or !(Test-Path -LiteralPath $file -PathType Leaf)) { continue }
            $version = & $file -I -S -B -X utf8 -c 'import sys,json,csv,statistics; print(sys.version.split()[0])' 2>$null
            if ($LASTEXITCODE -eq 0 -and $version -match '^3\.(\d+)\.\d+$' -and [int]$Matches[1] -ge 10) {
                return @{version = [string]$version; executable = $file}
            }
        } catch { continue }
    }
}

$runtime = Find-NikkiPython
$cim = $false
try {
    $cim = $null -ne (Get-CimInstance -ClassName Win32_OperatingSystem -Property Version -OperationTimeoutSec 5 -ErrorAction Stop)
} catch { $cim = $false }
$mode = if ($runtime -and $cim) { 'local' } else { 'conversation' }
[ordered]@{
    mode = $mode
    powershell = $PSVersionTable.PSVersion.ToString()
    cim_ok = $cim
    python_ok = ($null -ne $runtime)
    version = $runtime.version
    executable = $runtime.executable
} | ConvertTo-Json -Compress
