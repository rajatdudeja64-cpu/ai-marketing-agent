import json
import shutil
import subprocess
import unittest
from pathlib import Path
from starlette.testclient import TestClient

from agents.rsa_audit_agent import audit_google_rsa_copy, build_rsa_paused_editor_csv
from api.server import app

ROOT = Path(__file__).resolve().parent.parent


class Stage528RsaBackendAndScorecardTests(unittest.TestCase):
    def test_rsa_audit_agent_clean_copy_scores_100_and_exports_paused_csv(self):
        rep = audit_google_rsa_copy(
            final_url="https://stratamark.ai/free",
            headlines=["AI Marketing Manager", "Hard Google Ads Spend Caps", "Start Free Workspace ($0)"],
            descriptions=[
                "Plan Google Ads and Instagram in 60s. Every campaign launches PAUSED.",
                "Audit spend leaks, budget pacing and landing pages free. Zero card needed.",
            ],
            path1="google-ads",
            path2="free-audit",
        )
        self.assertEqual(rep["readiness_score"], 100)
        self.assertEqual(rep["grade"], "LAUNCH_READY")
        self.assertEqual(rep["char_error_count"], 0)
        self.assertEqual(rep["policy_warning_count"], 0)
        self.assertIn("Paused", rep["paused_editor_csv"])
        self.assertEqual(rep["display_path"], "stratamark.ai › google-ads › free-audit")

    def test_rsa_audit_agent_catches_char_limits_policy_and_neutralizes_csv_formulas(self):
        rep = audit_google_rsa_copy(
            final_url="http://insecure.example.com",
            headlines=[
                "THIS HEADLINE IS WAY TOO LONG FOR GOOGLE ADS!",
                "#1 BEST GUARANTEED",
                "=HYPERLINK(\"evil\")",
            ],
            descriptions=["Click here!! " + ("x" * 95), "Valid description."],
            path1="way-too-long-display-path",
            path2="ok",
        )
        self.assertLess(rep["readiness_score"], 50)
        self.assertEqual(rep["grade"], "FIX_LIMITS")
        self.assertGreaterEqual(rep["char_error_count"], 3)
        self.assertGreaterEqual(rep["policy_warning_count"], 4)

        csv_out = build_rsa_paused_editor_csv(
            final_url="https://stratamark.ai",
            headlines=["=SUM(A1:A5)", "Hard Caps", "Start Free"],
            descriptions=["Safe PAUSED launch.", "No card needed."],
        )
        self.assertIn("'=SUM(A1:A5)", csv_out)
        self.assertIn(",Paused,", csv_out)

    def test_post_audit_rsa_copy_api_endpoint_and_v5_28_health(self):
        client = TestClient(app)
        h = client.get("/health")
        self.assertEqual(h.status_code, 200)
        self.assertEqual(h.json()["version"], "5.55")

        res = client.post(
            "/audit/rsa-copy",
            json={
                "final_url": "https://stratamark.ai",
                "headlines": ["AI Marketing Manager", "Hard Spend Caps", "Start Free Beta"],
                "descriptions": [
                    "Launch PAUSED Google Ads campaigns with strict spend caps.",
                    "Generate 7-day Instagram drafts with human click approval.",
                ],
                "path1": "ppc",
                "path2": "free",
            },
        )
        self.assertEqual(res.status_code, 200)
        audit = res.json()["rsa_audit"]
        self.assertEqual(audit["readiness_score"], 100)
        self.assertEqual(audit["grade"], "LAUNCH_READY")

    def test_post_audit_rsa_copy_rejects_empty_headlines(self):
        client = TestClient(app)
        res = client.post(
            "/audit/rsa-copy",
            json={"final_url": "https://stratamark.ai", "headlines": [], "descriptions": ["Test"]},
        )
        self.assertEqual(res.status_code, 422)

    def test_public_index_includes_unified_scorecard_section(self):
        html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        for token in [
            'id="unifiedScorecard"',
            'id="uniOverallOut"',
            'id="uniVerdictOut"',
            'id="downloadCombinedAuditBtn"',
            'id="copyCombinedAuditBtn"',
        ]:
            self.assertIn(token, html)

    def test_public_unified_scorecard_and_xss_safe_combined_report_in_node(self):
        js_path = ROOT / "docs" / "app.js"
        js_text = js_path.read_text(encoding="utf-8")
        for fn in [
            "function computeUnifiedReadinessScorecard(",
            "function buildCombinedFourAuditReportHtml(",
            "function initUnifiedScorecard(",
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

const strong = ctx.computeUnifiedReadinessScorecard({ leakScore: 92, paceScore: 95, lpScore: 90, rsaScore: 100 });
const weak = ctx.computeUnifiedReadinessScorecard({ leakScore: 30, paceScore: 15, lpScore: 40, rsaScore: 45 });
const html = ctx.buildCombinedFourAuditReportHtml({
  prospect: "<script>alert(1)</script>Dental Co",
  leakScore: 88,
  paceScore: 95,
  lpScore: 90,
  rsaScore: 100,
  leakScoreText: "88 / 100 (LOW RISK)",
  leakMonthlyText: "$200 (10%)",
  negatives: "free, jobs",
  paceStatusText: "ON TRACK (100%)",
  paceSafeText: "$66/day",
  lpScoreText: "90 / 100 (STRONG)",
  lpQsText: "8-10 / 10",
  rsaScoreText: "100 / 100 (LAUNCH READY)",
  rsaPolicyText: "CLEAN (0 Flags)",
  rsaHeadlines: "AI Marketing | Hard Caps",
  rsaDesc: "PAUSED launches by default.",
});
console.log(JSON.stringify({ strong, weak, hasRawScript: html.includes("<script>alert(1)</script>"), hasEscaped: html.includes("&lt;script&gt;"), hasPaused: html.includes("PAUSED") }));
"""
            proc = subprocess.run([node_bin, "-e", harness, str(js_path)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["strong"]["grade"], "A")
            self.assertEqual(out["strong"]["verdict"], "READY (PAUSED LAUNCH)")
            self.assertEqual(out["weak"]["grade"], "F")
            self.assertIn("HOLD SPEND", out["weak"]["verdict"])
            self.assertFalse(out["hasRawScript"])
            self.assertTrue(out["hasEscaped"])
            self.assertTrue(out["hasPaused"])


if __name__ == "__main__":
    unittest.main()
