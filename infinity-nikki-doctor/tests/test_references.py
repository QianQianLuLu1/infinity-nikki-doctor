"""Evidence lanes, provenance, freshness and offline fallback."""
from pathlib import Path
import json
import unittest

if __package__:
    from .html_checks import link_errors
    from .test_v07_delivery import run_cli
else:
    from html_checks import link_errors
    from test_v07_delivery import run_cli

from scripts.parse_official_snapshot import build_official_verification

CHECKED = "2026-12-28T12:00:00Z"
SOURCE = {"kind": "vendor", "title": "Driver release notes", "url": "https://www.nvidia.com/en-us/drivers/release",
          "published_at": "2026-12-21", "retrieved_at": "2026-12-25T18:00:00+08:00", "content_access": "full_text",
          "topic": "graphics", "game_version": "3.0", "driver_version": "32.0.15.1234"}


def fixture():
    return json.loads(Path(__file__).with_name("official_snapshot_verified.json").read_text(encoding="utf-8"))


class ReferenceTests(unittest.TestCase):
    def test_discussion_pages_on_vendor_domains_are_not_release_notes(self):
        from scripts.parse_references import review_references
        urls = (
            "https://www.nvidia.com/en-us/geforce/forums/example",
            "https://forums.developer.nvidia.com/t/example",
            "https://community.amd.com/t5/example",
            "https://community.intel.com/t5/example",
            "https://learn.microsoft.com/en-us/Answers/questions/1/example",
            "https://dev.epicgames.com/community/test",
        )
        data = dict(fixture(), reference_sources=[dict(SOURCE, url=url) for url in urls] + [SOURCE])
        official = build_official_verification(data, generated_at=CHECKED)
        review = review_references(data, official, branch="performance")
        self.assertEqual([row["url"] for row in review["sources"]], [SOURCE["url"]])

    def test_legacy_entries_count_toward_the_raw_snapshot_limit(self):
        from scripts.parse_references import review_references
        legacy = dict(SOURCE, kind="community")
        for count, expected in ((23, 1), (24, 0)):
            data = dict(fixture(), reference_sources=[legacy] * count + [SOURCE])
            official = build_official_verification(data, generated_at=CHECKED)
            review = review_references(data, official, branch="performance")
            self.assertEqual(len(review["sources"]), expected)

    def test_release_sources_tiers_and_statuses_remain_traceable(self):
        from scripts.parse_official_snapshot import is_official_https_url, extract_https_host
        assets = Path(__file__).resolve().parents[1] / "assets"
        def asset(name):
            return json.loads((assets / name).read_text(encoding="utf-8"))
        tiers = asset("tier_map.json")
        links = asset("official_links.json")
        issues = asset("official_known_issues.json")["items"]
        self.assertTrue(issues)
        self.assertTrue(is_official_https_url(tiers["baseline_source_url"]))
        self.assertEqual(links["game_tier_spec_" + tiers["baseline_applicable_version"].replace(".", "_")]["url"],
                         tiers["baseline_source_url"])
        self.assertEqual([item["key"] for item in tiers["tiers"]], ["balanced", "refined", "ultra"])
        self.assertLessEqual(tiers["baseline_published_at"], tiers["baseline_reviewed_on"])
        self.assertEqual(len(issues), len({issue["issue_id"] for issue in issues}))
        for issue in issues:
            url = links[issue["source_link_key"]]["url"]
            self.assertIsNotNone(extract_https_host(url))
            if issue["status"] == "fixed_in_version_notes":
                self.assertTrue(is_official_https_url(url))
                self.assertTrue(issue["fixed_in_version"])
            else:
                self.assertEqual(issue["status"], "acknowledged_in_statement")
                self.assertIsNone(issue.get("fixed_in_version"))

    def test_current_player_version_overrides_an_old_snapshot_and_retrieval_needs_a_zone(self):
        import tempfile
        record = dict(fixture(), reference_sources=[dict(SOURCE, retrieved_at="2026-12-25T15:00:01")])
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "official.json"
            file.write_text(json.dumps(record))
            rc, raw = run_cli("--official-snapshot", str(file), "--symptom", "performance", "--game-version", "3.1.5")
            self.assertEqual(rc, 0)
            report = json.loads(raw)
            self.assertFalse(report["official_verification"]["verified"])
            self.assertTrue(report["reference_review"]["version_mismatch"])
            self.assertEqual(report["reference_review"]["sources"], [])

    def test_supplemental_sources_cannot_promote_claims(self):
        from scripts.parse_references import review_references
        data = fixture()
        data["reference_sources"] = [
            SOURCE, dict(SOURCE, kind="community", url="https://www.bilibili.com/read/cv123", title="Overlay",
                         topic="overlay", content_access="snippet_only"),
            dict(SOURCE, kind="community", url="https://www.nvidia.com/en-us/legacy"),
            dict(SOURCE, url="https://learn.microsoft.com/en-us/windows/", content_access="snippet_only"),
            dict(SOURCE, url="https://www.nvidia.com.evil.org/release"), dict(SOURCE, url="https://trusted@www.amd.com/"),
            dict(SOURCE, published_at="2030-01-01", url="https://www.amd.com/en/"),
            dict(SOURCE, kind="vendor", url="https://reddit.com/r/game"),
            dict(SOURCE, url="https://www.nvidia.com/release?token=private")]
        official = build_official_verification(data, generated_at=CHECKED)
        self.assertTrue(official["verified"])
        review = review_references(data, official, branch="performance", game_version="3.0",
                                   adapter={"name":"NVIDIA RTX", "vendor":"NVIDIA", "driver_version": "32.0.15.1234"})
        self.assertEqual(len(review["sources"]), 2)
        vendor, snippet = review["sources"]
        self.assertEqual(vendor["state"], "matched")
        self.assertEqual(snippet["state"], "snippet")
        self.assertEqual(snippet["publisher"], "Microsoft")
        self.assertTrue(all(row["kind"] == "vendor" for row in review["sources"]))
        self.assertNotIn("private", str(review))
        self.assertNotIn("evil.org", str(review))
        self.assertFalse(any("nvidia" in x["url"] for x in official["sources"]))
        stale = build_official_verification(data, generated_at="2027-03-01T00:00:00Z")
        self.assertEqual(stale["mode"], "web_snapshot_partial")
        self.assertFalse(stale["verified"])

    def test_offline_refresh_and_version_conflicts(self):
        from scripts.parse_references import review_references
        from scripts.collect_tier_map import load_tier_map
        baseline = build_official_verification(None, load_tier_map(), generated_at=CHECKED)
        offline = review_references({"verification_status": "offline", "reference_sources": [SOURCE]},
                                    baseline, branch="performance", game_version="3.2")
        self.assertFalse(offline["baseline_review_due"])
        self.assertEqual(offline["baseline_reviewed_on"], "2026-12-28")
        self.assertIsNone(baseline["retrieved_at"])
        later = build_official_verification(None, load_tier_map(), generated_at="2027-02-01T12:00:00Z")
        self.assertTrue(review_references(None, later, branch="performance")["baseline_review_due"])
        self.assertTrue(offline["version_mismatch"])
        self.assertEqual(offline["sources"], [])
        sources = dict(fixture(), reference_sources=[SOURCE])
        official = build_official_verification(sources, generated_at=CHECKED)
        mismatch = review_references(sources, official, branch="performance", game_version="3.0",
                                      adapter={"driver_version":"1.2.3.4", "vendor":"AMD"})
        self.assertEqual(mismatch["sources"][0]["state"], "conflict")
        self.assertEqual(review_references(sources, official, branch="update_fail")["sources"], [])

    def test_old_snapshots_and_reports_only_show_vendor_references(self):
        from scripts.report_html_report import render_html_report
        from scripts.report_markdown_report import render_markdown_report
        data = fixture()
        legacy = dict(SOURCE, kind="community", title="Legacy workaround",
                      url="https://www.reddit.com/r/InfinityNikki/", topic="overlay", driver_version=None)
        data["reference_sources"] = [legacy, SOURCE]
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "reference.json"
            file.write_text(json.dumps(data))
            rc, raw = run_cli("--official-snapshot", str(file), "--symptom", "performance")
            self.assertEqual(rc, 0)
            report = json.loads(raw)
            self.assertNotIn(legacy["title"], raw)
            self.assertNotIn(legacy["url"], raw)
            self.assertEqual([s["url"] for s in report["reference_review"]["sources"]], [SOURCE["url"]])
            # A pre-upgrade normalized report may already carry this source.
            report["reference_review"]["sources"].append(dict(legacy, state="matched", publisher="www.reddit.com"))
            for lang, label in (("zh-CN", "厂商资料"), ("en", "Vendor source")):
                page = render_html_report(report, lang=lang)
                self.assertEqual(page.count(SOURCE["url"]), 2)  # One per display mode.
                self.assertEqual(link_errors(page), [])
                markdown = render_markdown_report(report, lang=lang)
                self.assertNotIn('href="https', markdown)
                for value in (page, markdown):
                    self.assertIn(label, value)
                    self.assertIn(SOURCE["url"], value)
                    self.assertNotIn(legacy["url"], value)
                    self.assertNotIn(legacy["title"], value)
            self.assertNotIn("Driver release notes", str(report["repair_plan"]))
