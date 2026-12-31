"""Monthly summaries from synthetic diagnosis entries only."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import unittest

from scripts.history_performance import performance_series


PERIOD = dict(since=datetime(2026, 9, 1, tzinfo=timezone.utc), now=datetime(2026, 12, 29, tzinfo=timezone.utc))


def measurement(month, day=10, fps=60):
    at = datetime(2026, month, day, 12, tzinfo=timezone.utc)
    return dict(kind="diagnosis", branch="performance", system_stop=False,
                diagnosed_at=(at + timedelta(hours=2)).isoformat(), incident_at=at.isoformat(),
                test=dict(scenario="home", game_version="3.0", test_at=None),
                device=dict(cpu="RYZEN5-5600", gpu="RTX3060", driver_version="32.0.15.7602",
                            ram_gb=16, os_build="26100"),
                settings={"sg.ShadowQuality": "1"},
                performance=dict(sample_fps=fps, resolution=[1920, 1080], target_fps=60),
                readings=[dict(source="table", values=dict(fps=fps))])


class PerformanceHistoryTests(unittest.TestCase):
    def test_monthly_median_deduplicates_incidents_and_preserves_gaps(self):
        early = measurement(9, fps=59)
        repeated = dict(early, diagnosed_at="2026-11-25T16:00:00Z", incident_at="2026-09-10T20:00:00+08:00")
        rows = [measurement(11, fps=0), early, repeated, measurement(9, 11, fps=40)]
        saved = deepcopy(rows)
        series, = performance_series(rows, **PERIOD)
        self.assertEqual(series["points"], [dict(month="2026-09", median=49.5, count=2),
                                            dict(month="2026-11", median=0, count=1)])
        self.assertEqual((series["basis"], series["window"], series["source"]), ("incident", "before", "table"))
        self.assertEqual(performance_series(reversed(rows), **PERIOD), [series])
        self.assertEqual(rows, saved)

    def test_incomplete_or_different_conditions_do_not_form_a_series(self):
        base = measurement(9)
        for section, name, value in (
                ("test", "scenario", "unknown"), ("test", "scenario", "world"), ("test", "same_scene", False),
                ("test", "game_version", None), ("test", "game_version", "3.1"),
                ("device", "driver_version", "34.0.0.1"), ("device", "cpu", None),
                ("device", "gpu", "RTX4070"), ("device", "os_build", "22000"),
                ("performance", "target_fps", None), ("performance", "target_fps", 90),
                ("performance", "resolution", [2560, 1440]), ("settings", "sg.ShadowQuality", "2")):
            other = measurement(12)
            other[section][name] = value
            with self.subTest(field=name, value=value):
                self.assertEqual(performance_series([base, other], **PERIOD), [])
                if value in (None, "unknown"):
                    invalid = deepcopy(base)
                    invalid[section][name] = value
                    self.assertEqual(performance_series([invalid, other], **PERIOD), [])

    def test_distinct_metrics_and_sources_require_unambiguous_matching_values(self):
        rows = [measurement(10), measurement(12)]
        for row in rows:
            row["performance"].update(display_fps=49.9, vram_mb=6300)
            row["readings"].append(dict(source="hwinfo", values=dict(vram_mb=6300)))
        series = performance_series(rows, **PERIOD)
        self.assertCountEqual([(s["metric"], s["source"]) for s in series],
                              [("sample_fps", "table"), ("display_fps", "display"), ("vram_mb", "hwinfo")])
        for readings in ([], [dict(source="table", values=dict(fps=59))],
                         [dict(source="game", values=dict(fps=60))], 2 * rows[0]["readings"]):
            altered = dict(rows[1], readings=readings)
            self.assertEqual([s["metric"] for s in performance_series([rows[0], altered], **PERIOD)], ["display_fps"])
        # Re-importing different FPS for the same incident leaves its other metrics intact.
        dispute = measurement(10, fps=37)
        self.assertCountEqual([s["metric"] for s in performance_series(rows + [dispute], **PERIOD)],
                              ["display_fps", "vram_mb"])

    def test_only_diagnoses_with_ordered_times_in_range_are_used(self):
        base, other = measurement(9), measurement(10)
        for update in (dict(kind="quality"), dict(kind="feedback"), dict(kind="trial"), dict(system_stop=True),
                       dict(incident_at="2026-08-20T00:00:00Z"), dict(diagnosed_at="2026-09-10T00:00:00Z"),
                       dict(diagnosed_at="2026-12-30T00:00:00Z"), dict(incident_at="undated"),
                       dict(test=dict(other["test"], test_at="2026-10-10T12:30:00Z", minutes=5)),
                       dict(test=dict(other["test"], test_at="2026-10-10T09:30:00Z", minutes=5))):
            with self.subTest(update=update):
                self.assertEqual(performance_series([base, dict(other, **update)], **PERIOD), [])
        for branch in ("loading_stall", "app_hang", "update_fail"):
            self.assertFalse(performance_series([dict(e, branch=branch) for e in (base, other)], **PERIOD))

    def test_full_recordings_use_separate_retest_and_report_months(self):
        rows = [measurement(9), measurement(10)]
        reports = [dict(row, incident_at=None) for row in rows]
        tests = [dict(row, incident_at=None, test=dict(row["test"], test_at=row["incident_at"], minutes=10),
                      diagnosed_at="2026-11-23T00:00:00Z") for row in rows]
        groups = performance_series(rows + tests + reports, **PERIOD)
        self.assertCountEqual([(g["window"], g["basis"]) for g in groups],
                              [("before", "incident"), ("whole", "test"), ("whole", "report")])
        for g in groups:
            self.assertEqual([p["month"] for p in g["points"]], ["2026-09", "2026-10"])
        tests[0]["diagnosed_at"] = tests[0]["test"]["test_at"]
        self.assertEqual(performance_series(tests, **PERIOD), [])

    def test_month_labels_follow_local_time_at_midnight(self):
        midnight = datetime(2026, 11, 1).astimezone()
        before = (midnight - timedelta(seconds=1)).astimezone(timezone.utc)
        after = midnight.astimezone(timezone.utc)
        rows = [dict(measurement(11), incident_at=at.isoformat()) for at in (before, after)]
        group, = performance_series(rows, **PERIOD)
        self.assertEqual([p["month"] for p in group["points"]], ["2026-10", "2026-11"])
