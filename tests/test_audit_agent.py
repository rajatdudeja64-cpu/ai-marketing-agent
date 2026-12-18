import csv
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from agents.audit_agent import audit_google_ads_spend
from api.server import app
from safety import guardrails
from utils.exports import build_negative_keywords_csv


class SpendLeakAuditorTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.log_path = Path(self._tmp.name) / "activity_log.jsonl"
        self._log_patcher = mock.patch.object(guardrails, "LOG_FILE", self.log_path)
        self._log_patcher.start()
        self.client = TestClient(app)

    def tearDown(self):
        self._log_patcher.stop()
        self._tmp.cleanup()

    def test_audit_flags_broad_and_non_buyer_keywords_and_computes_waste(self):
        report = audit_google_ads_spend(
            monthly_spend=2000.0,
            avg_cpc=2.5,
            ctr_percent=0.9,
            conversion_rate_percent=0.8,
            keywords="marketing, free ai marketing tool, google ads jobs, ai marketing manager software",
            currency="USD",
            industry="SaaS / B2B",
        )
        self.assertEqual(report["currency"], "USD")
        self.assertEqual(report["risk_level"], "HIGH")
        self.assertGreaterEqual(report["waste_percent"], 40.0)
        self.assertLessEqual(report["efficiency_score"], 55)
        self.assertEqual(len(report["flagged_keywords"]), 3)
        self.assertAlmostEqual(
            report["estimated_annual_waste"],
            round(report["estimated_monthly_waste"] * 12.0, 2),
            places=2,
        )
        self.assertIn("free", report["recommended_negative_keywords"])
        self.assertIn("jobs", report["recommended_negative_keywords"])
        self.assertTrue(any("hard daily spend cap" in f.lower() for f in report["priority_fixes"]))

    def test_audit_healthy_campaign_scores_high_and_low_risk(self):
        report = audit_google_ads_spend(
            monthly_spend=3000.0,
            avg_cpc=3.0,
            ctr_percent=4.5,
            conversion_rate_percent=5.2,
            keywords=["b2b crm software pricing", "enterprise crm demo"],
            currency="GBP",
            industry="SaaS / B2B",
        )
        self.assertEqual(report["currency"], "GBP")
        self.assertEqual(report["risk_level"], "LOW")
        self.assertGreaterEqual(report["efficiency_score"], 85)
        self.assertEqual(report["flagged_keywords"], [])

    def test_audit_validates_inputs_and_builds_formula_safe_negative_csv(self):
        with self.assertRaises(ValueError):
            audit_google_ads_spend(0, 2.0, 2.0, 2.0)
        with self.assertRaises(ValueError):
            audit_google_ads_spend(1000, 2.0, 120.0, 2.0)

        raw_csv = build_negative_keywords_csv("Client Camp", ["free", "=cmd|evil", "free", "internship"])
        self.assertTrue(raw_csv.startswith("\ufeff"))
        rows = list(csv.DictReader(io.StringIO(raw_csv.lstrip("\ufeff"))))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["Criterion Type"], "Campaign Negative Phrase")
        self.assertTrue(rows[1]["Keyword"].startswith("'="))

    def test_api_spend_leak_audit_endpoint(self):
        resp = self.client.post(
            "/audit/spend-leak",
            json={
                "monthly_spend": 1500,
                "avg_cpc": 2.0,
                "ctr_percent": 1.4,
                "conversion_rate_percent": 1.5,
                "keywords": "crm, free crm template, b2b sales crm",
                "currency": "EUR",
                "industry": "SaaS / B2B",
            },
        )
        self.assertEqual(resp.status_code, 200)
        audit = resp.json()["audit"]
        self.assertEqual(audit["currency"], "EUR")
        self.assertEqual(audit["keywords_scanned"], 3)
        self.assertGreater(audit["estimated_monthly_waste"], 0)

        bad = self.client.post("/audit/spend-leak", json={"monthly_spend": -100, "avg_cpc": 2.0})
        self.assertEqual(bad.status_code, 422)


if __name__ == "__main__":
    unittest.main()
