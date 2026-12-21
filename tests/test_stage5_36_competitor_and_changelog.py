import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from starlette.testclient import TestClient

from agents.competitor_agent import analyze_competitor_positioning
from api.server import app

ROOT = Path(__file__).resolve().parent.parent


class Stage536CompetitorAndChangelogTests(unittest.TestCase):
    def test_competitor_matrix_calculates_price_advantage_and_valid_rsa_limits(self):
        rep = analyze_competitor_positioning(
            brand_name="StrataMark AI",
            your_offer="7-agent Google Ads & Instagram SaaS",
            your_price_monthly=24,
            your_usp="Hard spend caps & PAUSED launch",
            competitor_1_name="Traditional Agency",
            competitor_1_price=2000,
            competitor_1_weakness="Long contracts and high retainers",
            competitor_2_name="AI Wrapper",
            competitor_2_price=99,
            competitor_2_weakness="No hard budget caps",
            currency="USD",
        )
        self.assertGreaterEqual(rep["differentiation_score"], 85)
        self.assertEqual(rep["grade"], "A")
        self.assertGreater(rep["price_advantage_pct"], 90)
        self.assertEqual(len(rep["rsa_headline_angles"]), 3)
        self.assertEqual(len(rep["rsa_description_angles"]), 2)
        for hl in rep["rsa_headline_angles"]:
            self.assertLessEqual(len(hl), 30, msg=f"Headline > 30 chars: {hl}")
            self.assertNotIn("!", hl)
        for desc in rep["rsa_description_angles"]:
            self.assertLessEqual(len(desc), 90, msg=f"Description > 90 chars: {desc}")

    def test_competitor_matrix_brief_html_escapes_xss(self):
        rep = analyze_competitor_positioning(
            brand_name="<script>alert(1)</script>Acme Ads",
            your_offer="Fast PPC Management",
            your_price_monthly=49,
            your_usp="Transparent daily caps",
            competitor_1_name="BigCo <img src=x onerror=alert(2)>",
            competitor_1_price=500,
            competitor_1_weakness="Slow turnaround",
            currency="GBP",
        )
        html_doc = rep["positioning_brief_html"]
        self.assertNotIn("<script>alert(1)</script>", html_doc)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;Acme Ads", html_doc)
        self.assertNotIn("<img src=x onerror=alert(2)>", html_doc)
        self.assertIn("PAUSED", html_doc)

    def test_competitor_matrix_rejects_empty_brand_or_negative_price(self):
        with self.assertRaises(ValueError):
            analyze_competitor_positioning(
                brand_name="   ",
                your_offer="SaaS",
                your_price_monthly=10,
                your_usp="Fast",
                competitor_1_name="Comp",
                competitor_1_price=100,
                competitor_1_weakness="Slow",
            )
        with self.assertRaises(ValueError):
            analyze_competitor_positioning(
                brand_name="Acme",
                your_offer="SaaS",
                your_price_monthly=-5,
                your_usp="Fast",
                competitor_1_name="Comp",
                competitor_1_price=100,
                competitor_1_weakness="Slow",
            )

    def test_post_audit_competitor_matrix_json_html_and_validation(self):
        client = TestClient(app)
        payload = {
            "brand_name": "StrataMark AI",
            "your_offer": "7-agent Google Ads & Instagram SaaS",
            "your_price_monthly": 24,
            "your_usp": "Hard spend caps & PAUSED launch",
            "competitor_1_name": "Agency X",
            "competitor_1_price": 2000,
            "competitor_1_weakness": "Slow manual retainers",
            "currency": "USD",
        }
        r_json = client.post("/audit/competitor-matrix", json=payload)
        self.assertEqual(r_json.status_code, 200)
        self.assertEqual(r_json.json()["filename"], "stratamark-ai-positioning-brief.html")
        self.assertGreaterEqual(r_json.json()["competitor_matrix"]["differentiation_score"], 80)

        r_html = client.post("/audit/competitor-matrix?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers.get("content-type", ""))
        self.assertIn("attachment; filename=", r_html.headers.get("content-disposition", ""))

        r_bad = client.post("/audit/competitor-matrix", json={"brand_name": "", "your_offer": "", "your_price_monthly": -1, "competitor_1_name": "", "competitor_1_price": -1})
        self.assertEqual(r_bad.status_code, 422)

    def test_health_v5_36_and_openapi_documents_23_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.36")
        spec = client.get("/openapi.json").json()
        self.assertEqual(len(spec["paths"]), 23)
        self.assertIn("/audit/competitor-matrix", spec["paths"])
        self.assertIn("12 Free Browser Tools", client.get("/docs").text)

    def test_public_index_and_tools_hub_include_twelfth_tool_and_changelog_link(self):
        idx = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        for token in [
            "12 Free Browser Tools (Zero Login):",
            'href="#competitorMatrixTool"',
            'id="competitorMatrixTool"',
            'id="downloadCompBriefBtn"',
            'id="shareCompLinkBtn"',
            'href="changelog.html"',
        ]:
            self.assertIn(token, idx)

        hub = (ROOT / "docs" / "tools.html").read_text(encoding="utf-8")
        self.assertIn("12 Free Marketing Audit", hub)
        self.assertIn("#competitorMatrixTool", hub)
        self.assertIn('href="changelog.html"', hub)
        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', hub, re.S)
        self.assertIsNotNone(m)
        data = json.loads(m.group(1))
        self.assertEqual(data["numberOfItems"], 12)
        self.assertEqual(len(data["itemListElement"]), 12)

    def test_changelog_html_has_canonical_valid_jsonld_and_milestones(self):
        html = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn(
            '<link rel="canonical" href="https://rajatdudeja64-cpu.github.io/ai-marketing-agent/changelog.html" />',
            html,
        )
        for token in ["v5.36", "210 / 210", "12 (Zero Login)", "23 (OpenAPI 3.0)", "tools.html"]:
            self.assertIn(token, html)
        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        self.assertEqual(payload["@type"], "TechArticle")

    def test_sitemap_includes_changelog_html_with_7_urls(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/changelog.html", sm)
        self.assertEqual(sm.count("<loc>"), 7)

    def test_public_competitor_matrix_js_xss_limits_and_isolation_in_node(self):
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

const rep = ctx.computeCompetitorMatrix({
  brandName: "StrataMark <script>z</script>",
  yourOffer: "7-agent Google Ads & Instagram SaaS",
  yourUsp: "Hard spend caps & PAUSED launch",
  yourPrice: 24,
  c1Name: "Agency Retainer",
  c1Price: 2000,
  c1Weak: "High retainers & slow setup",
  c2Name: "AI Wrapper",
  c2Price: 99,
  c2Weak: "No hard spend caps",
  cur: "USD",
});
const htmlDoc = ctx.buildCompetitorBriefHtml(rep);
const shareUrl = ctx.buildShareableCompetitorUrl("https://example.com/", {
  brandName: "Acme Ads",
  yourOffer: "PPC Automation",
  yourUsp: "PAUSED by default",
  yourPrice: 29,
  c1Name: "Big Agency",
  c1Price: 1800,
  c1Weak: "Slow billing",
  cur: "EUR",
});
const q = "?" + shareUrl.split("?")[1].split("#")[0];
const parsed = ctx.parseCompetitorSearchParams(q);
const leakOnComp = ctx.parseSpendLeakSearchParams(q);
console.log(JSON.stringify({
  score: rep.score,
  grade: rep.grade,
  maxHl: Math.max(...rep.headlines.map((h) => h.length)),
  maxDesc: Math.max(...rep.descriptions.map((d) => d.length)),
  hasRawScript: htmlDoc.includes("<script>z</script>"),
  hasEscaped: htmlDoc.includes("&lt;script&gt;z&lt;/script&gt;"),
  shareUrl,
  parsed,
  leakOnComp,
}));
"""
            proc = subprocess.run([node_bin, "-e", harness, str(js_path)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertGreaterEqual(out["score"], 85)
            self.assertEqual(out["grade"], "A")
            self.assertLessEqual(out["maxHl"], 30)
            self.assertLessEqual(out["maxDesc"], 90)
            self.assertFalse(out["hasRawScript"])
            self.assertTrue(out["hasEscaped"])
            self.assertTrue(out["shareUrl"].endswith("#competitorMatrixTool"))
            self.assertEqual(out["parsed"]["cur"], "EUR")
            self.assertIsNone(out["leakOnComp"])

    def test_app_py_wires_competitor_positioning_matrix(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("analyze_competitor_positioning", app_src)
        self.assertIn("Download Competitive Positioning Brief (HTML / Save as PDF)", app_src)


if __name__ == "__main__":
    unittest.main()
