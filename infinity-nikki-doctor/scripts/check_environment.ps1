# Run from a trusted local Skill. No installs, registry changes, network or PATH edits.
param([switch]$Player, [ValidateSet('zh-CN', 'en')][string]$Language = 'zh-CN',
      [string]$PythonPath)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false

function Find-NikkiPython {
    $paths = @()
    if ($PythonPath) {
        if ($PythonPath -notmatch '^[a-zA-Z]:\\[^:]*\\python(?:3(?:\.\d+)?)?\.exe$' -or
            $PythonPath -match '\\\.\.?\\') { throw 'Expected an absolute local Python executable path.' }
        $paths += $PythonPath
    }
    $names = if (!$PythonPath) { 'python.exe', 'python3.exe', 'py.exe' }
    foreach ($name in $names) {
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
    $issue = 'python_missing'
    foreach ($file in ($paths | Select-Object -Unique)) {
        try {
            if ($file -match '\\WindowsApps\\' -or !(Test-Path -LiteralPath $file -PathType Leaf)) { continue }
            if ($issue -eq 'python_missing') { $issue = 'python_unavailable' }
            $version = & $file -I -S -B -X utf8 -c 'import sys,json,csv,statistics; print(sys.version.split()[0])' 2>$null
            if ($LASTEXITCODE -eq 0 -and $version -match '^3\.(\d+)\.\d+$') {
                if ([int]$Matches[1] -lt 10) { $issue = 'python_old'; continue }
                return @{version = [string]$version; executable = $file; issue = $null}
            }
        } catch { continue }
    }
    return @{issue = $issue; version = $null; executable = $null}
}

$runtime = Find-NikkiPython
$cim = $false
try {
    $cim = $null -ne (Get-CimInstance -ClassName Win32_OperatingSystem -Property Version -OperationTimeoutSec 5 -ErrorAction Stop)
} catch { $cim = $false }
$issues = @()
if ($runtime.issue) { $issues += $runtime.issue }
if (!$cim) { $issues += 'cim_unavailable' }
$mode = if ($issues.Count -eq 0) { 'local' } else { 'conversation' }
$choices = @()
if ($runtime.issue) { $choices += 'install_guide' }
if ($mode -eq 'local') { $choices += 'continue' } else { $choices += 'retry' }
$choices += 'conversation'
if ($Player) {
    $catalog = Get-Content -LiteralPath (Join-Path $PSScriptRoot "../assets/i18n_$Language.json") -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($mode -eq 'local') { $catalog.'env.local' } else { $catalog.'env.unavailable' }
    "Windows PowerShell " + $PSVersionTable.PSVersion.ToString()
    if (!$runtime.issue) { "Python " + $runtime.version }
    if ($cim) { $catalog.'env.cim_ready' }
    foreach ($code in ($issues + $choices)) { $catalog."env.$code" }
    return
}
[ordered]@{
    mode = $mode
    powershell = $PSVersionTable.PSVersion.ToString()
    cim_ok = $cim
    python_ok = ($null -eq $runtime.issue)
    issues = $issues
    choices = $choices
    version = $runtime.version
    executable = $runtime.executable
} | ConvertTo-Json -Compress
