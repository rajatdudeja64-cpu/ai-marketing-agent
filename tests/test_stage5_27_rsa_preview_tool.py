import json
import shutil
import subprocess
import unittest
from pathlib import Path
from starlette.testclient import TestClient

from api.server import app

ROOT = Path(__file__).resolve().parent.parent


class Stage527RsaPreviewToolTests(unittest.TestCase):
    def test_health_reports_v5_27(self):
        client = TestClient(app)
        res = client.get("/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["version"], "5.27")

    def test_index_html_includes_rsa_preview_tool_and_fifth_nav_pill(self):
        html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        for token in [
            "5 Free Browser Tools (Zero Login):",
            'href="#rsaCopyTool"',
            'id="rsaCopyTool"',
            'id="rsaSerpHeadlines"',
            'id="rsaH1Input"',
            'id="rsaD1Input"',
            'id="downloadRsaCsvBtn"',
            'id="shareRsaLinkBtn"',
        ]:
            self.assertIn(token, html)

    def test_rsa_validator_policy_checks_paused_csv_and_shareable_url(self):
        js_path = ROOT / "docs" / "app.js"
        js_text = js_path.read_text(encoding="utf-8")
        for fn in [
            "function validateRsaAdCopy(",
            "function buildRsaGoogleAdsCsv(",
            "function buildShareableRsaUrl(",
            "function parseRsaSearchParams(",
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

const clean = ctx.validateRsaAdCopy({
  url: "https://stratamark.ai/free",
  path1: "google-ads",
  path2: "free-audit",
  h1: "AI Marketing Manager",
  h2: "Hard Google Ads Spend Caps",
  h3: "Start Free Workspace ($0)",
  d1: "Plan Google Ads and Instagram in 60s. Every campaign launches PAUSED.",
  d2: "Audit spend leaks and pacing free in your browser. Zero card needed.",
});

const bad = ctx.validateRsaAdCopy({
  url: "http://insecure.example.com",
  path1: "way-too-long-path-name",
  path2: "ok",
  h1: "THIS HEADLINE IS WAY TOO LONG FOR GOOGLE ADS!",
  h2: "#1 BEST GUARANTEED",
  h3: "Valid Headline",
  d1: "Click here!! " + "a".repeat(95),
  d2: "Normal description.",
});

const csv = ctx.buildRsaGoogleAdsCsv({
  url: "https://stratamark.ai",
  path1: "ads",
  path2: "free",
  h1: "=HYPERLINK(\"evil\")",
  h2: "Hard Spend Caps",
  h3: "Start Free",
  d1: "Safe PAUSED launch.",
  d2: "No card needed.",
});

const shareUrl = ctx.buildShareableRsaUrl("https://example.com/", {
  url: "https://acme.io",
  path1: "ppc",
  path2: "audit",
  h1: "Dental PPC Agency",
  h2: "Zero Wasted Ad Spend",
  h3: "Free Account Audit",
  d1: "Cut wasted clicks with hard caps.",
  d2: "PAUSED launches by default.",
});
const q = "?" + shareUrl.split("?")[1].split("#")[0];
const parsed = ctx.parseRsaSearchParams(q);
const leakOnRsa = ctx.parseSpendLeakSearchParams(q);

console.log(JSON.stringify({ clean, bad, csv, shareUrl, parsed, leakOnRsa }));
"""
            proc = subprocess.run([node_bin, "-e", harness, str(js_path)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)

            self.assertEqual(out["clean"]["score"], 100)
            self.assertEqual(out["clean"]["grade"], "LAUNCH READY")
            self.assertEqual(out["clean"]["charErrors"], 0)
            self.assertEqual(out["clean"]["policyFlags"], 0)

            self.assertLess(out["bad"]["score"], 50)
            self.assertGreaterEqual(out["bad"]["charErrors"], 3)
            self.assertGreaterEqual(out["bad"]["policyFlags"], 3)

            self.assertIn('"Paused"', out["csv"])
            self.assertIn("\'=HYPERLINK", out["csv"])

            self.assertTrue(out["shareUrl"].endswith("#rsaCopyTool"))
            self.assertEqual(out["parsed"]["h1"], "Dental PPC Agency")
            self.assertIsNone(out["leakOnRsa"])

    def test_styles_css_defines_rsa_preview_classes(self):
        css = (ROOT / "docs" / "styles.css").read_text(encoding="utf-8")
        for cls in [".rsa-serp-preview", ".rsa-headline-grid", ".char-counter.over"]:
            self.assertIn(cls, css)


if __name__ == "__main__":
    unittest.main()
