import json
import shutil
import subprocess
import unittest
from pathlib import Path
from starlette.testclient import TestClient

from agents.ig_audit_agent import audit_instagram_account_health
from api.server import app
from utils.exports import build_weekly_executive_digest_html

ROOT = Path(__file__).resolve().parent.parent


class Stage533IgAuditAndWeeklyDigestTests(unittest.TestCase):
    def test_ig_audit_agent_healthy_account_scores_grade_a(self):
        rep = audit_instagram_account_health(
            followers=5000,
            avg_likes=130,
            avg_comments=18,
            avg_saves_shares=62,
            weekly_reels=2,
            weekly_carousels=1,
            cta_mode="LINK_IN_BIO",
        )
        self.assertEqual(rep["health_score"], 100)
        self.assertEqual(rep["grade"], "A")
        self.assertEqual(rep["priority_fixes"], [])
        self.assertEqual(len(rep["recommended_blueprint"]), 7)
        self.assertGreater(rep["engagement_rate_pct"], 3.5)

    def test_ig_audit_agent_flags_dm_keyword_risk_and_zero_reels(self):
        rep = audit_instagram_account_health(
            followers=10000,
            avg_likes=35,
            avg_comments=2,
            avg_saves_shares=3,
            weekly_reels=0,
            weekly_carousels=1,
            cta_mode="DM_KEYWORD",
        )
        self.assertLess(rep["health_score"], 50)
        joined = " ".join(rep["priority_fixes"])
        self.assertIn("DM RESTRICTION RISK", joined)
        self.assertIn("NO REELS", joined)

    def test_ig_audit_agent_rejects_zero_followers(self):
        with self.assertRaises(ValueError):
            audit_instagram_account_health(followers=0, avg_likes=10)

    def test_post_audit_instagram_health_endpoint_and_validation(self):
        client = TestClient(app)
        res = client.post(
            "/audit/instagram-health",
            json={
                "followers": 9900,
                "avg_likes": 120,
                "avg_comments": 15,
                "avg_saves_shares": 55,
                "weekly_reels": 2,
                "weekly_carousels": 1,
                "cta_mode": "LINK_IN_BIO",
            },
        )
        self.assertEqual(res.status_code, 200)
        audit = res.json()["instagram_audit"]
        self.assertGreaterEqual(audit["health_score"], 85)
        self.assertEqual(audit["cta_mode"], "LINK_IN_BIO")

        bad = client.post("/audit/instagram-health", json={"followers": 0, "avg_likes": 10})
        self.assertEqual(bad.status_code, 422)

    def test_weekly_executive_digest_html_renders_sections_and_escapes_xss(self):
        html_doc = build_weekly_executive_digest_html(
            workspace_name="<script>alert(1)</script>Acme Dental",
            agency_name="GrowthCraft",
            currency="GBP",
            kpi_snapshot={"health_score": 88, "google_ads_ctr": 4.2, "instagram_followers": 9903},
            spend_leak_report={"efficiency_score": 82, "estimated_monthly_waste": 340.5},
            pacing_report={"status": "ON_TRACK", "recommended_daily_cap": 65.0},
            ig_health_report={"health_score": 91, "grade": "A", "engagement_rate_pct": 2.9, "cta_mode": "LINK_IN_BIO"},
            runs_count=6,
            drafts_count=12,
            leads_count=19,
            activity_events=[{"timestamp": "2026-12-21T08:00:00Z", "action": "WORKFLOW_RUN", "status": "COMPLETED"}],
        )
        self.assertNotIn("<script>alert(1)</script>", html_doc)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;Acme Dental", html_doc)
        self.assertIn("Weekly Marketing &amp; Guardrail Summary", html_doc)
        self.assertIn("WORKFLOW_RUN", html_doc)
        self.assertIn("PAUSED", html_doc)
        self.assertIn("DRAFT", html_doc)

    def test_post_reports_weekly_digest_json_and_html_attachment(self):
        client = TestClient(app)
        payload = {
            "workspace_name": "Bright Smile Clinic",
            "agency_name": "StrataMark Partner",
            "currency": "USD",
            "runs_count": 4,
            "drafts_count": 7,
            "leads_count": 11,
        }
        res_json = client.post("/reports/weekly-digest", json=payload)
        self.assertEqual(res_json.status_code, 200)
        self.assertEqual(res_json.json()["filename"], "bright-smile-clinic-weekly-executive-digest.html")
        self.assertIn("Bright Smile Clinic", res_json.json()["html"])

        res_html = client.post("/reports/weekly-digest?format=html", json=payload)
        self.assertEqual(res_html.status_code, 200)
        self.assertIn("text/html", res_html.headers.get("content-type", ""))
        self.assertIn("attachment; filename=", res_html.headers.get("content-disposition", ""))

    def test_health_v5_33_and_openapi_documents_20_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.58")
        spec = client.get("/openapi.json").json()
        self.assertGreaterEqual(len(spec["paths"]), 20)
        self.assertIn("/audit/instagram-health", spec["paths"])
        self.assertIn("/reports/weekly-digest", spec["paths"])

    def test_public_index_includes_ninth_tool_instagram_auditor(self):
        html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        for token in [
            "Free Browser Tools (Zero Login):",
            'href="#igAuditTool"',
            'id="igAuditTool"',
            'id="igFollowersInput"',
            'id="igCtaSelect"',
            'id="shareIgAuditBtn"',
        ]:
            self.assertIn(token, html)

    def test_public_ig_audit_js_behavior_and_cross_tool_isolation_in_node(self):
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

const strong = ctx.computeInstagramAccountHealth({ followers: 5000, likes: 130, comments: 20, saves: 60, reels: 2, carousels: 1, ctaMode: "LINK_IN_BIO" });
const risky = ctx.computeInstagramAccountHealth({ followers: 10000, likes: 30, comments: 2, saves: 2, reels: 0, carousels: 1, ctaMode: "DM_KEYWORD" });
const shareUrl = ctx.buildShareableIgAuditUrl("https://example.com/", { followers: 9900, likes: 110, comments: 14, saves: 45, reels: 2, carousels: 1, ctaMode: "LINK_IN_BIO" });
const q = "?" + shareUrl.split("?")[1].split("#")[0];
const parsed = ctx.parseIgAuditSearchParams(q);
const leakOnIg = ctx.parseSpendLeakSearchParams(q);
console.log(JSON.stringify({ strong, risky, shareUrl, parsed, leakOnIg }));
"""
            proc = subprocess.run([node_bin, "-e", harness, str(js_path)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["strong"]["grade"], "A")
            self.assertEqual(out["strong"]["score"], 100)
            self.assertLess(out["risky"]["score"], 50)
            self.assertTrue(any("DM RESTRICTION RISK" in f for f in out["risky"]["fixes"]))
            self.assertTrue(out["shareUrl"].endswith("#igAuditTool"))
            self.assertEqual(out["parsed"]["followers"], 9900)
            self.assertIsNone(out["leakOnIg"])

    def test_app_py_includes_weekly_executive_digest_download(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("Download Weekly Client Executive Digest (HTML / Save as PDF)", app_src)


if __name__ == "__main__":
    unittest.main()
