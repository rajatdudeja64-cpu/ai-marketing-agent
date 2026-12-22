import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from api.server import app
from database.db import (
    build_signed_webhook_preview,
    clone_workspace_template,
    delete_workspace_webhook_config,
    ensure_workspace,
    get_workspace_compliance_audit_trail,
    get_workspace_webhook_config,
    update_workspace_webhook_config,
    validate_outbound_webhook_url,
    verify_outbound_webhook_signature,
)

ROOT = Path(__file__).resolve().parent.parent


class Stage546OutboundAlertWebhooksTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "webhooks_310.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_ssrf_validator_blocks_non_https_private_ips_localhost_and_creds(self):
        bad_urls = [
            "",
            "http://hooks.slack.com/services/T1/B1/X1",
            "ftp://example.com/hook",
            "https://localhost/hook",
            "https://sub.localhost/hook",
            "https://127.0.0.1/hook",
            "https://10.0.0.8/hook",
            "https://172.16.0.5/hook",
            "https://192.168.1.20/hook",
            "https://169.254.169.254/latest/meta-data/",
            "https://[::1]/hook",
            "https://metadata.google.internal/computeMetadata/v1/",
            "https://internal-redis/hook",
            "https://user:pass@hooks.slack.com/services/T1/B1/X1",
            "https://hooks.slack.com/services/bad space",
        ]
        for url in bad_urls:
            with self.assertRaises(ValueError, msg=f"Should block unsafe webhook URL: {url!r}"):
                validate_outbound_webhook_url(url)

        ok = validate_outbound_webhook_url("https://hooks.slack.com/services/T123/B456/ABCDEF")
        self.assertEqual(ok, "https://hooks.slack.com/services/T123/B456/ABCDEF")

    def test_webhook_config_encrypts_secret_at_rest_and_never_leaks_plaintext(self):
        ws = ensure_workspace("Acme Dental", workspace_id="acme-wh", db_path=self.db_path)
        raw_secret = "whsec_super_secret_signing_key_546"

        saved = update_workspace_webhook_config(
            workspace_id=ws["id"],
            endpoint_url="https://hooks.slack.com/services/T000/B000/SAFE",
            channel_type="slack",
            events=["ALERT_CRITICAL_TRIGGERED", "CAMPAIGN_LAUNCH_SIGNED_OFF"],
            signing_secret=raw_secret,
            enabled=True,
            db_path=self.db_path,
        )
        self.assertTrue(saved["configured"])
        self.assertTrue(saved["enabled"])
        self.assertTrue(saved["has_signing_secret"])
        self.assertEqual(saved["channel_type"], "slack")
        self.assertEqual(saved["signing_secret_masked"], "••••_546")

        serialized = json.dumps(saved)
        self.assertNotIn(raw_secret, serialized)
        self.assertNotIn("fernet:", serialized)

        # Updating URL without passing signing_secret preserves existing encrypted secret
        updated = update_workspace_webhook_config(
            workspace_id=ws["id"],
            endpoint_url="https://hooks.slack.com/services/T000/B000/NEW",
            channel_type="slack",
            events=["ALERT_CRITICAL_TRIGGERED"],
            signing_secret=None,
            enabled=True,
            db_path=self.db_path,
        )
        self.assertEqual(updated["signing_secret_masked"], "••••_546")

        # Auto-generates strong secret when none supplied on initial save
        ws2 = ensure_workspace("Auto Sec Co", workspace_id="auto-sec", db_path=self.db_path)
        auto_cfg = update_workspace_webhook_config(
            workspace_id=ws2["id"],
            endpoint_url="https://hooks.zapier.com/hooks/catch/123/abc/",
            channel_type="zapier",
            db_path=self.db_path,
        )
        self.assertTrue(auto_cfg["has_signing_secret"])
        self.assertTrue(auto_cfg["signing_secret_masked"].startswith("••••"))

    def test_signed_webhook_preview_formats_all_channels_and_verifies_hmac_sha256(self):
        ws = ensure_workspace("Global Agency", workspace_id="global-ag", currency="GBP", db_path=self.db_path)
        secret = "whsec_verify_hmac_256_310"

        for chan, expected_key in (
            ("slack", "blocks"),
            ("discord", "embeds"),
            ("zapier", "event"),
            ("generic", "guardrails"),
        ):
            update_workspace_webhook_config(
                workspace_id=ws["id"],
                endpoint_url=f"https://example.com/webhooks/{chan}",
                channel_type=chan,
                events=["ALERT_CRITICAL_TRIGGERED", "CAP_LIMIT_CHANGED"],
                signing_secret=secret,
                enabled=True,
                db_path=self.db_path,
            )
            preview = build_signed_webhook_preview(
                workspace_id=ws["id"],
                event_type="ALERT_CRITICAL_TRIGGERED",
                sample_payload={"spend_utilization_pct": 94.5},
                db_path=self.db_path,
            )
            self.assertTrue(preview["dry_run"])
            self.assertEqual(preview["delivery_status"], "PREVIEW_SIGNED")
            self.assertIn(expected_key, preview["payload"])

            sig_hdr = preview["headers"]["X-StrataMark-Signature"]
            ts_hdr = preview["headers"]["X-StrataMark-Timestamp"]
            raw_body = preview["canonical_body"]

            self.assertTrue(verify_outbound_webhook_signature(secret, ts_hdr, raw_body, sig_hdr))
            self.assertFalse(verify_outbound_webhook_signature(secret, ts_hdr, raw_body + " ", sig_hdr))
            self.assertFalse(verify_outbound_webhook_signature("wrong-secret-key", ts_hdr, raw_body, sig_hdr))
            self.assertNotIn(secret, json.dumps(preview))

    def test_signed_webhook_preview_redacts_sensitive_fields_in_sample_payload(self):
        ws = ensure_workspace("Redact Corp", workspace_id="redact-ws", db_path=self.db_path)
        update_workspace_webhook_config(
            workspace_id=ws["id"],
            endpoint_url="https://hooks.example.com/alerts",
            channel_type="generic",
            signing_secret="whsec_redact_test_999",
            db_path=self.db_path,
        )
        preview = build_signed_webhook_preview(
            workspace_id=ws["id"],
            event_type="WORKFLOW_BLOCKED",
            sample_payload={
                "reason": "Daily budget cap exceeded",
                "api_key": "SUPER_LEAKY_API_KEY",
                "instagram_token": "EAAB_NEVER_SHOW",
            },
            db_path=self.db_path,
        )
        dumped = json.dumps(preview)
        self.assertIn("Daily budget cap exceeded", dumped)
        self.assertNotIn("SUPER_LEAKY_API_KEY", dumped)
        self.assertNotIn("EAAB_NEVER_SHOW", dumped)
        self.assertEqual(preview["payload"]["data"]["api_key"], "[REDACTED]")

    def test_webhook_tenant_isolation_and_zero_credential_clone_invariant(self):
        ws_a = ensure_workspace("Tenant Alpha", workspace_id="tenant-a", db_path=self.db_path)
        ws_b = ensure_workspace("Tenant Beta", workspace_id="tenant-b", db_path=self.db_path)

        update_workspace_webhook_config(
            workspace_id=ws_a["id"],
            endpoint_url="https://hooks.slack.com/services/ALPHA/1/2",
            channel_type="slack",
            signing_secret="whsec_alpha_only_secret",
            db_path=self.db_path,
        )
        cfg_b = get_workspace_webhook_config(ws_b["id"], db_path=self.db_path)
        self.assertFalse(cfg_b["configured"])
        self.assertEqual(cfg_b["endpoint_url"], "")

        # Cloning workspace A into workspace C must NEVER copy outbound webhooks or signing secrets
        cloned = clone_workspace_template(
            source_workspace_id=ws_a["id"],
            new_name="Cloned Tenant Gamma",
            new_workspace_id="tenant-c",
            db_path=self.db_path,
        )
        cfg_c = get_workspace_webhook_config(cloned["workspace"]["id"], db_path=self.db_path)
        self.assertFalse(cfg_c["configured"])
        self.assertFalse(cfg_c["has_signing_secret"])

        # Deleting B does not affect A
        self.assertFalse(delete_workspace_webhook_config(ws_b["id"], db_path=self.db_path))
        self.assertTrue(get_workspace_webhook_config(ws_a["id"], db_path=self.db_path)["configured"])

    def test_compliance_audit_trail_embeds_secret_safe_outbound_webhook_posture(self):
        ws = ensure_workspace("Compliant Co", workspace_id="comp-wh", db_path=self.db_path)
        sec = "whsec_compliance_never_leak_777"
        update_workspace_webhook_config(
            workspace_id=ws["id"],
            endpoint_url="https://discord.com/api/webhooks/123456/secret-token-part",
            channel_type="discord",
            events=["ALERT_CRITICAL_TRIGGERED", "EMERGENCY_STOP_TRIGGERED"],
            signing_secret=sec,
            enabled=True,
            db_path=self.db_path,
        )
        trail = get_workspace_compliance_audit_trail(ws["id"], db_path=self.db_path)
        ow = trail["outbound_webhook"]
        self.assertTrue(ow["configured"])
        self.assertTrue(ow["enabled"])
        self.assertEqual(ow["channel_type"], "discord")
        self.assertEqual(ow["events_count"], 2)
        self.assertTrue(ow["signing_secret_configured"])

        trail_json = json.dumps(trail)
        self.assertNotIn(sec, trail_json)
        self.assertNotIn("secret-token-part", trail_json)
        self.assertNotIn("fernet:", trail_json)

    def test_webhooks_rest_api_full_lifecycle_and_ssrf_rejection(self):
        with mock.patch("api.server.get_default_db_path", return_value=self.db_path):
            ensure_workspace("API Webhook Clinic", workspace_id="api-wh", db_path=self.db_path)
            client = TestClient(app)

            # Initial GET returns unconfigured state
            g0 = client.get("/workspaces/api-wh/webhooks")
            self.assertEqual(g0.status_code, 200)
            self.assertFalse(g0.json()["webhook"]["configured"])

            # Test before configuring returns 400
            t0 = client.post("/workspaces/api-wh/webhooks/test", json={"event_type": "ALERT_CRITICAL_TRIGGERED"})
            self.assertEqual(t0.status_code, 400)

            # SSRF URL rejected with 400
            bad = client.put(
                "/workspaces/api-wh/webhooks",
                json={"endpoint_url": "https://169.254.169.254/latest/meta-data/", "channel_type": "generic"},
            )
            self.assertEqual(bad.status_code, 400)

            # Valid PUT saves encrypted secret and returns masked view
            put_res = client.put(
                "/workspaces/api-wh/webhooks",
                json={
                    "endpoint_url": "https://hooks.slack.com/services/T11/B22/C33",
                    "channel_type": "slack",
                    "events": ["ALERT_CRITICAL_TRIGGERED", "CAMPAIGN_LAUNCH_SIGNED_OFF"],
                    "signing_secret": "whsec_rest_api_secret_546",
                    "enabled": True,
                },
            )
            self.assertEqual(put_res.status_code, 200)
            wh = put_res.json()["webhook"]
            self.assertTrue(wh["configured"])
            self.assertEqual(wh["signing_secret_masked"], "••••_546")
            self.assertNotIn("whsec_rest_api_secret_546", put_res.text)

            # POST /test returns valid HMAC-SHA256 signed dry-run payload
            t1 = client.post(
                "/workspaces/api-wh/webhooks/test",
                json={"event_type": "CAMPAIGN_LAUNCH_SIGNED_OFF", "sample_payload": {"campaign": "Dental Search"}},
            )
            self.assertEqual(t1.status_code, 200)
            td = t1.json()["test_delivery"]
            self.assertTrue(td["dry_run"])
            self.assertTrue(
                verify_outbound_webhook_signature(
                    "whsec_rest_api_secret_546",
                    td["headers"]["X-StrataMark-Timestamp"],
                    td["canonical_body"],
                    td["headers"]["X-StrataMark-Signature"],
                )
            )

            # DELETE removes webhook
            d1 = client.delete("/workspaces/api-wh/webhooks")
            self.assertEqual(d1.status_code, 200)
            self.assertTrue(d1.json()["deleted"])
            self.assertFalse(client.get("/workspaces/api-wh/webhooks").json()["webhook"]["configured"])

            # Unknown workspace returns 404
            self.assertEqual(client.get("/workspaces/nonexistent-ws/webhooks").status_code, 404)

    def test_webhooks_rest_api_enforces_api_key_when_configured(self):
        with (
            mock.patch("api.server.get_default_db_path", return_value=self.db_path),
            mock.patch.dict(os.environ, {"STRATAMARK_API_KEY": "wh-key-546"}),
        ):
            client = TestClient(app)
            self.assertEqual(client.get("/workspaces/default/webhooks").status_code, 401)
            self.assertEqual(
                client.put("/workspaces/default/webhooks", json={"endpoint_url": "https://example.com/hook"}).status_code,
                401,
            )
            self.assertEqual(client.post("/workspaces/default/webhooks/test", json={}).status_code, 401)
            self.assertEqual(client.delete("/workspaces/default/webhooks").status_code, 401)

            ok = client.get("/workspaces/default/webhooks", headers={"X-API-Key": "wh-key-546"})
            self.assertEqual(ok.status_code, 200)

    def test_health_v5_46_and_openapi_documents_37_paths(self):
        client = TestClient(app)
        self.assertEqual(client.get("/health").json()["version"], "5.46")
        spec = client.get("/openapi.json").json()
        self.assertGreaterEqual(len(spec["paths"]), 37)
        self.assertIn("/workspaces/{workspace_id}/webhooks", spec["paths"])
        self.assertIn("/workspaces/{workspace_id}/webhooks/test", spec["paths"])
        for method in ("get", "put", "delete"):
            self.assertIn(method, spec["paths"]["/workspaces/{workspace_id}/webhooks"])

    def test_app_ui_integrations_changelog_and_readme_wired_for_v5_46_310_tests(self):
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("Outbound Alert Webhooks Studio", app_src)
        self.assertIn("update_workspace_webhook_config", app_src)
        self.assertIn("build_signed_webhook_preview", app_src)

        integ_html = (ROOT / "docs" / "integrations.html").read_text(encoding="utf-8")
        self.assertIn('data-tab="webhooks"', integ_html)
        self.assertIn("/workspaces/default/webhooks", integ_html)

        chg = (ROOT / "docs" / "changelog.html").read_text(encoding="utf-8")
        self.assertIn("v5.46", chg)
        self.assertIn("310 / 310", chg)
        self.assertIn("37 (OpenAPI 3.0)", chg)

        rd = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("v5.46", rd)
        self.assertIn("310 / 310", rd)
        self.assertIn("37 Endpoints", rd)


if __name__ == "__main__":
    unittest.main()
