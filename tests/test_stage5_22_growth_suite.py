import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from agents.audit_agent import audit_google_ads_spend
from agents.landing_audit_agent import audit_landing_page_readiness
from agents.pacing_agent import forecast_budget_pacing
from api.server import app
from safety import guardrails
from utils.exports import build_agency_proposal_html


class Stage522GrowthSuiteTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.log_path = Path(self._tmp.name) / "activity_log.jsonl"
        self._patcher = mock.patch.object(guardrails, "LOG_FILE", self.log_path)
        self._patcher.start()
        self.client = TestClient(app)

    def tearDown(self):
        self._patcher.stop()
        self._tmp.cleanup()

    def test_pacing_over_pacing_flags_pause_and_safe_daily_cap(self):
        rep = forecast_budget_pacing(
            monthly_budget_cap=2000,
            spend_to_date=1400,
            current_day=15,
            days_in_month=30,
            conversions_to_date=20,
            currency="USD",
            workspace_id="ws-pace",
        )
        self.assertEqual(rep["status"], "OVER_PACING")
        self.assertEqual(rep["risk_level"], "HIGH")
        self.assertTrue(rep["pause_recommended"])
        self.assertEqual(rep["pacing_index_pct"], 140.0)
        self.assertEqual(rep["recommended_daily_cap"], 40.0)
        self.assertEqual(rep["current_cpa"], 70.0)
        self.assertEqual(rep["projected_conversions"], 40.0)

    def test_pacing_exhausted_under_pacing_and_validation(self):
        ex = forecast_budget_pacing(1000, 1050, 10, 30, currency="GBP")
        self.assertEqual(ex["status"], "BUDGET_EXHAUSTED")
        self.assertTrue(ex["pause_recommended"])
        self.assertEqual(ex["recommended_daily_cap"], 0.0)
        self.assertEqual(ex["days_until_exhaustion"], 0.0)

        under = forecast_budget_pacing(3000, 500, 15, 30, currency="EUR")
        self.assertEqual(under["status"], "UNDER_PACING")
        self.assertFalse(under["pause_recommended"])

        with self.assertRaises(ValueError):
            forecast_budget_pacing(0, 100, 10, 30)
        with self.assertRaises(ValueError):
            forecast_budget_pacing(1000, 100, 31, 30)

    def test_landing_audit_strong_page_scores_high(self):
        rep = audit_landing_page_readiness(
            landing_url="https://stratamark.ai/google-ads",
            target_keyword="ai marketing manager for small business",
            ad_headline="AI Marketing Manager | Hard Caps",
            page_h1="Your 7-Agent AI Marketing Manager for Small Business",
            page_cta="Start Free Workspace",
            page_copy="Built for founders with hard spend caps, PAUSED launches, 100% transparent pricing, and no credit card required.",
            form_fields_count=3,
            has_social_proof=True,
            workspace_id="ws-lp",
        )
        self.assertGreaterEqual(rep["readiness_score"], 85)
        self.assertEqual(rep["grade"], "STRONG")
        self.assertEqual(rep["missing_keyword_terms"], [])

    def test_landing_audit_weak_http_mismatched_page_flags_fixes(self):
        rep = audit_landing_page_readiness(
            landing_url="http://example.com/home",
            target_keyword="emergency dental implants london",
            ad_headline="Same Day Dental Implants",
            page_h1="Welcome to Our Clinic",
            page_cta="Submit",
            page_copy="Contact us.",
            form_fields_count=10,
            has_social_proof=False,
        )
        self.assertLess(rep["readiness_score"], 50)
        self.assertEqual(rep["grade"], "HIGH_FRICTION")
        self.assertGreaterEqual(len(rep["fix_checklist"]), 4)
        self.assertIn("implants", rep["missing_keyword_terms"])

        with self.assertRaises(ValueError):
            audit_landing_page_readiness("not-a-url", "kw", "hl", "h1")

    def test_agency_proposal_html_escapes_xss_and_embeds_all_diagnostics(self):
        leak = audit_google_ads_spend(2500, 2.5, 1.5, 1.8, "marketing, free tool", "USD", "SaaS / B2B")
        pacing = forecast_budget_pacing(2500, 1600, 15, 30, 12, "USD")
        landing = audit_landing_page_readiness(
            "https://acme.test",
            "b2b crm software",
            "B2B CRM Software",
            "B2B CRM Software Built for Teams",
            "Start Free Trial",
            "Trusted by 500+ founders with no credit card required.",
        )
        html_doc = build_agency_proposal_html(
            prospect_name='Acme <script>alert("xss")</script>',
            agency_name="<b>Growth Lab</b>",
            industry="SaaS / B2B",
            currency="USD",
            monthly_ad_spend=2500,
            current_retainer=2000,
            stratamark_plan="AGENCY",
            spend_leak_report=leak,
            pacing_report=pacing,
            landing_report=landing,
            notes="Focus <img src=x onerror=alert(1)> on Exact keywords.",
        )
        self.assertNotIn("<script>alert", html_doc)
        self.assertNotIn("<img src=x", html_doc)
        self.assertIn("&lt;script&gt;", html_doc)
        self.assertIn("Google Ads Spend-Leak Audit", html_doc)
        self.assertIn("Budget Pacing &amp; Overspend Forecast", html_doc)
        self.assertIn("Landing Page Message-Match Audit", html_doc)
        self.assertIn("OVER_PACING", html_doc)

    def test_api_budget_pacing_and_landing_page_endpoints(self):
        with mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "stage522-key"}):
            unauth = self.client.post("/audit/budget-pacing", json={"monthly_budget_cap": 1000, "spend_to_date": 600, "current_day": 10})
            self.assertEqual(unauth.status_code, 401)

            r_pace = self.client.post(
                "/audit/budget-pacing",
                headers={"X-API-Key": "stage522-key"},
                json={"monthly_budget_cap": 2000, "spend_to_date": 1300, "current_day": 15, "days_in_month": 30, "currency": "USD"},
            )
            self.assertEqual(r_pace.status_code, 200)
            self.assertEqual(r_pace.json()["pacing"]["status"], "OVER_PACING")

            r_lp = self.client.post(
                "/audit/landing-page",
                headers={"X-API-Key": "stage522-key"},
                json={
                    "landing_url": "https://stratamark.ai",
                    "target_keyword": "google ads manager",
                    "ad_headline": "AI Google Ads Manager",
                    "page_h1": "AI Google Ads Manager With Hard Caps",
                    "page_cta": "Start Free",
                    "page_copy": "No credit card required, hard spend caps guaranteed.",
                },
            )
            self.assertEqual(r_lp.status_code, 200)
            self.assertGreaterEqual(r_lp.json()["landing_audit"]["readiness_score"], 80)

    def test_api_generate_proposal_json_and_html_attachment(self):
        payload = {
            "prospect_name": "Bright Smile Dental",
            "agency_name": "StrataMark Partner",
            "industry": "Local Service",
            "currency": "GBP",
            "monthly_ad_spend": 1800,
            "current_retainer": 1200,
            "stratamark_plan": "PRO",
        }
        r_json = self.client.post("/proposals/generate", json=payload)
        self.assertEqual(r_json.status_code, 200)
        body = r_json.json()
        self.assertEqual(body["filename"], "bright-smile-dental-growth-proposal.html")
        self.assertIn("Bright Smile Dental", body["html"])
        self.assertIn("£", body["html"])

        r_html = self.client.post("/proposals/generate?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers["content-type"])
        self.assertIn("bright-smile-dental-growth-proposal.html", r_html.headers["content-disposition"])

    def test_health_endpoint_reports_v5_22(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["version"], "5.34")


if __name__ == "__main__":
    unittest.main()
