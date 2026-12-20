import json
import shutil
import subprocess
import unittest
from pathlib import Path
from starlette.testclient import TestClient

from agents.keyword_cleaner_agent import clean_and_wrap_google_keywords
from api.server import app

ROOT = Path(__file__).resolve().parent.parent


class Stage529KeywordCleanerTests(unittest.TestCase):
    def test_keyword_cleaner_dedupes_wraps_splits_negatives_and_neutralizes_formulas(self):
        raw = """
        ai marketing manager for small business
        [AI Marketing Manager for Small Business]
        "google ads agency"
        google ads agency
        free google ads tool
        ppc manager jobs
        marketing
        =HYPERLINK("evil")
        """
        rep = clean_and_wrap_google_keywords(raw, campaign_name="Search Growth", ad_group="Buyer Terms")
        self.assertEqual(rep["duplicates_removed"], 2)
        self.assertIn("ai marketing manager for small business", rep["clean_terms"])
        self.assertIn("[ai marketing manager for small business]", rep["exact_wrapped"])
        self.assertIn('"google ads agency"', rep["phrase_wrapped"])
        self.assertIn("free google ads tool", rep["negative_terms"])
        self.assertIn("ppc manager jobs", rep["negative_terms"])
        self.assertIn("marketing", rep["broad_warnings"])
        self.assertIn(",Paused,", rep["paused_editor_csv"])
        self.assertIn("'=hyperlink", rep["paused_editor_csv"].lower())

    def test_keyword_cleaner_respects_flags(self):
        rep = clean_and_wrap_google_keywords(
            ["free crm", "b2b crm software"],
            include_exact=True,
            include_phrase=False,
            auto_split_negatives=False,
        )
        self.assertEqual(rep["negatives_count"], 0)
        self.assertEqual(rep["clean_count"], 2)
        self.assertEqual(rep["phrase_wrapped"], [])
        self.assertEqual(len(rep["exact_wrapped"]), 2)

    def test_post_audit_keywords_clean_api_and_v5_29_health(self):
        client = TestClient(app)
        h = client.get("/health")
        self.assertEqual(h.status_code, 200)
        self.assertEqual(h.json()["version"], "5.30")

        res = client.post(
            "/audit/keywords-clean",
            json={
                "raw_keywords": "dental implants price\n[Dental Implants Price]\ndental assistant jobs",
                "campaign_name": "Dental Implants",
                "ad_group": "High Intent",
            },
        )
        self.assertEqual(res.status_code, 200)
        kc = res.json()["keyword_cleaner"]
        self.assertEqual(kc["clean_count"], 1)
        self.assertEqual(kc["duplicates_removed"], 1)
        self.assertEqual(kc["negatives_count"], 1)
        self.assertIn("[dental implants price]", kc["exact_wrapped"])

    def test_public_index_includes_sixth_tool_and_nav_pill(self):
        html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        for token in [
            "6 Free Browser Tools (Zero Login):",
            'href="#keywordCleanerTool"',
            'id="keywordCleanerTool"',
            'id="kwRawInput"',
            'id="kwExactOut"',
            'id="kwPhraseOut"',
            'id="kwNegOut"',
            'id="downloadKwCleanCsvBtn"',
            'id="shareKwCleanLinkBtn"',
        ]:
            self.assertIn(token, html)

    def test_public_keyword_cleaner_js_behavior_and_shareable_url_isolation(self):
        js_path = ROOT / "docs" / "app.js"
        js_text = js_path.read_text(encoding="utf-8")
        for fn in [
            "function cleanAndWrapKeywords(",
            "function buildKeywordCleanerCsv(",
            "function buildShareableKeywordCleanerUrl(",
            "function parseKeywordCleanerSearchParams(",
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

const res = ctx.cleanAndWrapKeywords({
  raw: "saas marketing agency\n[SaaS Marketing Agency]\nfree marketing template\nmarketing\n=SUM(A1)",
  includeExact: true,
  includePhrase: true,
  autoSplitNegatives: true,
});
const csv = ctx.buildKeywordCleanerCsv({
  campaign: "SaaS Search",
  adGroup: "Agency",
  raw: "saas marketing agency\n=SUM(A1)\nfree template",
});
const url = ctx.buildShareableKeywordCleanerUrl("https://example.com/", {
  campaign: "Dental Search",
  adGroup: "Core",
  raw: "dental clinic near me\nfree dental jobs",
  includeExact: true,
  includePhrase: false,
  autoSplitNegatives: true,
});
const q = "?" + url.split("?")[1].split("#")[0];
const parsed = ctx.parseKeywordCleanerSearchParams(q);
const leakOnKw = ctx.parseSpendLeakSearchParams(q);
console.log(JSON.stringify({ res, csv, url, parsed, leakOnKw }));
"""
            proc = subprocess.run([node_bin, "-e", harness, str(js_path)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["res"]["duplicatesRemoved"], 1)
            self.assertIn("[saas marketing agency]", out["res"]["exactWrapped"])
            self.assertIn("free marketing template", out["res"]["negativeTerms"])
            self.assertIn("marketing", out["res"]["broadWarnings"])
            self.assertIn('"Paused"', out["csv"])
            self.assertIn("'=sum(a1)", out["csv"].lower())
            self.assertTrue(out["url"].endswith("#keywordCleanerTool"))
            self.assertEqual(out["parsed"]["campaign"], "Dental Search")
            self.assertFalse(out["parsed"]["includePhrase"])
            self.assertIsNone(out["leakOnKw"])


if __name__ == "__main__":
    unittest.main()
