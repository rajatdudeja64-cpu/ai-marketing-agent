import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from starlette.testclient import TestClient

from agents.preflight_agent import PREFLIGHT_CHECK_SPECS, audit_campaign_preflight
from api.server import app

ROOT = Path(__file__).resolve().parent.parent


class Stage535PreflightAndAssetsTests(unittest.TestCase):
    def test_preflight_all_12_checks_passing_yields_grade_a_launch_ready(self):
        all_true = {spec["key"]: True for spec in PREFLIGHT_CHECK_SPECS}
        rep = audit_campaign_preflight(
            business_name="Bright Smile Dental",
            agency_name="GrowthCraft",
            currency="USD",
            monthly_budget_cap=3000,
            checks=all_true,
        )
        self.assertEqual(rep["readiness_score"], 100)
        self.assertEqual(rep["grade"], "A")
        self.assertEqual(rep["verdict"], "LAUNCH_READY")
        self.assertEqual(rep["passed_count"], 12)
        self.assertEqual(rep["critical_blockers"], [])
        self.assertIn("LAUNCH READY", rep["certificate_html"])

    def test_preflight_flags_critical_blockers_and_escapes_xss_in_certificate(self):
        partial = {spec["key"]: True for spec in PREFLIGHT_CHECK_SPECS}
        partial["hard_spend_caps_locked"] = False
        partial["ig_bio_cta_safe"] = False
        rep = audit_campaign_preflight(
            business_name="<script>alert(1)</script>Risky Co",
            agency_name="Audit Partner",
            currency="GBP",
            monthly_budget_cap=1500,
            checks=partial,
        )
        self.assertEqual(rep["verdict"], "FIX_BLOCKERS")
        self.assertEqual(len(rep["critical_blockers"]), 2)
        self.assertNotIn("<script>alert(1)</script>", rep["certificate_html"])
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;Risky Co", rep["certificate_html"])
        self.assertIn("CRITICAL BLOCKER", rep["certificate_html"])

    def test_preflight_rejects_empty_business_name_or_non_positive_cap(self):
        with self.assertRaises(ValueError):
            audit_campaign_preflight(business_name="   ")
        with self.assertRaises(ValueError):
            audit_campaign_preflight(business_name="Acme", monthly_budget_cap=0)

    def test_post_audit_preflight_json_and_html_attachment_and_validation(self):
        client = TestClient(app)
        all_true = {spec["key"]: True for spec in PREFLIGHT_CHECK_SPECS}
        payload = {
            "business_name": "Northstar SaaS",
            "agency_name": "StrataMark Partner",
            "currency": "EUR",
            "monthly_budget_cap": 4000,
            "checks": all_true,
        }
        r_json = client.post("/audit/preflight", json=payload)
        self.assertEqual(r_json.status_code, 200)
        self.assertEqual(r_json.json()["filename"], "northstar-saas-preflight-certificate.html")
        self.assertEqual(r_json.json()["preflight"]["verdict"], "LAUNCH_READY")

        r_html = client.post("/audit/preflight?format=html", json=payload)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("text/html", r_html.headers.get("content-type", ""))
        self.assertIn("attachment; filename=", r_html.headers.get("content-disposition", ""))

        r_bad = client.post("/audit/preflight", json={"business_name": "", "monthly_budget_cap": -10})
        self.assertEqual(r_bad.status_code, 422)

    def test_health_v5_35_and_openapi_documents_22_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.54")
        spec = client.get("/openapi.json").json()
        self.assertGreaterEqual(len(spec["paths"]), 22)
        self.assertIn("/audit/preflight", spec["paths"])
        self.assertIn("Free Browser Tools", client.get("/docs").text)

    def test_public_index_and_tools_hub_include_eleventh_preflight_tool(self):
        idx = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        for token in [
            "Free Browser Tools (Zero Login):",
            'href="#preflightTool"',
            'id="preflightTool"',
            'id="downloadPreflightCertBtn"',
            'id="sharePreflightLinkBtn"',
        ]:
            self.assertIn(token, idx)

        hub = (ROOT / "docs" / "tools.html").read_text(encoding="utf-8")
        self.assertIn("Free Marketing Audit", hub)
        self.assertIn("#preflightTool", hub)
        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', hub, re.S)
        self.assertIsNotNone(m)
        data = json.loads(m.group(1))
        self.assertGreaterEqual(data["numberOfItems"], 11)
        self.assertGreaterEqual(len(data["itemListElement"]), 11)

    def test_public_preflight_js_certificate_xss_and_isolation_in_node(self):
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

const allOn = {};
const specs = vm.runInContext("PREFLIGHT_SPECS", ctx);
for (const s of specs) allOn[s.key] = true;
const ready = ctx.computePreflightAudit({ businessName: "Acme <script>x</script>", agencyName: "Agency", cap: 2500, cur: "USD", checks: allOn });
const cert = ctx.buildPreflightCertificateHtml(ready);
const shareUrl = ctx.buildShareablePreflightUrl("https://example.com/", { businessName: "Bright Dental", agencyName: "Partner", cap: 2000, cur: "GBP", checks: allOn });
const q = "?" + shareUrl.split("?")[1].split("#")[0];
const parsed = ctx.parsePreflightSearchParams(q);
const leakOnPf = ctx.parseSpendLeakSearchParams(q);
console.log(JSON.stringify({ ready, hasRawScript: cert.includes("<script>x</script>"), hasEscaped: cert.includes("&lt;script&gt;x&lt;/script&gt;"), shareUrl, parsed, leakOnPf }));
"""
            proc = subprocess.run([node_bin, "-e", harness, str(js_path)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["ready"]["score"], 100)
            self.assertEqual(out["ready"]["verdict"], "LAUNCH_READY")
            self.assertFalse(out["hasRawScript"])
            self.assertTrue(out["hasEscaped"])
            self.assertTrue(out["shareUrl"].endswith("#preflightTool"))
            self.assertEqual(out["parsed"]["cur"], "GBP")
            self.assertTrue(out["parsed"]["checks"]["hard_spend_caps_locked"])
            self.assertIsNone(out["leakOnPf"])

    def test_app_py_wires_preflight_compliance_certificate(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("audit_campaign_preflight", app_src)
        self.assertIn("Download Pre-Launch Safety Certificate (HTML / Save as PDF)", app_src)

    def test_linkedin_pdf4_exists_and_is_valid_pdf(self):
        pdf = ROOT / "docs" / "assets" / "linkedin" / "stratamark-11-free-marketing-tools.pdf"
        self.assertTrue(pdf.exists())
        raw = pdf.read_bytes()
        self.assertTrue(raw.startswith(b"%PDF-"))
        self.assertGreater(len(raw), 100_000)

    def test_reel7_mp4_and_cover_exist_and_faststart_valid(self):
        mp4 = ROOT / "docs" / "assets" / "reels" / "reel-7-tools.mp4"
        cov = ROOT / "docs" / "assets" / "reels" / "reel-7-cover.jpg"
        self.assertTrue(mp4.exists())
        self.assertTrue(cov.exists())
        raw = mp4.read_bytes()
        self.assertEqual(raw[4:8], b"ftyp")
        self.assertLess(raw.find(b"moov"), raw.find(b"mdat"))
        self.assertIn(b"avc1", raw)
        self.assertIn(b"mp4a", raw)


if __name__ == "__main__":
    unittest.main()
