import json
import re
import shutil
import subprocess
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from starlette.testclient import TestClient

from agents.utm_agent import build_multi_channel_utm_kit, build_utm_url, sanitize_utm_slug
from api.server import app

ROOT = Path(__file__).resolve().parent.parent


class Stage532UtmAndSeoTests(unittest.TestCase):
    def test_build_utm_url_preserves_existing_query_and_anchor_and_replaces_stale_utms(self):
        out = build_utm_url(
            "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/?ref=hero&utm_source=old#spendLeakScanner",
            source="Google Ads",
            medium="CPC",
            campaign="Q1 Launch!!",
            content="RSA V1",
            term="google ads audit",
        )
        self.assertIn("ref=hero", out)
        self.assertIn("utm_source=google_ads", out)
        self.assertIn("utm_medium=cpc", out)
        self.assertIn("utm_campaign=q1_launch", out)
        self.assertIn("utm_content=rsa_v1", out)
        self.assertIn("utm_term=google_ads_audit", out)
        self.assertNotIn("utm_source=old", out)
        self.assertTrue(out.endswith("#spendLeakScanner"))

    def test_build_utm_url_rejects_non_http_url(self):
        with self.assertRaises(ValueError):
            build_utm_url("javascript:alert(1)", "google", "cpc", "test")

    def test_multi_channel_utm_kit_valuetrack_and_formula_safe_csv(self):
        kit = build_multi_channel_utm_kit(
            base_url="https://rajatdudeja64-cpu.github.io/ai-marketing-agent/#roasCalcTool",
            campaign_name="Holiday Launch 2026",
            content_label="free_tools",
            keyword_term="roas calculator",
        )
        self.assertEqual(kit["campaign_slug"], "holiday_launch_2026")
        self.assertEqual(len(kit["channel_links"]), 6)
        self.assertTrue(kit["https_ok"])
        self.assertIn("{lpurl}?utm_source=google", kit["google_ads_valuetrack_template"])
        self.assertIn("utm_campaign=holiday_launch_2026", kit["google_ads_final_url_suffix"])
        self.assertIn("Instagram Bio Link", kit["tracking_csv"])
        self.assertEqual(sanitize_utm_slug("  =EVIL+Plan! "), "evil_plan")

    def test_post_audit_utm_links_api_and_openapi_v5_32(self):
        client = TestClient(app)
        h = client.get("/health")
        self.assertEqual(h.status_code, 200)
        self.assertEqual(h.json()["version"], "5.37")

        res = client.post(
            "/audit/utm-links",
            json={
                "base_url": "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/",
                "campaign_name": "beta_launch",
                "content_label": "ig_bio",
            },
        )
        self.assertEqual(res.status_code, 200)
        kit = res.json()["utm_kit"]
        self.assertEqual(len(kit["channel_links"]), 6)
        self.assertEqual(kit["campaign_slug"], "beta_launch")

        spec = client.get("/openapi.json").json()
        self.assertIn("/audit/utm-links", spec["paths"])

    def test_robots_txt_allows_crawling_and_declares_sitemap(self):
        txt = (ROOT / "docs" / "robots.txt").read_text(encoding="utf-8")
        self.assertIn("User-agent: *", txt)
        self.assertIn("Allow: /", txt)
        self.assertIn("Sitemap: https://rajatdudeja64-cpu.github.io/ai-marketing-agent/sitemap.xml", txt)

    def test_sitemap_xml_is_valid_xml_with_all_five_pages(self):
        xml_txt = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        root = ET.fromstring(xml_txt)
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [el.text for el in root.findall("s:url/s:loc", ns)]
        self.assertGreaterEqual(len(locs), 5)
        for suffix in ("/", "/status.html", "/terms.html", "/privacy.html", "/refund.html"):
            self.assertTrue(any(loc.endswith(suffix) for loc in locs), msg=f"Missing {suffix} in sitemap")

    def test_all_html_pages_define_canonical_url(self):
        for fname in ("index.html", "status.html", "terms.html", "privacy.html", "refund.html"):
            html = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('<link rel="canonical" href="https://rajatdudeja64-cpu.github.io/ai-marketing-agent/', html)

    def test_index_html_has_valid_software_and_faq_json_ld_and_tool_8(self):
        html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        self.assertIn("Free Browser Tools (Zero Login):", html)
        self.assertIn('id="utmBuilderTool"', html)
        self.assertIn('id="downloadUtmCsvBtn"', html)
        self.assertIn('id="shareUtmLinkBtn"', html)

        m = re.search(r'<script type="application/ld\+json">\s*(\{.*?\})\s*</script>', html, re.DOTALL)
        self.assertIsNotNone(m, "Missing JSON-LD script block in docs/index.html")
        data = json.loads(m.group(1))
        types = {node.get("@type") for node in data.get("@graph", [])}
        self.assertIn("SoftwareApplication", types)
        self.assertIn("FAQPage", types)

    def test_public_utm_js_behavior_and_cross_tool_isolation_in_node(self):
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

const kit = ctx.buildMultiChannelUtmKit({
  baseUrl: "https://rajatdudeja64-cpu.github.io/ai-marketing-agent/?ref=ph#spendLeakScanner",
  campaign: "PH Launch 2026!",
  content: "hero_cta",
  term: "free audit",
});
const csv = ctx.buildUtmTrackingCsv(kit);
const shareUrl = ctx.buildShareableUtmUrl("https://example.com/", {
  baseUrl: "https://acme.io/offer",
  campaign: "spring_sale",
  content: "reel1",
  term: "ppc",
});
const q = "?" + shareUrl.split("?")[1].split("#")[0];
const parsed = ctx.parseUtmSearchParams(q);
const leakOnUtm = ctx.parseSpendLeakSearchParams(q);
console.log(JSON.stringify({ kit, csv, shareUrl, parsed, leakOnUtm }));
"""
            proc = subprocess.run([node_bin, "-e", harness, str(js_path)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["kit"]["campSlug"], "ph_launch_2026")
            self.assertEqual(len(out["kit"]["channels"]), 6)
            self.assertTrue(out["kit"]["channels"][0]["url"].endswith("#spendLeakScanner"))
            self.assertIn("ref=ph", out["kit"]["channels"][0]["url"])
            self.assertIn("Google Search Ads", out["csv"])
            self.assertTrue(out["shareUrl"].endswith("#utmBuilderTool"))
            self.assertEqual(out["parsed"]["campaign"], "spring_sale")
            self.assertIsNone(out["leakOnUtm"])


if __name__ == "__main__":
    unittest.main()
