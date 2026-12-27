"""Exercise Windows PowerShell output shapes with synthetic providers only."""
import json
import shutil
import unittest
from unittest.mock import patch

from scripts import collect_monitor as monitor, collect_win_cim as cim
from scripts.network_advice import local_network
from scripts.player_context import stability_history


@unittest.skipUnless(shutil.which("powershell.exe"), "Windows PowerShell only")
class OfflineProviderTests(unittest.TestCase):
    def run_fixture(self, script):
        self.assertNotRegex(script, r"(?i)Get-CimInstance|Get-WinEvent|Net\.Dns|Net\.Sockets")
        result = cim.run_powershell_script(script, timeout=15)
        self.assertTrue(result["ok"], result.get("error"))
        return result

    def test_local_events_include_only_selected_domain_and_wifi_categories(self):
        provider = r"""
function Get-FixtureEvent {
    param($FilterHashtable, $MaxEvents, $ErrorAction)
    $stamp = [datetime]::SpecifyKind([datetime]'2026-12-26T04:30:01', [DateTimeKind]::Utc)
    if ($FilterHashtable.ProviderName -eq 'Microsoft-Windows-WHEA-Logger') { throw 'Unavailable' }
    if ($FilterHashtable.ProviderName -eq 'Microsoft-Windows-MemoryDiagnostics-Results') {
        [pscustomobject]@{Id=1202;Level=2;TimeCreated=$stamp;Message='not-in-output'}
    }
    if ($FilterHashtable.Id -eq 1014) {
        foreach ($site in @('infinitynikki.nuanpaper.com.', 'infinitynikki.infoldgames.com', 'private.invalid')) {
            [pscustomobject]@{TimeCreated=$stamp;Properties=@(@{Value=$site})}
        }
    }
    if ($FilterHashtable.Id -eq 8003) { [pscustomobject]@{TimeCreated=$stamp;Message='my-private-ssid'} }
}
"""
        script = cim._PS_EVENTS_SCRIPT.replace("Get-WinEvent", "Get-FixtureEvent").replace("__CRASH_DAYS__", "7")
        for enabled in (True, False):
            raw = self.run_fixture(provider + script.replace("__INCLUDE_NETWORK__", "$true" if enabled else "$false"))
            self.assertNotRegex(raw["stdout"], "private|not-in-output|nuanpaper|infoldgames")
            data = dict(json.loads(raw["stdout"]), ok=True)
            profile = stability_history(data)
            self.assertEqual(profile["memory"]["status"], "error")
            self.assertIsNone(profile["whea"])
            near = local_network(data, "cn", "2026-12-26T04:30:00Z")["near"]
            self.assertEqual(near, {"dns_cn": 1, "wifi": 1} if enabled else {})
            if not enabled:
                self.assertIsNone(data["network"])

    def test_sensor_table_round_trip_including_unavailable_provider(self):
        provider = r"""
function Get-FixtureSensor {
    param($Namespace, $ClassName, $OperationTimeoutSec)
    if ($Namespace -ne 'root\LibreHardwareMonitor' -or $ClassName -ne 'Sensor') { throw 'Not available' }
    [pscustomobject]@{Identifier='/gpu-nvidia/0/temperature/0';Name='GPU Core';SensorType='Temperature';Value=71.25}
    [pscustomobject]@{Identifier='/gpu-nvidia/0/power/0';Name='GPU Power';SensorType='Power';Value=115}
    [pscustomobject]@{Identifier='/other/0/voltage/0';Name='Ignored';SensorType='Voltage';Value=0.99}
}
"""
        def fake_query(script, timeout):
            self.assertEqual(timeout, 14)
            result = self.run_fixture(provider + script.replace("Get-CimInstance", "Get-FixtureSensor"))
            self.assertNotIn("Ignored", result["stdout"])
            return result

        with patch.object(monitor, "run_powershell_script", side_effect=fake_query):
            found = monitor.collect_sensors("lhm", 2)
            missing = monitor.collect_sensors("ohm", 2)
        self.assertEqual(found["sample_count"], 1)
        self.assertEqual(found["metrics"]["gpu_c"]["avg"], 71.25)
        self.assertEqual(found["metrics"]["gpu_w"]["avg"], 115)
        self.assertNotIn("gpu-nvidia", str(found))
        self.assertEqual(missing["sample_count"], 0)
        self.assertIn("sensor_unavailable", missing["warnings"])
