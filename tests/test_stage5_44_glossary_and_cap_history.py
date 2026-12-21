import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from api.server import app
from database.db import (
    ensure_workspace,
    get_workspace_compliance_audit_trail,
    list_workspace_cap_history,
    update_workspace_settings,
)
from utils.exports import build_cap_history_csv

ROOT = Path(__file__).resolve().parent.parent


class Stage544GlossaryAndCapHistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "cap_history.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_cap_history_records_only_actual_cap_changes_and_computes_deltas(self):
        ws = ensure_workspace(
            name="Summit Clinic",
            workspace_id="summit-clinic",
            max_monthly_budget=10000.0,
            max_daily_budget=400.0,
            currency="USD",
            db_path=self.db_path,
        )
        # Updating only product/audience MUST NOT create a spurious cap history row
        update_workspace_settings(ws["id"], product="Dental Care", audience="Families", db_path=self.db_path)
        self.assertEqual(len(list_workspace_cap_history(ws["id"], db_path=self.db_path)), 0)

        # Increase monthly + daily caps
        update_workspace_settings(
            ws["id"],
            max_monthly_budget=15000.0,
            max_daily_budget=550.0,
            cap_change_actor="owner@summit.test",
            cap_change_reason="Q1 scale-up",
            db_path=self.db_path,
        )
        # Decrease monthly cap
        update_workspace_settings(
            ws["id"],
            max_monthly_budget=12000.0,
            cap_change_actor="owner@summit.test",
            cap_change_reason="Tighter risk cap",
            db_path=self.db_path,
        )

        hist = list_workspace_cap_history(ws["id"], db_path=self.db_path)
        self.assertEqual(len(hist), 2)
        latest, first = hist[0], hist[1]
        self.assertEqual(latest["direction"], "DECREASED")
        self.assertEqual(latest["monthly_delta"], -3000.0)
        self.assertEqual(latest["reason"], "Tighter risk cap")
        self.assertEqual(first["direction"], "INCREASED")
        self.assertEqual(first["monthly_delta"], 5000.0)
        self.assertEqual(first["daily_delta"], 150.0)

    def test_cap_history_tenant_isolation_and_missing_workspace_rejection(self):
        ws_a = ensure_workspace(name="WS A", workspace_id="ws-a", max_monthly_budget=5000.0, db_path=self.db_path)
        ws_b = ensure_workspace(name="WS B", workspace_id="ws-b", max_monthly_budget=5000.0, db_path=self.db_path)
        update_workspace_settings(ws_a["id"], max_monthly_budget=7500.0, db_path=self.db_path)

        self.assertEqual(len(list_workspace_cap_history(ws_a["id"], db_path=self.db_path)), 1)
        self.assertEqual(len(list_workspace_cap_history(ws_b["id"], db_path=self.db_path)), 0)
        with self.assertRaises(ValueError):
            list_workspace_cap_history("missing-ws-404", db_path=self.db_path)

    def test_compliance_audit_trail_embeds_workspace_cap_history(self):
        ws = ensure_workspace(name="Compliance Co", workspace_id="compliance-co", max_monthly_budget=8000.0, db_path=self.db_path)
        update_workspace_settings(ws["id"], max_monthly_budget=11000.0, db_path=self.db_path)
        trail = get_workspace_compliance_audit_trail(ws["id"], db_path=self.db_path)
        self.assertEqual(trail["cap_changes"]["total_cap_changes"], 1)
        self.assertEqual(trail["cap_changes"]["recent_changes"][0]["new_max_monthly"], 11000.0)

    def test_cap_history_csv_sanitizes_spreadsheet_formulas(self):
        csv_text = build_cap_history_csv(
            "=EVIL_WS",
            [
                {
                    "id": 1,
                    "changed_at": "2026-12-21T16:30:00+00:00",
                    "direction": "INCREASED",
                    "currency": "USD",
                    "old_max_monthly": 5000.0,
                    "new_max_monthly": 8000.0,
                    "monthly_delta": 3000.0,
                    "old_max_daily": 200.0,
                    "new_max_daily": 300.0,
                    "daily_delta": 100.0,
                    "actor": "@owner",
                    "reason": "+HYPERLINK('http://bad')",
                }
            ],
        )
        self.assertIn("'=EVIL_WS", csv_text)
        self.assertIn("'@owner", csv_text)
        self.assertIn("'+HYPERLINK", csv_text)
        self.assertIn("3000.00", csv_text)

    def test_cap_history_rest_api_json_csv_and_missing_404(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ensure_workspace(name="Apex SaaS", workspace_id="apex-saas", max_monthly_budget=6000.0, db_path=self.db_path)
            client = TestClient(app)

            r_put = client.put("/workspaces/apex-saas/settings", json={"max_monthly_budget": 9500.0, "max_daily_budget": 350.0})
            self.assertEqual(r_put.status_code, 200)

            r_json = client.get("/workspaces/apex-saas/cap-history")
            self.assertEqual(r_json.status_code, 200)
            self.assertEqual(r_json.json()["count"], 1)
            self.assertEqual(r_json.json()["cap_history"][0]["monthly_delta"], 3500.0)

            r_csv = client.get("/workspaces/apex-saas/cap-history?format=csv")
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers.get("content-type", ""))
            self.assertIn("apex-saas-cap-history.csv", r_csv.headers.get("content-disposition", ""))
            self.assertIn("INCREASED", r_csv.text)

            self.assertEqual(client.get("/workspaces/missing-ws/cap-history").status_code, 404)

    def test_cap_history_rest_api_enforces_api_key_when_configured(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "cap-key-544"}),
        ):
            ensure_workspace(name="Locked WS", workspace_id="locked-cap-ws", db_path=self.db_path)
            client = TestClient(app)
            self.assertEqual(client.get("/workspaces/locked-cap-ws/cap-history").status_code, 401)
            ok = client.get("/workspaces/locked-cap-ws/cap-history", headers={"X-API-Key": "cap-key-544"})
            self.assertEqual(ok.status_code, 200)

    def test_health_v5_44_and_openapi_documents_34_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.44")
        spec = client.get("/openapi.json").json()
        self.assertGreaterEqual(len(spec["paths"]), 34)
        self.assertIn("/workspaces/{workspace_id}/cap-history", spec["paths"])

    def test_glossary_html_has_canonical_valid_20_term_definedtermset_jsonld_and_search(self):
        html = (ROOT / "docs" / "glossary.html").read_text(encoding="utf-8")
        self.assertIn(
            '<link rel="canonical" href="https://rajatdudeja64-cpu.github.io/ai-marketing-agent/glossary.html" />',
            html,
        )
        for token in [
            'id="glossSearchInput"',
            'id="glossMatchCount"',
            'data-cat="ADS"',
            'data-cat="ANALYTICS"',
            'data-cat="SOCIAL"',
            'data-cat="SECURITY"',
            "Break-Even ROAS",
            "Fernet AES-128 Vault",
        ]:
            self.assertIn(token, html)

        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        self.assertEqual(payload["@type"], "DefinedTermSet")
        self.assertEqual(len(payload["hasDefinedTerm"]), 20)

    def test_sitemap_includes_glossary_html_with_15_urls_and_nav_links(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/glossary.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 15)

        for fname in (
            "index.html",
            "pricing.html",
            "tools.html",
            "playbooks.html",
            "agencies.html",
            "integrations.html",
            "security.html",
            "compare.html",
            "faq.html",
            "changelog.html",
            "status.html",
        ):
            html = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="glossary.html"', html, msg=f"Missing glossary.html link in {fname}")

    def test_app_py_changelog_and_readme_wire_cap_history_and_v5_44_290_tests(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("list_workspace_cap_history", app_src)
        self.assertIn("Download Spend-Cap Change History CSV", app_src)

        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.44", chg)
        self.assertIn("290 / 290", chg)
        self.assertIn("34 (OpenAPI 3.0)", chg)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("v5.44", rd)
        self.assertIn("290 / 290", rd)
        self.assertIn("glossary.html", rd)
        self.assertIn("34 Endpoints", rd)


if __name__ == "__main__":
    unittest.main()
