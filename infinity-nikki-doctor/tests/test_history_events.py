"""Time and evidence boundaries for in-memory health history summaries."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import unittest

from scripts.history_events import history_events, recurrence_notes, retest_events


NOW = datetime(2026, 12, 30, 12, tzinfo=timezone.utc)
DAY = timedelta(days=1)
SECOND = timedelta(seconds=1)
RANGE = dict(since=NOW - 60 * DAY, now=NOW)


def incident(at, *, branch="crash_in_play", scenario="home", **fields):
    return {"kind": "diagnosis", "branch": branch, "diagnosed_at": NOW.isoformat(),
            "incident_at": at.isoformat() if isinstance(at, datetime) else at,
            "test": {"scenario": scenario}, **fields}


def retest(at, outcome="no_recurrence", *, minutes=10, kind="feedback", **fields):
    row = incident(None, kind=kind, **fields)
    row["test"].update(test_at=at.isoformat() if at else None, minutes=minutes, outcome=outcome)
    return row


class HistoryEventTests(unittest.TestCase):
    def test_only_supported_timed_diagnoses_are_counted(self):
        rows = [incident(NOW, branch=branch) for branch in (
            "crash_scene", "crash_rt", "crash_on_exit", "performance", "disconnect", "high_latency",
            "login_fail", "loading_stall", "app_hang", "launch_fail", "update_fail", "gpu_timeout", "unknown")]
        events = history_events(rows, **RANGE)
        self.assertCountEqual([e["type"] for e in events],
                              ["crash", "performance", "disconnect", "high_latency", "login_fail"])
        for invalid in (incident(NOW, kind="feedback"), incident(NOW, kind="repair"),
                        incident(NOW, system_stop=True), incident(None), incident("invalid"),
                        incident("2026-12-30T12:00:00"), incident(RANGE["since"] - SECOND),
                        incident(NOW, diagnosed_at=(NOW - SECOND).isoformat()),
                        incident(NOW, diagnosed_at=(NOW + SECOND).isoformat())):
            self.assertEqual(history_events([invalid], **RANGE), [])

    def test_same_instant_different_zones_and_conflicting_scenes(self):
        first = RANGE["since"]
        rows = [incident(NOW), incident(first, scenario="unknown"),
                incident(first.astimezone(timezone(timedelta(hours=8))), branch="crash_rt"),
                incident("2026-12-30T04:00:00-08:00", scenario="photo"),
                incident(NOW), incident(NOW - SECOND, scenario="PrivateLocation", extra="private")]
        saved = deepcopy(rows)
        expected = [dict(type="crash", at=first.isoformat(), scenario="home"),
                    dict(type="crash", at=(NOW - SECOND).isoformat(), scenario="unknown"),
                    dict(type="crash", at=NOW.isoformat(), scenario="unknown")]
        self.assertEqual(history_events(rows, **RANGE), expected)
        self.assertEqual(history_events(reversed(rows), **RANGE), expected)
        self.assertEqual(rows, saved)

    def test_notes_respect_window_group_and_sample_dates(self):
        rows = [incident(NOW - n * DAY) for n in (31, 30, 29, 15, 2, 2)]
        rows += [incident(NOW - 30 * DAY - SECOND), incident(NOW, scenario="photo"),
                 incident(NOW, branch="performance")]
        events = history_events(rows, **RANGE)
        notes = recurrence_notes(events, **RANGE)
        self.assertEqual(notes, [dict(type="crash", count=5, days=30, scenario="home", scene_count=4,
                                      dates=[(NOW - n * DAY).isoformat() for n in (0, 2, 15)])])
        self.assertEqual(recurrence_notes(events, since=NOW - DAY, now=NOW), [])
        short, = recurrence_notes(events, since=NOW - 2 * DAY, now=NOW)
        self.assertEqual((short["days"], short["count"], short["scenario"], short["scene_count"]),
                         (2, 2, "unknown", 0))

    def test_only_a_new_latest_incident_can_trigger_an_automatic_note(self):
        rows = [incident(NOW - n * DAY, branch="disconnect") for n in (1, 2)]
        rows.append(incident(NOW - 2 * DAY, scenario="unknown"))
        events = history_events(rows, **RANGE)
        saved = deepcopy(events)
        for current in (incident(NOW - DAY, branch="disconnect"), incident(NOW - 3 * DAY),
                        incident(NOW, kind="feedback"), incident(NOW, system_stop=True),
                        incident(NOW, branch="app_hang"), incident(None), incident(NOW, branch="performance")):
            self.assertEqual(recurrence_notes(events, current=current, **RANGE), [])
        note, = recurrence_notes(events, current=incident(NOW, branch="crash_scene"), **RANGE)
        self.assertEqual((note["type"], note["count"], note["scene_count"]), ("crash", 2, 0))
        self.assertEqual(events, saved)

    def test_unfinished_untimed_and_unreported_retests_are_excluded(self):
        start = NOW - DAY
        cases = [retest(None), retest(NOW + SECOND), retest(start, "not_tested"), retest(start, kind="quality"),
                 retest(start, system_stop=True), retest(start, diagnosed_at=(start + SECOND).isoformat()),
                 retest(RANGE["since"] - SECOND), retest(start, diagnosed_at=(NOW + DAY).isoformat())]
        self.assertEqual(retest_events(cases, **RANGE), [])
        completed = [retest(start, minutes=None), retest(NOW - timedelta(minutes=10), "inconclusive")]
        self.assertEqual([r["outcome"] for r in retest_events(completed, **RANGE)],
                         ["no_recurrence", "inconclusive"])

    def test_same_test_counts_once_and_conflicting_results_are_unclear(self):
        start = NOW - DAY
        earlier = start - DAY
        rows = [retest(start), retest(start.astimezone(timezone(timedelta(hours=8))), "recurred", kind="diagnosis"),
                retest(earlier, "recurred"), retest(earlier, "recurred", kind="diagnosis")]
        expected = [dict(at=earlier.isoformat(), outcome="recurred"), dict(at=start.isoformat(), outcome="inconclusive")]
        self.assertEqual(retest_events(rows, **RANGE), expected)
        self.assertEqual(retest_events(reversed(rows), **RANGE), expected)

    def test_only_matching_incidents_inside_the_completed_test_contradict_a_report(self):
        start = NOW - DAY
        end = start + timedelta(minutes=10)
        for when in (start, end):
            rows = [retest(start), incident(when, branch="crash_rt")]
            events = history_events(rows, **RANGE)
            tests = retest_events(rows, events=events, **RANGE)
            self.assertEqual(tests[0]["outcome"], "inconclusive")
            self.assertEqual(tests, retest_events(iter(rows), **RANGE))
        for event in (incident(start - SECOND), incident(end + SECOND), incident(start, branch="high_latency"),
                      incident(start, branch="app_hang")):
            self.assertEqual(retest_events([event, retest(start)], **RANGE)[0]["outcome"], "no_recurrence")


if __name__ == "__main__":
    unittest.main()
