import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from starlette.testclient import TestClient

from agents.budget_split_agent import allocate_cross_channel_budget
from api.server import app

ROOT = Path(__file__).resolve().parent.parent


class Stage534BudgetSplitAndToolsHubTests(unittest.TestCase):
    def test_budget_split_local_service_leads_favors_google_search_with_hard_caps(self):
        rep = allocate_cross_channel_budget(
            monthly_budget=2000,
            goal="LEADS",
            business_type="LOCAL_SERVICE",
            currency="USD",
            avg_cpc=2.5,
            has_video_assets=True,
        )
        self.assertEqual(rep["google_ads_share_pct"], 75)
        self.assertEqual(rep["instagram_share_pct"], 25)
        self.assertEqual(rep["google_monthly_cap"], 1500.0)
        self.assertEqual(rep["instagram_monthly_cap"], 500.0)
        self.assertEqual(rep["google_daily_cap"], 50.0)
        self.assertEqual(rep["google_default_status"], "PAUSED")
        self.assertEqual(rep["instagram_default_status"], "DRAFT")
        self.assertEqual(rep["estimated_monthly_google_clicks"], 600)
        self.assertIn("PAUSED", rep["budget_plan_csv"])
        self.assertIn("DRAFT", rep["budget_plan_csv"])

    def test_budget_split_no_video_shifts_share_and_daily_override_clamps_strictly(self):
        rep = allocate_cross_channel_budget(
            monthly_budget=1800,
            goal="BRAND_AWARENESS",
            business_type="COACH_CREATOR",
            currency="GBP",
            avg_cpc=1.5,
            has_video_assets=False,
            hard_daily_cap_override=30.0,
        )
        # Base 35 - 20 (awareness) + 10 (no video) = 25% Google / 75% IG
        self.assertEqual(rep["google_ads_share_pct"], 25)
        self.assertTrue(rep["cap_clamped"])
        self.assertLessEqual(rep["combined_daily_cap"], 30.01)
        self.assertEqual(rep["effective_monthly_cap"], 900.0)
        joined = " ".join(rep["guardrail_warnings"])
        self.assertIn("HARD DAILY CAP ENFORCED", joined)
        self.assertIn("NO SHORT VIDEO ASSETS", joined)

    def test_budget_split_rejects_budget_below_50(self):
        with self.assertRaises(ValueError):
            allocate_cross_channel_budget(monthly_budget=20)

    def test_post_audit_budget_split_endpoint_and_validation(self):
        client = TestClient(app)
        res = client.post(
            "/audit/budget-split",
            json={
                "monthly_budget": 3000,
                "goal": "SALES",
                "business_type": "ECOMMERCE",
                "currency": "EUR",
                "avg_cpc": 1.8,
                "has_video_assets": True,
            },
        )
        self.assertEqual(res.status_code, 200)
        split = res.json()["budget_split"]
        self.assertEqual(split["google_ads_share_pct"], 55)
        self.assertEqual(split["instagram_share_pct"], 45)
        self.assertEqual(split["currency"], "EUR")

        bad = client.post("/audit/budget-split", json={"monthly_budget": 10})
        self.assertEqual(bad.status_code, 422)

    def test_health_v5_34_and_openapi_documents_21_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.38")
        spec = client.get("/openapi.json").json()
        self.assertGreaterEqual(len(spec["paths"]), 21)
        self.assertIn("/audit/budget-split", spec["paths"])
        docs_html = client.get("/docs").text
        self.assertIn("Free Browser Tools", docs_html)

    def test_public_index_includes_tenth_tool_and_tools_hub_link(self):
        html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        for token in [
            "Free Browser Tools (Zero Login):",
            'href="#budgetSplitTool"',
            'href="tools.html"',
            'id="budgetSplitTool"',
            'id="splitBudgetInput"',
            'id="downloadSplitCsvBtn"',
            'id="shareSplitLinkBtn"',
        ]:
            self.assertIn(token, html)

    def test_tools_hub_html_has_canonical_10_tools_filters_and_valid_jsonld(self):
        html = (ROOT / "docs" / "tools.html").read_text(encoding="utf-8")
        self.assertIn(
            '<link rel="canonical" href="https://rajatdudeja64-cpu.github.io/ai-marketing-agent/tools.html" />',
            html,
        )
        for anchor in [
            "#spendLeakScanner",
            "#budgetPacingTool",
            "#landingAuditTool",
            "#proposalTool",
            "#rsaCopyTool",
            "#keywordCleanerTool",
            "#roasCalcTool",
            "#utmBuilderTool",
            "#igAuditTool",
            "#budgetSplitTool",
        ]:
            self.assertIn(anchor, html)

        self.assertIn('data-cat="google-ads"', html)
        self.assertIn('data-cat="instagram"', html)
        self.assertIn('data-cat="agency"', html)
        self.assertIn('data-cat="analytics"', html)

        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        self.assertEqual(payload["@type"], "ItemList")
        self.assertGreaterEqual(payload["numberOfItems"], 10)
        self.assertGreaterEqual(len(payload["itemListElement"]), 10)

    def test_sitemap_includes_tools_hub(self):
        sitemap = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/tools.html", sitemap)

    def test_public_budget_split_js_behavior_csv_and_isolation_in_node(self):
        js_path = ROOT / "docs" / "app.js"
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

const local = ctx.computeCrossChannelBudgetSplit({ budget: 2000, goal: "LEADS", businessType: "LOCAL_SERVICE", cpc: 2.5, hasVideo: true, cur: "USD" });
const lean = ctx.computeCrossChannelBudgetSplit({ budget: 200, goal: "BRAND_AWARENESS", businessType: "COACH_CREATOR", cpc: 3.0, hasVideo: false, cur: "USD" });
const csv = ctx.buildBudgetSplitCsv(local);
const shareUrl = ctx.buildShareableBudgetSplitUrl("https://example.com/", { budget: 3200, goal: "SALES", businessType: "ECOMMERCE", cpc: 1.8, hasVideo: true, cur: "GBP" });
const q = "?" + shareUrl.split("?")[1].split("#")[0];
const parsed = ctx.parseBudgetSplitSearchParams(q);
const leakOnSplit = ctx.parseSpendLeakSearchParams(q);
console.log(JSON.stringify({ local, lean, csv, shareUrl, parsed, leakOnSplit }));
"""
            proc = subprocess.run([node_bin, "-e", harness, str(js_path)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["local"]["googlePct"], 75)
            self.assertEqual(out["local"]["igPct"], 25)
            self.assertEqual(out["local"]["googleDaily"], 50)
            self.assertTrue(any("LEAN BUDGET" in w for w in out["lean"]["warnings"]))
            self.assertTrue(any("NO SHORT VIDEO" in w for w in out["lean"]["warnings"]))
            self.assertIn("PAUSED", out["csv"])
            self.assertIn("DRAFT", out["csv"])
            self.assertTrue(out["shareUrl"].endswith("#budgetSplitTool"))
            self.assertEqual(out["parsed"]["budget"], 3200)
            self.assertEqual(out["parsed"]["cur"], "GBP")
            self.assertIsNone(out["leakOnSplit"])

    def test_app_py_wires_ig_health_and_budget_split_in_control_center(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("audit_instagram_account_health", app_src)
        self.assertIn("allocate_cross_channel_budget", app_src)
        self.assertIn("Download Guardrail Budget Plan CSV", app_src)


if __name__ == "__main__":
    unittest.main()
