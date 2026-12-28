"""Execute the PowerShell decision logic with every native operation replaced in memory."""
import json
import os
from pathlib import Path
import re
import subprocess
import unittest

from scripts.repair_local import BALANCED, SAVER, get_powershell_path


_MOCKS = r"""
function Get-NikkiGpuValue { return $script:preference }
function New-MockKey {
    $key = New-Object PSObject
    $key | Add-Member ScriptMethod SetValue { param($n,$v,$kind) $script:preference = $v }
    $key | Add-Member ScriptMethod DeleteValue { param($n,$flag) $script:preference = $null }
    $key | Add-Member ScriptMethod Dispose {}
    return $key
}
function Invoke-MockPower {
    $global:LASTEXITCODE = 0
    switch ($args[0]) {
        '/list' { return $item.plans }
        '/getactivescheme' { return ('Power scheme GUID: ' + $script:active + ' (Test)') }
        '/setactive' { $script:active = $args[1] }
        default { throw 'Unexpected power argument' }
    }
}
function Get-MockComputer {
    param($ClassName)
    if ($ClassName -eq 'Win32_ComputerSystem') { return @{AutomaticManagedPagefile=$script:auto} }
    if ($ClassName -eq 'Win32_PageFileSetting') { return $item.entries }
    throw 'Unknown class'
}
function Set-MockComputer {
    param($InputObject,$Property)
    $script:auto = $Property.AutomaticManagedPagefile
}
function Invoke-MockDism { $global:LASTEXITCODE = $item.code }
function Get-MockHealth { return @{RestartNeeded=$false; ImageHealthState=$item.health} }
function Invoke-MockSfc { $global:LASTEXITCODE = $item.code; return $item.output }
function Get-MockSignature {
    $cert = New-Object PSObject
    $cert | Add-Member ScriptMethod GetNameInfo { return $item.publisher }
    return @{Status=$item.status; SignerCertificate=$cert}
}
function Get-MockHash { return @{Hash=('a' * 64)} }
foreach ($item in ([Console]::In.ReadToEnd() | ConvertFrom-Json)) {
    $script:active = $item.active
    $script:preference = $item.preference
    $script:auto = $item.auto
    $Mode = $item.mode
    try { $answer = Invoke-NikkiRepair }
    catch { $answer = @{error=$_.Exception.Message} }
    $answer | ConvertTo-Json -Compress -Depth 7
}
"""


@unittest.skipUnless(os.name == "nt", "Windows PowerShell needed")
class WindowsDecisions(unittest.TestCase):
    def test_powershell_mock_matrix(self):
        source = (Path(__file__).resolve().parents[1]/"scripts/repair_windows.ps1").read_text("ascii")
        code = source.split("\ntry {\n    $result = Invoke-NikkiRepair")[0]
        code = re.sub(r"function Get-NikkiGpuValue .+?(?=function Get-NikkiPreferredValue)", "", code, flags=re.S)
        code = re.sub(r"    \$admin = .*?(?=    \$sys =)", "    $admin = $item.admin\n", code, flags=re.S)
        code = re.sub(r"            Add-Type .*?(?=            if \(!\$commit\))", "            $ac = $item.ac\n", code, flags=re.S)
        for original, replacement in (
            ("[Console]::In.ReadToEnd() | ConvertFrom-Json", "$item.request"),
            ("& $script:powercfg", "Invoke-MockPower"),
            ("Get-CimInstance", "Get-MockComputer"), ("Set-CimInstance", "Set-MockComputer"),
            ("& (Join-Path $sys 'dism.exe')", "Invoke-MockDism"),
            ("Repair-WindowsImage", "Get-MockHealth"), ("& $sfc", "Invoke-MockSfc"),
            ("[Microsoft.Win32.Registry]::CurrentUser.CreateSubKey($script:gpuKey)", "New-MockKey"),
            ("Test-Path -LiteralPath $script:exe -PathType Leaf", "$true"),
            ("Get-AuthenticodeSignature", "Get-MockSignature"), ("Get-FileHash", "Get-MockHash")):
            self.assertIn(original, code)
            code = code.replace(original, replacement)
        for forbidden in ("&", "CimInstance", "Repair-WindowsImage", "CurrentUser", "Add-Type", "Get-AuthenticodeSignature",
                          "Get-FileHash", "Start-Process", "Invoke-Expression", "WindowsPrincipal", "Test-Path"):
            self.assertNotIn(forbidden.lower(), code.lower())
        cases, expected = [], []
        def add(action, result, before=None, after=None, target=None, undo=False, mode="Commit", **state):
            request = dict(action=action, before=before, after=after, target=target, undo=undo, approval="one-live-repair")
            cases.append(dict(request=request, mode=mode, **state))
            expected.append(result)
        mains = dict(active=SAVER, plans=[SAVER,BALANCED], ac=True)
        add("power_plan", "verified", SAVER, BALANCED, **mains)
        add("power_plan", "plan", SAVER, BALANCED, **dict(mains, ac=False))
        add("power_plan", "changed", BALANCED, SAVER, **mains)
        add("power_plan", "verified", BALANCED, SAVER, undo=True, **dict(mains, active=BALANCED, ac=False))
        exe = r"D:\Games\X6Game\Binaries\Win64\X6Game-Win64-Shipping.exe"
        add("gpu_preference", "verified", None, "GpuPreference=2;", exe)
        add("gpu_preference", "verified", "GpuPreference=2;", None, exe, True, preference="GpuPreference=2;")
        old = "Other=0; GpuPreference = 1;More=3;"
        add("gpu_preference", "verified", old, old.replace("= 1", "= 2"), exe, preference=old)
        add("gpu_preference", "value", old, "GpuPreference=2;", exe, preference=old)
        add("gpu_preference", "changed", None, "GpuPreference=2;", exe, preference=old)
        add("gpu_preference", "target", None, "GpuPreference=2;", r"D:\Games\other.exe")
        entry = dict(Name=r"C:\pagefile.sys", InitialSize=512, MaximumSize=1024)
        paging = {"auto":False,"entries":[{"drive":"C","min":512,"max":1024}]}
        add("pagefile_auto", "reboot_pending", paging, True, admin=True, auto=False, entries=[entry])
        add("pagefile_auto", "reboot_pending", dict(paging, auto=True), False, undo=True, admin=True, auto=True, entries=[entry])
        add("pagefile_auto", "changed", paging, True, admin=True, auto=False, entries=[])
        add("pagefile_auto", "admin", paging, True, admin=False)
        add("dism_repair", "admin", admin=False)
        add("dism_repair", "verified", admin=True, code=0, health="Healthy")
        add("dism_repair", "failed", admin=True, code=1)
        add("dism_repair", "reboot_pending", admin=True, code=3010)
        add("sfc_repair", "unverified", admin=True, code=0, output="unknown")
        add("sfc_repair", "verified", admin=True, code=0,
            output="Windows Resource Protection did not find any integrity violations.")
        add("sfc_repair", "verified", admin=True, code=0, output="Windows 资源保护没有找到任何完整性冲突。")
        package = dict(path=r"D:\Downloads\test.exe", publisher="microsoft")
        add("installer_check", True, mode="Inspect", target=package, publisher="Microsoft Corporation",status="Valid")
        add("installer_check", "publisher", mode="Inspect", target=package, publisher="Unknown", status="Valid")
        add("installer_check", "signature", mode="Inspect", target=package, publisher="Microsoft Corporation", status="NotSigned")
        add("installer_check", "read-only", target=package)
        proc = subprocess.run([get_powershell_path(), "-NoProfile", "-NonInteractive", "-Command", code+_MOCKS],
                              input=json.dumps(cases,ensure_ascii=True).encode("ascii"), capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr[:480])
        results = [json.loads(s) for s in proc.stdout.decode("utf-8-sig").splitlines() if s.strip()]
        self.assertEqual(len(results), len(cases))
        for i, (answer, wanted) in enumerate(zip(results,expected)):
            with self.subTest(case=i, action=cases[i]["request"]["action"]):
                self.assertEqual(answer.get("state", answer.get("error", answer.get("valid"))), wanted)
