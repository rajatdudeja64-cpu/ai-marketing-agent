import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from starlette.testclient import TestClient

from agents.roas_agent import calculate_roas_and_max_cpc
from api.server import app
from database.leads import build_leads_csv, capture_lead, list_leads

ROOT = Path(__file__).resolve().parent.parent


class Stage531LeadsAndRoasTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_leads.db"

    def tearDown(self):
        self._tmp.cleanup()

    def test_capture_lead_upsert_normalization_and_formula_safe_csv(self):
        first = capture_lead(
            email="  Founder@Acme.IO ",
            name="=HYPERLINK(\"evil\")",
            source="roas_calc",
            currency="gbp",
            monthly_ad_spend=3200,
            notes="Need spend caps",
            db_path=self.db_path,
        )
        self.assertTrue(first["created"])
        self.assertEqual(first["email"], "founder@acme.io")
        self.assertEqual(first["currency"], "GBP")

        second = capture_lead(
            email="FOUNDER@acme.io",
            name="Alex",
            source="public_free_tools",
            currency="USD",
            monthly_ad_spend=4500,
            notes="Updated goal",
            db_path=self.db_path,
        )
        self.assertFalse(second["created"])
        self.assertEqual(second["id"], first["id"])

        rows = list_leads(db_path=self.db_path)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "Alex")

        csv_txt = build_leads_csv([{"id": 1, "email": "a@b.com", "name": "=SUM(A1)", "notes": "+evil"}])
        self.assertIn("'=SUM(A1)", csv_txt)
        self.assertIn("'+evil", csv_txt)

    def test_capture_lead_rejects_invalid_email(self):
        with self.assertRaises(ValueError):
            capture_lead(email="not-an-email", db_path=self.db_path)

    def test_public_leads_capture_api_and_protected_admin_leads_list(self):
        client = TestClient(app)
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path), \
             mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "secret-admin-key"}):
            # Public POST /leads/capture works WITHOUT X-API-Key and returns CORS header
            res = client.post(
                "/leads/capture",
                headers={"Origin": "https://rajatdudeja64-cpu.github.io"},
                json={
                    "email": "beta.user@example.com",
                    "name": "Sam",
                    "source": "public_free_tools",
                    "currency": "EUR",
                    "monthly_ad_spend": 1800,
                    "notes": "Google Ads guardrails",
                },
            )
            self.assertEqual(res.status_code, 201)
            self.assertEqual(
                res.headers.get("access-control-allow-origin"),
                "https://rajatdudeja64-cpu.github.io",
            )
            self.assertTrue(res.json()["lead"]["created"])

            # Admin GET /leads is protected by X-API-Key
            unauth = client.get("/leads")
            self.assertEqual(unauth.status_code, 401)
            authed = client.get("/leads", headers={"X-API-Key": "secret-admin-key"})
            self.assertEqual(authed.status_code, 200)
            self.assertEqual(authed.json()["count"], 1)
            self.assertEqual(authed.json()["leads"][0]["email"], "beta.user@example.com")

    def test_roas_agent_calculates_profitable_and_losing_unit_economics(self):
        prof = calculate_roas_and_max_cpc(
            avg_order_value=200,
            gross_margin_pct=50,
            conversion_rate_pct=4.0,
            monthly_ad_spend=2000,
            current_cpc=2.0,
            currency="USD",
        )
        self.assertEqual(prof["break_even_roas"], 2.0)
        self.assertEqual(prof["break_even_cpa"], 100.0)
        self.assertEqual(prof["max_profitable_cpc"], 4.0)
        self.assertEqual(prof["safe_target_cpc"], 3.0)
        self.assertEqual(prof["status"], "PROFITABLE")
        self.assertGreater(prof["projected_net_profit"], 0)

        losing = calculate_roas_and_max_cpc(
            avg_order_value=100,
            gross_margin_pct=30,
            conversion_rate_pct=2.0,
            monthly_ad_spend=1000,
            current_cpc=1.5,
            currency="GBP",
        )
        self.assertEqual(losing["max_profitable_cpc"], 0.6)
        self.assertEqual(losing["status"], "LOSING_MONEY")
        self.assertLess(losing["projected_net_profit"], 0)

    def test_post_audit_roas_profit_and_openapi_v5_31(self):
        client = TestClient(app)
        h = client.get("/health")
        self.assertEqual(h.status_code, 200)
        self.assertEqual(h.json()["version"], "5.31")

        res = client.post(
            "/audit/roas-profit",
            json={
                "avg_order_value": 180,
                "gross_margin_pct": 45,
                "conversion_rate_pct": 3.2,
                "monthly_ad_spend": 2000,
                "current_cpc": 1.8,
                "currency": "USD",
            },
        )
        self.assertEqual(res.status_code, 200)
        rp = res.json()["roas_profit"]
        self.assertEqual(rp["status"], "PROFITABLE")
        self.assertEqual(rp["break_even_roas"], 2.22)

        spec = client.get("/openapi.json").json()
        self.assertIn("/audit/roas-profit", spec["paths"])
        self.assertIn("/leads/capture", spec["paths"])
        self.assertIn("/leads", spec["paths"])

    def test_public_index_includes_roas_tool_and_lead_capture_box(self):
        html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        for token in [
            "7 Free Browser Tools (Zero Login):",
            'href="#roasCalcTool"',
            'id="roasCalcTool"',
            'id="shareRoasLinkBtn"',
            'id="earlyAccessBox"',
            'id="leadCaptureForm"',
            'id="leadEmailInput"',
        ]:
            self.assertIn(token, html)

    def test_public_roas_js_behavior_and_cross_tool_url_isolation(self):
        js_path = ROOT / "docs" / "app.js"
        js_text = js_path.read_text(encoding="utf-8")
        for fn in [
            "function computeRoasAndMaxCpc(",
            "function buildShareableRoasUrl(",
            "function parseRoasSearchParams(",
            "function initEarlyAccessLeadCapture(",
        ]:
            self.assertIn(fn, js_text)

        node_bin = shutil.which("node")
        if node_bin:
            chk = subprocess.run([node_bin, "--check", str(js_path)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, msg=chk.stderr)

            harness = r"""
const fs = require("fs");
const vm = require("vm");
const src = fs.readFileSync(process.argv[1], "utf8").replace(/\binit\(\);\s*$/, "");
const ctx = { URL, URLSearchParams, console, Math, Number, String, Boolean, Object, Set, Date, Array };
vm.createContext(ctx);
vm.runInContext(src, ctx);

const prof = ctx.computeRoasAndMaxCpc({ aov: 200, marginPct: 50, convPct: 4.0, spend: 2000, cpc: 2.0 });
const bad = ctx.computeRoasAndMaxCpc({ aov: 100, marginPct: 25, convPct: 2.0, spend: 1000, cpc: 1.5 });
const url = ctx.buildShareableRoasUrl("https://example.com/", { aov: 250, marginPct: 40, convPct: 3.5, spend: 3000, cpc: 2.2, cur: "GBP" });
const q = "?" + url.split("?")[1].split("#")[0];
const parsed = ctx.parseRoasSearchParams(q);
const leakOnRoas = ctx.parseSpendLeakSearchParams(q);
console.log(JSON.stringify({ prof, bad, url, parsed, leakOnRoas }));
"""
            proc = subprocess.run([node_bin, "-e", harness, str(js_path)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["prof"]["status"], "PROFITABLE")
            self.assertEqual(out["prof"]["maxCpc"], 4)
            self.assertEqual(out["bad"]["status"], "LOSING_MONEY")
            self.assertTrue(out["url"].endswith("#roasCalcTool"))
            self.assertEqual(out["parsed"]["cur"], "GBP")
            self.assertIsNone(out["leakOnRoas"])

    def test_app_py_includes_admin_only_leads_expander(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("Early-Bird Website Leads & Waitlist", app_src)
        self.assertIn("Download Website Leads CSV", app_src)


if __name__ == "__main__":
    unittest.main()
