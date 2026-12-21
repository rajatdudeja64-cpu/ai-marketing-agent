import json
import shutil
import subprocess
import unittest
from pathlib import Path
from starlette.testclient import TestClient

from api.server import app

ROOT = Path(__file__).resolve().parent.parent


class Stage526ShareableToolsTests(unittest.TestCase):
    def test_health_reports_v5_26(self):
        client = TestClient(app)
        res = client.get("/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["version"], "5.43")

    def test_index_html_has_quick_jump_nav_and_all_four_share_buttons(self):
        html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        for token in [
            'class="free-tools-nav"',
            'href="#spendLeakScanner"',
            'href="#budgetPacingTool"',
            'href="#landingAuditTool"',
            'href="#proposalTool"',
            'id="shareLeakLinkBtn"',
            'id="sharePacingLinkBtn"',
            'id="shareLandingLinkBtn"',
            'id="shareProposalLinkBtn"',
        ]:
            self.assertIn(token, html)

    def test_app_js_shareable_url_roundtrips_and_cross_tool_isolation(self):
        js_path = ROOT / "docs" / "app.js"
        js_text = js_path.read_text(encoding="utf-8")
        for fn in [
            "function buildShareablePacingUrl(",
            "function parsePacingSearchParams(",
            "function buildShareableLandingUrl(",
            "function parseLandingSearchParams(",
            "function buildShareableProposalUrl(",
            "function parseProposalSearchParams(",
            "if (explicitTool && explicitTool !== \"leak\") return null;",
        ]:
            self.assertIn(fn, js_text)

        node_bin = shutil.which("node")
        if node_bin:
            # Syntax check first
            chk = subprocess.run([node_bin, "--check", str(js_path)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, msg=chk.stderr)

            # Behavioral round-trip check in Node VM (without DOM)
            harness = r"""
const fs = require("fs");
const vm = require("vm");
const src = fs.readFileSync(process.argv[1], "utf8").replace(/\binit\(\);\s*$/, "");
const ctx = { URLSearchParams, console, Math, Number, String, Boolean, Object, Set, Date, Array };
vm.createContext(ctx);
vm.runInContext(src, ctx);

const pUrl = ctx.buildShareablePacingUrl("https://example.com/", { cap: 4000, spent: 2600, day: 12, days: 30, cur: "GBP" });
const pQuery = "?" + pUrl.split("?")[1].split("#")[0];
const pParsed = ctx.parsePacingSearchParams(pQuery);
const leakOnPacing = ctx.parseSpendLeakSearchParams(pQuery);

const lUrl = ctx.buildShareableLandingUrl("https://example.com/", { url: "https://acme.io", keyword: "dental seo", adHeadline: "Dental SEO", h1: "Dental SEO Experts", cta: "Book Call", copy: "Trusted by 200+ clinics.", fields: 3, hasProof: true });
const lQuery = "?" + lUrl.split("?")[1].split("#")[0];
const lParsed = ctx.parseLandingSearchParams(lQuery);

const prUrl = ctx.buildShareableProposalUrl("https://example.com/", { agency: "Peak Media", prospect: "Bright Smile", industry: "Local Service", plan: "PRO", adSpend: 5000, retainer: 2500, currency: "EUR", notes: "Focus on high-intent clicks" });
const prQuery = "?" + prUrl.split("?")[1].split("#")[0];
const prParsed = ctx.parseProposalSearchParams(prQuery);
const leakOnProposal = ctx.parseSpendLeakSearchParams(prQuery);

console.log(JSON.stringify({ pUrl, pParsed, leakOnPacing, lUrl, lParsed, prUrl, prParsed, leakOnProposal }));
"""
            proc = subprocess.run([node_bin, "-e", harness, str(js_path)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertTrue(out["pUrl"].endswith("#budgetPacingTool"))
            self.assertEqual(out["pParsed"]["cap"], 4000)
            self.assertEqual(out["pParsed"]["cur"], "GBP")
            self.assertIsNone(out["leakOnPacing"])

            self.assertTrue(out["lUrl"].endswith("#landingAuditTool"))
            self.assertEqual(out["lParsed"]["keyword"], "dental seo")
            self.assertTrue(out["lParsed"]["hasProof"])

            self.assertTrue(out["prUrl"].endswith("#proposalTool"))
            self.assertEqual(out["prParsed"]["agency"], "Peak Media")
            self.assertEqual(out["prParsed"]["currency"], "EUR")
            self.assertIsNone(out["leakOnProposal"])


if __name__ == "__main__":
    unittest.main()
