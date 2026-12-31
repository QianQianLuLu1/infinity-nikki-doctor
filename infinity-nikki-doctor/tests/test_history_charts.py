"""Check the figures and equivalent rows returned for an offline history view."""
import unittest
from xml.etree import ElementTree

from scripts.history_charts import trend_views


def months():
    return [
        dict(month="2025-12", partial=True, entries=2, crashes=1, retests=None),
        dict(month="2026-01", partial=False, entries=0, crashes=None, retests=None),
        dict(month="2026-02", partial=False, entries=3, crashes=2,
             retests=dict(recurred=1, no_recurrence=0, inconclusive=2)),
        dict(month="2026-03", partial=True, entries=1, crashes=None,
             retests=dict(recurred=0, no_recurrence=1, inconclusive=0)),
    ]


def figures(views):
    result = {}
    for view in views:
        if "figure" in view:
            root = ElementTree.fromstring(view["figure"])
            svg = root.find(".//svg")
            result[svg.attrib["data-metric"]] = (svg, view)
    return result


class HistoryChartTests(unittest.TestCase):
    def test_counts_keep_untested_months_separate_from_reported_zeros(self):
        for en in (False, True):
            data = figures(trend_views(dict(months=months(), series=[]), en))
            chart, crashes = data["crashes"]
            self.assertEqual(chart.get("role"), "img")
            self.assertTrue(chart.get("aria-label"))
            self.assertEqual(len(chart.findall(".//*[@class='history-gap']")), 2)
            self.assertEqual(crashes["tables"][0][2], [["2025-12*", 1], ["2026-02", 2]])
            chart, tests = data["retests"]
            self.assertEqual(tests["tables"][0][2], [["2026-02", 1, 0, 2], ["2026-03*", 0, 1, 0]])
            self.assertIn("Recurred" if en else "仍然复现", tests["figure"])
            self.assertIn("partial" if en else "部分", tests["figure"])

    def test_no_history_and_advice_only_have_no_numeric_chart(self):
        for data in ({}, {"months": []}):
            self.assertEqual(list(trend_views(data, False)), [])
        one = dict(month="2026-02", partial=True, entries=1, crashes=None, retests=None)
        views = list(trend_views({"months": [one]}, True))
        self.assertEqual(figures(views), {})
        self.assertIn("comparable", str(views))

    def test_medians_link_only_neighbouring_months_and_distinguish_recorded_zero(self):
        series = dict(metric="sample_fps", source="hwinfo", branch="performance", scenario="photo",
                      version="3.0", basis="test", window="whole", resolution=[1920, 1080], target_fps=60,
                      settings={"sg.ShadowQuality": "2"},
                      device=dict(cpu="I7-11700", gpu="RTX3060", driver_version="32.0.15.7610",
                                  os_build="26100", ram_gb=16),
                      points=[dict(month="2025-12", median=47.25, count=2),
                              dict(month="2026-02", median=0, count=1), dict(month="2026-03", median=56, count=3)])
        for en in (True, False):
            for metric, unit in (("sample_fps", "FPS"), ("display_fps", "FPS"), ("vram_mb", "MB")):
                info = dict(series, metric=metric, source="display" if metric == "display_fps" else "hwinfo")
                svg, view = figures(trend_views(dict(months=months(), series=[info]), en))[metric]
                self.assertEqual(len(svg.findall(".//*[@class='history-line']")), 1)
                self.assertEqual(len(svg.findall(".//*[@class='history-gap']")), 1)
                self.assertEqual(len(svg.findall(".//*[@class='history-point']")), 3)
                _, headers, rows = view["tables"][0]
                self.assertIn(unit, headers[1])
                self.assertEqual(rows, [["2025-12*", "47.25", 2], ["2026-02", "0", 1], ["2026-03*", "56", 3]])
                self.assertIn(f"56 {unit}", view["lead"])
                self.assertIn("2026-03*", view["lead"])
                for text in ("1920", "RTX3060", "32.0.15.7610", "Shadow quality" if en else "阴影质量"):
                    self.assertIn(text, str(view))

    def test_figure_does_not_accept_markup_from_a_label(self):
        data = months()
        data[0]["month"] = '"><script>live</script>'
        for chart in trend_views(dict(months=data), True):
            if "figure" in chart:
                self.assertNotIn("<script>", chart["figure"])
                self.assertNotIn(" id=", chart["figure"])
                ElementTree.fromstring(chart["figure"])

    def test_measured_medians_keep_the_precision_of_the_underlying_readings(self):
        group = dict(metric="vram_mb", source="table", branch="performance", scenario="home",
                     version="3.0", basis="report", resolution=[1920, 1080], target_fps=60, settings={},
                     device=dict(cpu="I7-11700", gpu="RTX3060", driver_version="32.0.15.7610",
                                 os_build="26100", ram_gb=16),
                     points=[dict(month="2026-02", median=10752.1285, count=2),
                             dict(month="2026-03", median=524287.5, count=2)])
        chart, view = figures(trend_views(dict(months=months(), series=[group]), False))["vram_mb"]
        self.assertEqual(view["tables"][0][2], [["2026-02", "10752.1285", 2], ["2026-03*", "524287.5", 2]])
        self.assertIn("524287.5 MB", view["lead"])
        self.assertTrue(any("10752.1285 MB" in title.text for title in chart.iter("title")))
