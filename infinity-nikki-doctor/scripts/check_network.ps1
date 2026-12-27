# One opt-in reachability check. No URLs, custom ports, HTTP, credentials or payload.
[CmdletBinding()]
param(
    [ValidateSet('cn', 'global')][string]$Region,
    [switch]$Approve
)
$ErrorActionPreference = 'Stop'
if (-not $Approve -or $Region -cnotin @('cn', 'global')) { exit 2 }

function Test-WebsitePublicAddress([System.Net.IPAddress]$Address) {
    if ($Address.IsIPv4MappedToIPv6) { $Address = $Address.MapToIPv4() }
    $b = $Address.GetAddressBytes()
    if ($b.Length -eq 4) {
        if ($b[0] -in @(0,10,127) -or $b[0] -ge 224) { return $false }
        if ($b[0] -eq 100 -and $b[1] -ge 64 -and $b[1] -le 127) { return $false }
        if ($b[0] -eq 169 -and $b[1] -eq 254) { return $false }
        if ($b[0] -eq 172 -and $b[1] -ge 16 -and $b[1] -le 31) { return $false }
        if ($b[0] -eq 192 -and ($b[1] -eq 168 -or ($b[1] -eq 0 -and $b[2] -in @(0,2)) -or
            ($b[1] -eq 88 -and $b[2] -eq 99))) { return $false }
        if ($b[0] -eq 198 -and ($b[1] -in @(18,19) -or ($b[1] -eq 51 -and $b[2] -eq 100))) { return $false }
        if ($b[0] -eq 203 -and $b[1] -eq 0 -and $b[2] -eq 113) { return $false }
        return $true
    }
    # Accept native global unicast. Exclude special, documentation and transition prefixes.
    if ($b[0] -lt 32 -or $b[0] -gt 63 -or $Address.ScopeId -ne 0) { return $false }
    if ($b[0] -eq 32 -and $b[1] -eq 2) { return $false }
    if ($b[0] -eq 32 -and $b[1] -eq 1 -and ($b[2] -lt 2 -or ($b[2] -eq 13 -and $b[3] -eq 184))) { return $false }
    if ($b[0] -eq 63 -and $b[1] -eq 255 -and $b[2] -lt 16) { return $false }
    return $true
}

$site = if ($Region -ceq 'cn') { 'infinitynikki.nuanpaper.com' } else { 'infinitynikki.infoldgames.com' }
$outcome = [ordered]@{region=$Region; dns='failed'; tcp='skipped'; elapsed_ms=$null}
$client = $null
try {
    $lookup = [Net.Dns]::GetHostAddressesAsync($site + '.')
    if (-not $lookup.Wait(4000)) { $outcome.dns = 'timeout' }
    elseif ($lookup.Result.Length -gt 0) {
        $outcome.dns = 'blocked'
        $safe = $true
        foreach ($address in $lookup.Result) {
            if (-not (Test-WebsitePublicAddress $address)) { $safe = $false; break }
        }
        if ($safe) {
            $outcome.dns = 'ok'
            $outcome.tcp = 'failed'
            $ip = $lookup.Result[0]
            $client = [Net.Sockets.TcpClient]::new($ip.AddressFamily)
            $timer = [Diagnostics.Stopwatch]::StartNew()
            # Connect once to the checked address without a second resolution.
            if ($client.ConnectAsync($ip, 443).Wait(4000)) {
                $outcome.elapsed_ms = $timer.ElapsedMilliseconds
                $outcome.tcp = 'ok'
            } else { $outcome.tcp = 'timeout' }
        }
    }
} catch {
    # Retain the failed stage only. Exceptions can include addresses.
} finally {
    if ($null -ne $client) { $client.Dispose() }
}
ConvertTo-Json -InputObject $outcome -Compress
