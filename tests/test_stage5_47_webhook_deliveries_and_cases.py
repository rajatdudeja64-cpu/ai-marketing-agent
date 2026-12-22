import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from api.server import app
from database.db import (
    build_signed_webhook_preview,
    ensure_workspace,
    get_workspace_compliance_audit_trail,
    list_workspace_webhook_deliveries,
    record_webhook_delivery,
    update_workspace_webhook_config,
)
from utils.exports import build_webhook_deliveries_csv

ROOT = Path(__file__).resolve().parent.parent


class Stage547WebhookDeliveriesAndCaseStudiesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "deliveries_320.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_signed_preview_records_secret_safe_delivery_receipt_host_only(self):
        ws = ensure_workspace("Smile Dental", workspace_id="smile-del", db_path=self.db_path)
        secret_tok = "whsec_delivery_never_expose_547"
        update_workspace_webhook_config(
            workspace_id=ws["id"],
            endpoint_url="https://hooks.slack.com/services/T999/B888/SECRET_PATH_TOKEN_XYZ",
            channel_type="slack",
            events=["ALERT_CRITICAL_TRIGGERED", "CAMPAIGN_LAUNCH_SIGNED_OFF"],
            signing_secret=secret_tok,
            enabled=True,
            db_path=self.db_path,
        )
        preview = build_signed_webhook_preview(
            workspace_id=ws["id"],
            event_type="ALERT_CRITICAL_TRIGGERED",
            db_path=self.db_path,
        )
        self.assertGreater(preview["delivery_id"], 0)
        self.assertEqual(preview["endpoint_host"], "hooks.slack.com")

        rows = list_workspace_webhook_deliveries(ws["id"], db_path=self.db_path)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["endpoint_host"], "hooks.slack.com")
        self.assertEqual(row["channel_type"], "slack")
        self.assertEqual(row["event_type"], "ALERT_CRITICAL_TRIGGERED")
        self.assertEqual(row["delivery_status"], "PREVIEW_SIGNED")
        self.assertEqual(len(row["signature_prefix"]), 12)
        self.assertTrue(row["dry_run"])
        self.assertGreater(row["payload_bytes"], 50)

        serialized = json.dumps(rows)
        self.assertNotIn("SECRET_PATH_TOKEN_XYZ", serialized)
        self.assertNotIn(secret_tok, serialized)
        self.assertNotIn("fernet:", serialized)

    def test_webhook_deliveries_strictly_isolated_by_workspace_and_event_filter(self):
        ws_a = ensure_workspace("Agency A", workspace_id="ag-a", db_path=self.db_path)
        ws_b = ensure_workspace("Agency B", workspace_id="ag-b", db_path=self.db_path)

        record_webhook_delivery(ws_a["id"], "ALERT_CRITICAL_TRIGGERED", "slack", "hooks.slack.com", db_path=self.db_path)
        record_webhook_delivery(ws_a["id"], "CAMPAIGN_LAUNCH_SIGNED_OFF", "slack", "hooks.slack.com", db_path=self.db_path)
        record_webhook_delivery(ws_b["id"], "CAP_LIMIT_CHANGED", "discord", "discord.com", db_path=self.db_path)

        all_a = list_workspace_webhook_deliveries(ws_a["id"], db_path=self.db_path)
        self.assertEqual(len(all_a), 2)
        self.assertTrue(all(r["workspace_id"] == "ag-a" for r in all_a))

        only_crit = list_workspace_webhook_deliveries(
            ws_a["id"], event_type="ALERT_CRITICAL_TRIGGERED", db_path=self.db_path
        )
        self.assertEqual(len(only_crit), 1)
        self.assertEqual(only_crit[0]["event_type"], "ALERT_CRITICAL_TRIGGERED")

        all_b = list_workspace_webhook_deliveries(ws_b["id"], db_path=self.db_path)
        self.assertEqual(len(all_b), 1)
        self.assertEqual(all_b[0]["endpoint_host"], "discord.com")

    def test_webhook_deliveries_csv_neutralizes_spreadsheet_formulas(self):
        csv_text = build_webhook_deliveries_csv(
            "=HYPERLINK('http://evil.example')",
            [
                {
                    "id": 7,
                    "created_at": "2026-12-22T07:00:00+00:00",
                    "event_type": "ALERT_CRITICAL_TRIGGERED",
                    "channel_type": "slack",
                    "endpoint_host": "hooks.slack.com",
                    "delivery_status": "PREVIEW_SIGNED",
                    "signature_timestamp": 1797920000,
                    "signature_prefix": "abcdef123456",
                    "attempt_count": 1,
                    "dry_run": True,
                    "payload_bytes": 420,
                }
            ],
        )
        self.assertIn("Workspace,Delivery ID,Created At (UTC)", csv_text)
        self.assertIn("'=HYPERLINK('http://evil.example')", csv_text)
        self.assertIn("hooks.slack.com", csv_text)
        self.assertIn("abcdef123456", csv_text)

    def test_compliance_audit_trail_embeds_webhook_delivery_counts_and_recent_receipts(self):
        ws = ensure_workspace("Audit Deliveries Co", workspace_id="aud-del", db_path=self.db_path)
        update_workspace_webhook_config(
            workspace_id=ws["id"],
            endpoint_url="https://hooks.zapier.com/hooks/catch/999/SUPER_SECRET_ZAP/",
            channel_type="zapier",
            signing_secret="whsec_audit_del_secret_547",
            db_path=self.db_path,
        )
        build_signed_webhook_preview(ws["id"], event_type="CAP_LIMIT_CHANGED", db_path=self.db_path)

        trail = get_workspace_compliance_audit_trail(ws["id"], db_path=self.db_path)
        ow = trail["outbound_webhook"]
        self.assertEqual(ow["total_deliveries"], 1)
        self.assertEqual(len(ow["recent_deliveries"]), 1)
        self.assertEqual(ow["recent_deliveries"][0]["endpoint_host"], "hooks.zapier.com")

        dumped = json.dumps(trail)
        self.assertNotIn("SUPER_SECRET_ZAP", dumped)
        self.assertNotIn("whsec_audit_del_secret_547", dumped)

    def test_webhook_deliveries_rest_api_json_filter_and_csv_export(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ensure_workspace("Delivery API Org", workspace_id="del-api", db_path=self.db_path)
            client = TestClient(app)

            client.put(
                "/workspaces/del-api/webhooks",
                json={
                    "endpoint_url": "https://hooks.slack.com/services/T1/B2/PRIVATE_SEG",
                    "channel_type": "slack",
                    "signing_secret": "whsec_rest_del_547",
                },
            )
            client.post("/workspaces/del-api/webhooks/test", json={"event_type": "ALERT_CRITICAL_TRIGGERED"})
            client.post("/workspaces/del-api/webhooks/test", json={"event_type": "CAMPAIGN_LAUNCH_SIGNED_OFF"})

            r_json = client.get("/workspaces/del-api/webhooks/deliveries")
            self.assertEqual(r_json.status_code, 200)
            body = r_json.json()
            self.assertEqual(body["count"], 2)
            self.assertNotIn("PRIVATE_SEG", r_json.text)
            self.assertNotIn("whsec_rest_del_547", r_json.text)

            r_filt = client.get("/workspaces/del-api/webhooks/deliveries?event_type=CAMPAIGN_LAUNCH_SIGNED_OFF")
            self.assertEqual(r_filt.status_code, 200)
            self.assertEqual(r_filt.json()["count"], 1)

            r_csv = client.get("/workspaces/del-api/webhooks/deliveries?format=csv")
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers.get("content-type", ""))
            self.assertIn("-webhook-deliveries.csv", r_csv.headers.get("content-disposition", ""))
            self.assertIn("hooks.slack.com", r_csv.text)

            self.assertEqual(client.get("/workspaces/unknown-ws-547/webhooks/deliveries").status_code, 404)

    def test_webhook_deliveries_rest_api_enforces_api_key(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "del-key-547"}),
        ):
            client = TestClient(app)
            self.assertEqual(client.get("/workspaces/default/webhooks/deliveries").status_code, 401)
            ok = client.get("/workspaces/default/webhooks/deliveries", headers={"X-API-Key": "del-key-547"})
            self.assertEqual(ok.status_code, 200)

    def test_health_v5_47_and_openapi_documents_38_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.47")
        spec = client.get("/openapi.json").json()
        self.assertGreaterEqual(len(spec["paths"]), 38)
        self.assertIn("/workspaces/{workspace_id}/webhooks/deliveries", spec["paths"])

    def test_case_studies_html_has_canonical_valid_itemlist_and_faq_jsonld_and_interactive_controls(self):
        html = (ROOT / "docs" / "case-studies.html").read_text(encoding="utf-8")
        self.assertIn(
            '<link rel="canonical" href="https://rajatdudeja64-cpu.github.io/ai-marketing-agent/case-studies.html" />',
            html,
        )
        for token in [
            'class="currency-btn cs-filter-btn',
            'class="currency-btn cs-cur-btn',
            'id="csProPrice"',
            'id="csAgencyPrice"',
            'id="csAnnualSaved"',
            "Local Dental",
            "Bootstrapped B2B SaaS",
            "D2C E-Commerce",
        ]:
            self.assertIn(token, html)

        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1))
        types = {node.get("@type") for node in payload.get("@graph", [])}
        self.assertIn("ItemList", types)
        self.assertIn("FAQPage", types)

    def test_sitemap_and_core_navigation_include_case_studies_with_17_urls(self):
        sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://rajatdudeja64-cpu.github.io/ai-marketing-agent/case-studies.html", sm)
        self.assertGreaterEqual(sm.count("<loc>"), 17)

        for fname in (
            "index.html",
            "pricing.html",
            "tools.html",
            "playbooks.html",
            "agencies.html",
            "integrations.html",
            "security.html",
            "compare.html",
            "faq.html",
            "glossary.html",
            "about.html",
            "changelog.html",
            "status.html",
        ):
            html = (ROOT / "docs" / fname).read_text(encoding="utf-8")
            self.assertIn('href="case-studies.html"', html, msg=f"Missing case-studies.html link in {fname}")

    def test_app_py_changelog_and_readme_wired_for_v5_47_320_tests(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("list_workspace_webhook_deliveries", app_src)
        self.assertIn("Download Webhook Delivery Audit CSV", app_src)

        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.47", chg)
        self.assertIn("320 / 320", chg)
        self.assertIn("38 (OpenAPI 3.0)", chg)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("v5.47", rd)
        self.assertIn("320 / 320", rd)
        self.assertIn("case-studies.html", rd)
        self.assertIn("38 Endpoints", rd)


if __name__ == "__main__":
    unittest.main()
