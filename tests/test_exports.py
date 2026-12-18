import csv
import io
import unittest

from utils.exports import (
    build_executive_report_html,
    build_google_ads_editor_csv,
    build_instagram_calendar_csv,
    safe_export_slug,
)


class ClientExportPackTests(unittest.TestCase):
    def setUp(self):
        self.business = {
            "name": "Apex Growth Co",
            "product": "AI marketing automation for founders",
            "audience": "Small business owners in the US & UK",
            "goal": "Generate Leads",
            "monthly_budget": 2000.0,
            "currency": "USD",
            "landing_url": "https://apexgrowth.example.com",
        }
        self.result = {
            "strategy": {
                "strategy_name": "Zero-Waste Search Launch",
                "positioning": "Autonomous marketing behind hard spend caps.",
                "target_persona": "SaaS founders",
                "offer": "Free 7-day strategy audit",
                "tone": "Direct",
                "primary_channel": "Google Search + Instagram",
                "google_ads_monthly_budget": 1200.0,
                "instagram_monthly_budget": 800.0,
                "core_steps": ["Launch PAUSED Search campaign", "Publish 3 Reels/week"],
            },
            "research": {
                "high_intent_keywords": [
                    {"keyword": "ai marketing manager", "match_type": "Exact"},
                    {"keyword": "ai marketing manager", "match_type": "Exact"},
                    {"keyword": "=HYPERLINK(\"http://evil\",\"bad\")", "match_type": "Phrase"},
                ],
                "negative_keywords": ["free course", "Free Course", "internship"],
                "target_locations": ["United States", "United Kingdom"],
            },
            "content": {
                "google_ads_headlines": ["AI Marketing Manager", "Hard Spend Caps Included", "Start Free Today"],
                "google_ads_descriptions": [
                    "Launch PAUSED Google Ads and 7-day Instagram calendars in 60 seconds.",
                    "Zero auto-spend risk with daily limits and 1-click Emergency Stop.",
                ],
                "instagram_posts": [
                    {
                        "format": "Reel",
                        "visual_idea": "60-second workflow demo",
                        "caption": "+Stop wasting ad spend on broad keywords.",
                        "hashtags": ["#AIMarketing", "#GoogleAds"],
                    }
                ],
            },
        }

    def test_google_ads_editor_csv_is_always_paused_deduplicated_and_formula_safe(self):
        raw = build_google_ads_editor_csv(self.business, self.result, final_url="https://apexgrowth.example.com")
        self.assertTrue(raw.startswith("\ufeff"))
        rows = list(csv.DictReader(io.StringIO(raw.lstrip("\ufeff"))))

        # Row 0: campaign row must always be Paused
        self.assertEqual(rows[0]["Campaign Status"], "Paused")
        self.assertEqual(rows[0]["Campaign Type"], "Search")
        self.assertEqual(rows[0]["Budget"], "40.00")

        # Positive keywords deduplicated & formula injection escaped with leading apostrophe
        pos_rows = [r for r in rows if r["Criterion Type"] in ("Exact", "Phrase")]
        self.assertEqual(len(pos_rows), 2)
        self.assertEqual(pos_rows[0]["Keyword"], "ai marketing manager")
        self.assertTrue(pos_rows[1]["Keyword"].startswith("'="))

        # Negative keywords deduplicated
        neg_rows = [r for r in rows if r["Criterion Type"] == "Campaign Negative Phrase"]
        self.assertEqual(len(neg_rows), 2)

        # RSA row includes headlines, descriptions, and final URL
        rsa_rows = [r for r in rows if r["Headline 1"]]
        self.assertEqual(len(rsa_rows), 1)
        self.assertEqual(rsa_rows[0]["Final URL"], "https://apexgrowth.example.com")

    def test_instagram_calendar_csv_marks_draft_and_escapes_formula_prefixes(self):
        raw = build_instagram_calendar_csv(self.business, self.result)
        self.assertTrue(raw.startswith("\ufeff"))
        rows = list(csv.DictReader(io.StringIO(raw.lstrip("\ufeff"))))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["Day"], "Day 1")
        self.assertEqual(rows[0]["Status"], "DRAFT")
        self.assertTrue(rows[0]["Caption"].startswith("'+"))
        self.assertIn("#AIMarketing", rows[0]["Full Ready Caption"])

    def test_executive_report_html_escapes_xss_and_includes_guardrails(self):
        xss_biz = {**self.business, "name": "<script>alert('xss')</script> Co"}
        html_doc = build_executive_report_html(
            xss_biz,
            self.result,
            max_monthly=25000.0,
            max_daily=1000.0,
            final_url="https://apexgrowth.example.com",
        )
        self.assertNotIn("<script>alert('xss')</script>", html_doc)
        self.assertIn("&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt; Co", html_doc)
        self.assertIn("PAUSED by Default", html_doc)
        self.assertIn("USD 25,000/mo", html_doc)
        self.assertIn("Print / Save as PDF", html_doc)
        self.assertEqual(safe_export_slug("Apex Growth Co!!"), "apex-growth-co")


if __name__ == "__main__":
    unittest.main()
