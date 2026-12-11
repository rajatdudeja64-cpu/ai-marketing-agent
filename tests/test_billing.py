import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from api.server import app
from database import billing, db
from safety import guardrails


class BillingWebhookTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.log_path = Path(self._tmp.name) / "activity_log.jsonl"
        self.db_path = self.log_path.with_name("marketing_agent.db")
        self._log_patcher = mock.patch.object(guardrails, "LOG_FILE", self.log_path)
        self._log_patcher.start()
        self.client = TestClient(app)

    def tearDown(self):
        self._log_patcher.stop()
        self._tmp.cleanup()

    def test_public_pricing_endpoint_returns_all_tiers(self):
        r = self.client.get("/pricing")
        self.assertEqual(r.status_code, 200)
        plans = r.json()["plans"]
        tiers = [p["tier"] for p in plans]
        self.assertEqual(tiers, ["FREE", "PRO", "AGENCY"])
        for plan in plans:
            for key in ("price_usd", "price_gbp", "price_eur", "price_inr"):
                self.assertIn(key, plan)

    def test_signed_billing_webhook_upgrades_idempotently_and_handles_refund(self):
        ws = db.ensure_workspace("Bright Bakery", plan_tier="FREE", db_path=self.db_path)
        wid = ws["id"]
        secret = "whsec_test_stratamark_2026"

        payload = {
            "event_id": "evt_pay_001",
            "workspace_id": wid,
            "plan_tier": "PRO",
            "status": "PAID",
            "provider": "razorpay",
            "amount_minor": 199900,
            "currency": "INR",
        }
        raw_bytes = json.dumps(payload).encode("utf-8")
        good_sig = billing.compute_webhook_signature(raw_bytes, secret)

        with mock.patch.dict("os.environ", {"BILLING_WEBHOOK_SECRET": secret}):
            # Bad signature rejected with 401
            r_bad = self.client.post(
                "/billing/webhook",
                content=raw_bytes,
                headers={"Content-Type": "application/json", "X-Webhook-Signature": "deadbeef"},
            )
            self.assertEqual(r_bad.status_code, 401)

            # Valid HMAC signature upgrades workspace FREE (10) -> PRO (100)
            r_ok = self.client.post(
                "/billing/webhook",
                content=raw_bytes,
                headers={"Content-Type": "application/json", "X-Razorpay-Signature": good_sig},
            )
            self.assertEqual(r_ok.status_code, 200)
            self.assertTrue(r_ok.json()["processed"])
            self.assertEqual(r_ok.json()["workspace"]["plan_tier"], "PRO")
            self.assertEqual(r_ok.json()["workspace"]["monthly_run_limit"], 100)

            # Duplicate replay of exact same event_id is idempotent
            r_dup = self.client.post(
                "/billing/webhook",
                content=raw_bytes,
                headers={"Content-Type": "application/json", "X-Webhook-Signature": good_sig},
            )
            self.assertEqual(r_dup.status_code, 200)
            self.assertTrue(r_dup.json()["already_processed"])

            # Refund webhook safely downgrades back to FREE (10)
            refund_payload = {
                "event_id": "evt_ref_002",
                "workspace_id": wid,
                "plan_tier": "PRO",
                "status": "REFUNDED",
                "provider": "razorpay",
                "amount_minor": 199900,
                "currency": "INR",
            }
            refund_bytes = json.dumps(refund_payload).encode("utf-8")
            refund_sig = billing.compute_webhook_signature(refund_bytes, secret)
            r_ref = self.client.post(
                "/billing/webhook",
                content=refund_bytes,
                headers={"Content-Type": "application/json", "X-Webhook-Signature": refund_sig},
            )
            self.assertEqual(r_ref.status_code, 200)
            self.assertEqual(r_ref.json()["workspace"]["plan_tier"], "FREE")
            self.assertEqual(r_ref.json()["workspace"]["monthly_run_limit"], 10)

        # Billing history endpoint shows both receipts cleanly
        r_hist = self.client.get(f"/workspaces/{wid}/billing")
        self.assertEqual(r_hist.status_code, 200)
        self.assertEqual(len(r_hist.json()["billing_events"]), 2)


if __name__ == "__main__":
    unittest.main()
