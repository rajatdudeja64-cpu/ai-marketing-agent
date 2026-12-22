import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from api.server import app
from database.db import (
    build_workspace_digest_schedule_preview,
    clone_workspace_template,
    ensure_workspace,
    get_workspace_compliance_audit_trail,
    get_workspace_digest_schedule,
    record_campaign_signoff,
    update_workspace_digest_schedule,
)
from database.vault import save_workspace_integrations

ROOT = Path(__file__).resolve().parent.parent


class Stage548WeeklyDigestSchedulerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "digest_330.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_digest_schedule_defaults_for_new_workspace(self):
        ws = ensure_workspace("Fresh Client", workspace_id="fresh-ds", db_path=self.db_path)
        sched = get_workspace_digest_schedule(ws["id"], db_path=self.db_path)
        self.assertFalse(sched["configured"])
        self.assertFalse(sched["enabled"])
        self.assertEqual(sched["day_of_week"], "MONDAY")
        self.assertEqual(sched["send_hour_utc"], 9)
        self.assertEqual(sched["recipients"], [])
        self.assertTrue(sched["next_scheduled_run_utc"].endswith("+00:00"))

    def test_digest_schedule_validates_day_hour_and_recipient_emails(self):
        ws = ensure_workspace("Validate Co", workspace_id="val-ds", db_path=self.db_path)

        with self.assertRaises(ValueError):
            update_workspace_digest_schedule(ws["id"], enabled=True, recipients=[], db_path=self.db_path)
        with self.assertRaises(ValueError):
            update_workspace_digest_schedule(
                ws["id"], enabled=True, day_of_week="FUNDAY", recipients=["a@b.com"], db_path=self.db_path
            )
        with self.assertRaises(ValueError):
            update_workspace_digest_schedule(
                ws["id"], enabled=True, send_hour_utc=25, recipients=["a@b.com"], db_path=self.db_path
            )
        with self.assertRaises(ValueError):
            update_workspace_digest_schedule(
                ws["id"], enabled=True, recipients=["not-an-email"], db_path=self.db_path
            )
        with self.assertRaises(ValueError):
            too_many = [f"u{i}@agency.com" for i in range(11)]
            update_workspace_digest_schedule(ws["id"], enabled=True, recipients=too_many, db_path=self.db_path)

        saved = update_workspace_digest_schedule(
            ws["id"],
            enabled=True,
            day_of_week="wednesday",
            send_hour_utc=14,
            recipients="Founder@Acme.com, cmo@acme.com, founder@acme.com",
            include_spend_leaks=True,
            include_cap_history=True,
            include_signoffs=False,
            include_webhook_status=True,
            db_path=self.db_path,
        )
        self.assertTrue(saved["configured"])
        self.assertTrue(saved["enabled"])
        self.assertEqual(saved["day_of_week"], "WEDNESDAY")
        self.assertEqual(saved["send_hour_utc"], 14)
        self.assertEqual(saved["recipients"], ["founder@acme.com", "cmo@acme.com"])
        self.assertFalse(saved["include_signoffs"])

    def test_digest_schedule_tenant_isolation_and_zero_recipient_clone_invariant(self):
        ws_a = ensure_workspace("Client Alpha", workspace_id="ds-alpha", db_path=self.db_path)
        ws_b = ensure_workspace("Client Beta", workspace_id="ds-beta", db_path=self.db_path)

        update_workspace_digest_schedule(
            ws_a["id"],
            enabled=True,
            day_of_week="FRIDAY",
            send_hour_utc=16,
            recipients=["ceo@alpha.com"],
            db_path=self.db_path,
        )
        b_sched = get_workspace_digest_schedule(ws_b["id"], db_path=self.db_path)
        self.assertFalse(b_sched["configured"])
        self.assertEqual(b_sched["recipients"], [])

        cloned = clone_workspace_template(ws_a["id"], "Client Gamma", new_workspace_id="ds-gamma", db_path=self.db_path)
        g_sched = get_workspace_digest_schedule(cloned["workspace"]["id"], db_path=self.db_path)
        self.assertFalse(g_sched["configured"])
        self.assertEqual(g_sched["recipients"], [])

    def test_digest_schedule_preview_builds_secret_safe_boardroom_html_and_counts(self):
        ws = ensure_workspace("Boardroom Dental", workspace_id="bd-dental", currency="GBP", db_path=self.db_path)
        secret_tok = "EAA_DIGEST_NEVER_LEAK_548"
        save_workspace_integrations(
            workspace_id=ws["id"],
            instagram_account_id="178414548",
            instagram_access_token=secret_tok,
            db_path=self.db_path,
        )
        record_campaign_signoff(
            workspace_id=ws["id"],
            campaign_name="Dental Q1 Search",
            approver_name="Rajat Owner",
            approver_role="OWNER",
            db_path=self.db_path,
        )
        update_workspace_digest_schedule(
            ws["id"],
            enabled=True,
            day_of_week="MONDAY",
            send_hour_utc=8,
            recipients=["owner@dental.co.uk"],
            db_path=self.db_path,
        )
        prev = build_workspace_digest_schedule_preview(ws["id"], agency_name="GrowthOps Ltd", db_path=self.db_path)
        self.assertTrue(prev["dry_run"])
        self.assertEqual(prev["recipients_count"], 1)
        self.assertEqual(prev["guardrail_summary"]["signoffs_included"], 1)
        self.assertEqual(prev["guardrail_summary"]["default_lock"], "PAUSED/DRAFT")
        self.assertIn("<!DOCTYPE html>", prev["html"])
        self.assertIn("Boardroom Dental", prev["html"])
        self.assertIn("GrowthOps Ltd", prev["html"])
        self.assertNotIn(secret_tok, prev["html"])
        self.assertNotIn(secret_tok, json.dumps(prev))

    def test_compliance_audit_trail_embeds_digest_schedule_summary(self):
        ws = ensure_workspace("Trail Digest Co", workspace_id="tr-dig", db_path=self.db_path)
        update_workspace_digest_schedule(
            ws["id"],
            enabled=True,
            day_of_week="THURSDAY",
            send_hour_utc=11,
            recipients=["ops@trail.io", "finance@trail.io"],
            db_path=self.db_path,
        )
        trail = get_workspace_compliance_audit_trail(ws["id"], db_path=self.db_path)
        ds = trail["digest_schedule"]
        self.assertTrue(ds["enabled"])
        self.assertEqual(ds["day_of_week"], "THURSDAY")
        self.assertEqual(ds["send_hour_utc"], 11)
        self.assertEqual(ds["recipients_count"], 2)

    def test_digest_schedule_rest_api_get_put_and_preview_json_and_html(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ensure_workspace("API Digest Co", workspace_id="api-ds", db_path=self.db_path)
            client = TestClient(app)

            g0 = client.get("/workspaces/api-ds/digest-schedule")
            self.assertEqual(g0.status_code, 200)
            self.assertFalse(g0.json()["schedule"]["enabled"])
            self.assertEqual(len(g0.json()["supported_days"]), 7)

            bad = client.put(
                "/workspaces/api-ds/digest-schedule",
                json={"enabled": True, "day_of_week": "MONDAY", "recipients": ["bad-email"]},
            )
            self.assertEqual(bad.status_code, 400)

            put_ok = client.put(
                "/workspaces/api-ds/digest-schedule",
                json={
                    "enabled": True,
                    "day_of_week": "TUESDAY",
                    "send_hour_utc": 10,
                    "recipients": ["lead@apidigest.com"],
                },
            )
            self.assertEqual(put_ok.status_code, 200)
            self.assertEqual(put_ok.json()["schedule"]["day_of_week"], "TUESDAY")

            p_json = client.post(
                "/workspaces/api-ds/digest-schedule/preview",
                json={"agency_name": "StrataMark Partner"},
            )
            self.assertEqual(p_json.status_code, 200)
            self.assertTrue(p_json.json()["digest_preview"]["dry_run"])
            self.assertEqual(p_json.json()["digest_preview"]["recipients_count"], 1)

            p_html = client.post(
                "/workspaces/api-ds/digest-schedule/preview?format=html",
                json={"agency_name": "StrataMark Partner"},
            )
            self.assertEqual(p_html.status_code, 200)
            self.assertIn("text/html", p_html.headers.get("content-type", ""))
            self.assertIn("-scheduled-weekly-digest.html", p_html.headers.get("content-disposition", ""))
            self.assertIn("API Digest Co", p_html.text)

            self.assertEqual(client.get("/workspaces/missing-ds-ws/digest-schedule").status_code, 404)

    def test_digest_schedule_rest_api_enforces_api_key(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "ds-key-548"}),
        ):
            client = TestClient(app)
            self.assertEqual(client.get("/workspaces/default/digest-schedule").status_code, 401)
            self.assertEqual(
                client.put(
                    "/workspaces/default/digest-schedule",
                    json={"enabled": False, "recipients": []},
                ).status_code,
                401,
            )
            self.assertEqual(client.post("/workspaces/default/digest-schedule/preview", json={}).status_code, 401)
            ok = client.get("/workspaces/default/digest-schedule", headers={"X-API-Key": "ds-key-548"})
            self.assertEqual(ok.status_code, 200)

    def test_health_v5_48_and_openapi_reaches_40_endpoints_milestone(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.48")
        spec = client.get("/openapi.json").json()
        self.assertGreaterEqual(len(spec["paths"]), 40)
        self.assertIn("/workspaces/{workspace_id}/digest-schedule", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/digest-schedule/preview", spec["paths"])

    def test_disabled_digest_schedule_allows_empty_recipients(self):
        ws = ensure_workspace("Paused Digest Co", workspace_id="paused-ds", db_path=self.db_path)
        saved = update_workspace_digest_schedule(
            ws["id"], enabled=False, day_of_week="SUNDAY", send_hour_utc=6, recipients=[], db_path=self.db_path
        )
        self.assertTrue(saved["configured"])
        self.assertFalse(saved["enabled"])
        self.assertEqual(saved["recipients"], [])

    def test_app_py_changelog_and_readme_wired_for_v5_48_40_endpoints_330_tests(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("Weekly Executive Digest Scheduler", app_src)
        self.assertIn("update_workspace_digest_schedule", app_src)
        self.assertIn("build_workspace_digest_schedule_preview", app_src)

        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.48", chg)
        self.assertIn("330 / 330", chg)
        self.assertIn("40 (OpenAPI 3.0)", chg)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("v5.48", rd)
        self.assertIn("330 / 330", rd)
        self.assertIn("40 Endpoints", rd)


if __name__ == "__main__":
    unittest.main()
