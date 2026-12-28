# Called only by repair_local.py. No shell fragments, path search, elevation or restart.
# ASCII for Windows PowerShell 5.1. Private values travel on stdin, never in a command line.
param([ValidateSet('Inspect', 'Commit')][string]$Mode = 'Inspect')
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false

function Get-NikkiPlanId {
    $value = (& $script:powercfg /getactivescheme | Out-String)
    if ($LASTEXITCODE -ne 0 -or $value -notmatch $script:guidPattern) { throw 'power' }
    return $Matches[0].ToLowerInvariant()
}
function Get-NikkiGpuValue {
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($script:gpuKey, $false)
    if ($null -eq $key) { return $null }
    try {
        if ($script:exe -notin $key.GetValueNames()) { return $null }
        if ($key.GetValueKind($script:exe) -ne [Microsoft.Win32.RegistryValueKind]::String) { throw 'type' }
        return $key.GetValue($script:exe)
    } finally { $key.Dispose() }
}
function Get-NikkiPreferredValue($Original) {
    if ($null -ne $Original -and ($Original -isnot [string] -or $Original.Length -gt 2000 -or
        $Original -match '[\x00-\x1f]')) { throw 'value' }
    $value = [string]$Original
    $parts = [regex]::Matches($value, '(?i)(?:^|;)\s*GpuPreference\s*=\s*([012])\s*(?=;|$)')
    if ($parts.Count -gt 1 -or [regex]::Matches($value, '(?i)GpuPreference').Count -ne $parts.Count) { throw 'value' }
    if ($parts.Count -eq 0) {
        if ($value.Length -and !$value.EndsWith(';')) { $value += ';' }
        return $value + 'GpuPreference=2;'
    }
    $digit = $parts[0].Groups[1]
    if ($digit.Value -eq '2') { throw 'value' }
    return $value.Remove($digit.Index, 1).Insert($digit.Index, '2')
}
function Get-NikkiPaging {
    $computer = Get-CimInstance -ClassName Win32_ComputerSystem -ErrorAction Stop
    if ($computer.AutomaticManagedPagefile -isnot [bool]) { throw 'paging' }
    $entries = @(Get-CimInstance -ClassName Win32_PageFileSetting -ErrorAction Stop |
        Sort-Object -Property Name | ForEach-Object {
            if ($_.Name -notmatch '^[A-Z]:\\pagefile\.sys$') { throw 'drive' }
            [ordered]@{drive=$_.Name.Substring(0,1); min=[long]$_.InitialSize; max=[long]$_.MaximumSize}
        })
    return [ordered]@{auto=$computer.AutomaticManagedPagefile; entries=$entries}
}
function Invoke-NikkiRepair {
    $req = [Console]::In.ReadToEnd() | ConvertFrom-Json
    $commit = $Mode -eq 'Commit'
    if ($commit -and ($req.approval -isnot [string] -or $req.approval -cne 'one-live-repair' -or $req.undo -isnot [bool])) { throw 'approval' }
    $admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
    $sys = [Environment]::SystemDirectory
    if ($req.action -in @('pagefile_auto', 'dism_repair', 'sfc_repair') -and $commit -and !$admin) { throw 'admin' }
    if ($req.action -isnot [string] -or $req.action -notmatch '^[a-z_]+$') { throw 'action' }
    switch -Exact ($req.action) {
        'installer_check' {
            if ($commit) { throw 'read-only' }
            $file = [string]$req.target.path
            $publisher = [string]$req.target.publisher
            $companies = @{microsoft='Microsoft Corporation'; nvidia='NVIDIA Corporation';
                amd='Advanced Micro Devices, Inc.'; intel='Intel Corporation'}
            if (!$companies.ContainsKey($publisher) -or $file -notmatch '^[a-zA-Z]:\\[^:]+\.exe$') { throw 'package' }
            $signature = Get-AuthenticodeSignature -LiteralPath $file
            if ($signature.Status -ne 'Valid' -or !$signature.SignerCertificate) { throw 'signature' }
            $name = $signature.SignerCertificate.GetNameInfo([Security.Cryptography.X509Certificates.X509NameType]::SimpleName, $false)
            if ($name -ne $companies[$publisher]) { throw 'publisher' }
            $hash = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash
            return @{publisher=$publisher; valid=$true; sha256=$hash}
        }
        'power_plan' {
            $script:powercfg = Join-Path $sys 'powercfg.exe'
            $script:guidPattern = '(?i)[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}'
            $schemes = (& $script:powercfg /list | Out-String)
            if ($LASTEXITCODE -ne 0) { throw 'power' }
            $ids = @([regex]::Matches($schemes, $script:guidPattern) | ForEach-Object { $_.Value.ToLowerInvariant() })
            $old = Get-NikkiPlanId
            Add-Type -AssemblyName System.Windows.Forms
            $ac = [System.Windows.Forms.SystemInformation]::PowerStatus.PowerLineStatus -eq 'Online'
            if (!$commit) { return @{active=$old; plans=$ids; ac=$ac} }
            $dest = [string]$req.after
            if ($old -ne $req.before -or $dest -notin $ids -or $dest -eq $old) { throw 'changed' }
            if ($req.undo -and $old -notin @('381b4222-f694-41f0-9685-ff5bb260df2e','8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c')) { throw 'plan' }
            if (!$req.undo -and (!$ac -or $dest -notin @('381b4222-f694-41f0-9685-ff5bb260df2e','8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c'))) { throw 'plan' }
            & $script:powercfg /setactive $dest | Out-Null
            if ($LASTEXITCODE -ne 0 -or (Get-NikkiPlanId) -ne $dest) { throw 'verify' }
            return @{state='verified'}
        }
        'gpu_preference' {
            $script:gpuKey = 'Software\Microsoft\DirectX\UserGpuPreferences'
            $script:exe = [string]$req.target
            if ($script:exe -notmatch '^[A-Za-z]:\\[^:]*\\X6Game\\Binaries\\Win64\\(?:X6Game|InfinityNikki)(?:-Win64-Shipping)?\.exe$' -or
                !(Test-Path -LiteralPath $script:exe -PathType Leaf)) { throw 'target' }
            $old = Get-NikkiGpuValue
            if (!$commit) { return @{value=$old} }
            if ($old -cne $req.before -or ($null -eq $old) -ne ($null -eq $req.before)) { throw 'changed' }
            $desired = $req.after
            if ($req.undo) {
                if ($old -cne (Get-NikkiPreferredValue $desired)) { throw 'value' }
            } elseif ($desired -cne (Get-NikkiPreferredValue $old)) { throw 'value' }
            if ($null -ne $desired -and ($desired -isnot [string] -or $desired.Length -gt 2048 -or $desired -match '[\x00-\x1f]')) { throw 'value' }
            $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey($script:gpuKey)
            try {
                if ($null -eq $desired) { $key.DeleteValue($script:exe, $true) }
                else { $key.SetValue($script:exe, $desired, [Microsoft.Win32.RegistryValueKind]::String) }
            } finally { $key.Dispose() }
            $actual = Get-NikkiGpuValue
            if ($actual -cne $desired -or ($null -eq $actual) -ne ($null -eq $desired)) { throw 'verify' }
            return @{state='verified'}
        }
        'pagefile_auto' {
            $previous = Get-NikkiPaging
            if (!$commit) { return @{paging=$previous; admin=$admin} }
            if ($previous.auto -ne $req.before.auto -or $req.after -isnot [bool] -or
                $req.after -eq $req.undo -or $req.after -eq $previous.auto) { throw 'changed' }
            $entries = @($req.before.entries)
            if ($previous.entries.Count -ne $entries.Count) { throw 'changed' }
            for ($i=0; $i -lt $entries.Count; $i++) {
                $a = $previous.entries[$i]
                $b = $entries[$i]
                if ($a.drive -ne $b.drive -or $a.min -ne $b.min -or $a.max -ne $b.max) { throw 'changed' }
            }
            $system = Get-CimInstance -ClassName Win32_ComputerSystem
            Set-CimInstance -InputObject $system -Property @{AutomaticManagedPagefile=$req.after} -ErrorAction Stop
            $check = Get-NikkiPaging
            if ($check.auto -ne $req.after) { throw 'verify' }
            if ($req.undo -and (ConvertTo-Json -InputObject $check.entries -Compress) -cne
                (ConvertTo-Json -InputObject $previous.entries -Compress)) { throw 'verify' }
            return @{state='reboot_pending'}
        }
        'dism_repair' {
            if (!$commit) { return @{admin=$admin} }
            if ($req.undo) { throw 'undo' }
            & (Join-Path $sys 'dism.exe') /Online /Cleanup-Image /RestoreHealth /NoRestart | Out-Null
            if ($LASTEXITCODE -eq 3010) { return @{state='reboot_pending'} }
            if ($LASTEXITCODE -ne 0) { return @{state='failed'} }
            $health = Repair-WindowsImage -Online -CheckHealth -NoRestart
            if ($health.RestartNeeded) { return @{state='reboot_pending'} }
            if ([string]$health.ImageHealthState -eq 'Healthy') { return @{state='verified'} }
            return @{state='unverified'}
        }
        'sfc_repair' {
            if (!$commit) { return @{admin=$admin} }
            if ($req.undo) { throw 'undo' }
            $sfc = Join-Path $sys 'sfc.exe'
            & $sfc /scannow | Out-Null
            if ($LASTEXITCODE -eq 3010) { return @{state='reboot_pending'} }
            if ($LASTEXITCODE -ne 0) { return @{state='unverified'} }
            $check = ((& $sfc /verifyonly | Out-String) -replace '[\x00\s]', '')
            $clean = -join ([char[]]@(0x6ca1,0x6709,0x627e,0x5230,0x4efb,0x4f55,0x5b8c,0x6574,0x6027,0x51b2,0x7a81))
            if ($LASTEXITCODE -eq 0 -and ($check -match 'didnotfindanyintegrityviolations' -or $check.Contains($clean))) {
                return @{state='verified'}
            }
            return @{state='unverified'}
        }
        default { throw 'unknown' }
    }
}
try {
    $result = Invoke-NikkiRepair
    $result | ConvertTo-Json -Compress -Depth 6
} catch {
    # No exception messages, local paths, registry contents or Windows logs in the response.
    '{"error":"operation_incomplete"}'
    exit 4
}
