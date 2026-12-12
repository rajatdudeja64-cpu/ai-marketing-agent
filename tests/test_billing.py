import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from api.server import app
from database import auth, billing, db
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

    def test_native_lemonsqueezy_webhook_upgrades_and_refunds(self):
        ws = db.ensure_workspace("London Roast", plan_tier="FREE", db_path=self.db_path)
        wid = ws["id"]
        secret = "ls_whsec_global_2026"

        ls_payload = {
            "meta": {
                "event_name": "order_created",
                "custom_data": {"workspace_id": wid, "plan_tier": "PRO"},
            },
            "data": {
                "id": "991042",
                "attributes": {
                    "total": 2400,
                    "currency": "USD",
                    "first_order_item": {"product_name": "StrataMark Pro Growth"},
                },
            },
        }
        raw = json.dumps(ls_payload).encode("utf-8")
        sig = billing.compute_webhook_signature(raw, secret)

        with mock.patch.dict("os.environ", {"BILLING_WEBHOOK_SECRET": secret}):
            r_bad = self.client.post(
                "/billing/webhook",
                content=raw,
                headers={"Content-Type": "application/json", "X-Signature": "bad-sig"},
            )
            self.assertEqual(r_bad.status_code, 401)

            r_ok = self.client.post(
                "/billing/webhook",
                content=raw,
                headers={"Content-Type": "application/json", "X-Signature": sig},
            )
            self.assertEqual(r_ok.status_code, 200)
            self.assertTrue(r_ok.json()["processed"])
            self.assertEqual(r_ok.json()["workspace"]["plan_tier"], "PRO")
            self.assertEqual(r_ok.json()["workspace"]["monthly_run_limit"], 100)

            # Refund payload downgrades cleanly back to FREE
            ls_refund = {
                "meta": {
                    "event_name": "order_refunded",
                    "custom_data": {"workspace_id": wid},
                },
                "data": {
                    "id": "991042",
                    "attributes": {
                        "total": 2400,
                        "currency": "USD",
                        "product_name": "StrataMark Pro Growth",
                    },
                },
            }
            ref_raw = json.dumps(ls_refund).encode("utf-8")
            ref_sig = billing.compute_webhook_signature(ref_raw, secret)
            r_ref = self.client.post(
                "/billing/webhook",
                content=ref_raw,
                headers={"Content-Type": "application/json", "X-Signature": ref_sig},
            )
            self.assertEqual(r_ref.status_code, 200)
            self.assertEqual(r_ref.json()["workspace"]["plan_tier"], "FREE")

    def test_native_stripe_and_razorpay_webhooks(self):
        ws_us = db.ensure_workspace("Austin Digital", plan_tier="FREE", db_path=self.db_path)
        ws_in = db.ensure_workspace("Jaipur Crafts", plan_tier="FREE", db_path=self.db_path)
        secret = "whsec_multi_gateway_2026"

        stripe_payload = {
            "id": "evt_stripe_101",
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "id": "cs_live_101",
                    "client_reference_id": ws_us["id"],
                    "amount_total": 6200,
                    "currency": "gbp",
                    "metadata": {"plan_tier": "AGENCY"},
                }
            },
        }
        s_raw = json.dumps(stripe_payload).encode("utf-8")
        s_sig = billing.compute_stripe_signature(s_raw, secret, timestamp=1765550000)

        rzp_payload = {
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_Rzp12345",
                        "amount": 199900,
                        "currency": "INR",
                        "notes": {"workspace_id": ws_in["id"], "plan_tier": "PRO"},
                    }
                }
            },
        }
        r_raw = json.dumps(rzp_payload).encode("utf-8")
        r_sig = billing.compute_webhook_signature(r_raw, secret)

        with mock.patch.dict("os.environ", {"BILLING_WEBHOOK_SECRET": secret}):
            r_s_bad = self.client.post(
                "/billing/webhook",
                content=s_raw,
                headers={"Content-Type": "application/json", "Stripe-Signature": "t=123,v1=wrong"},
            )
            self.assertEqual(r_s_bad.status_code, 401)

            r_s = self.client.post(
                "/billing/webhook",
                content=s_raw,
                headers={"Content-Type": "application/json", "Stripe-Signature": s_sig},
            )
            self.assertEqual(r_s.status_code, 200)
            self.assertEqual(r_s.json()["workspace"]["plan_tier"], "AGENCY")
            self.assertEqual(r_s.json()["workspace"]["monthly_run_limit"], 500)

            r_rzp = self.client.post(
                "/billing/webhook",
                content=r_raw,
                headers={"Content-Type": "application/json", "X-Razorpay-Signature": r_sig},
            )
            self.assertEqual(r_rzp.status_code, 200)
            self.assertEqual(r_rzp.json()["workspace"]["plan_tier"], "PRO")

    def test_native_dodo_payments_standard_webhook_and_email_fallback(self):
        # Standard Webhooks base64 whsec_ secret format used by Dodo Payments
        secret = "whsec_U3RyYXRhTWFya0RvZG9UZXN0U2VjcmV0MjAyNg=="
        user = auth.register_user(
            email="alex@nygrowth.us",
            password="StrongPassword!1",
            full_name="Alex Mercer",
            business_name="NY Growth Lab",
            plan_tier="FREE",
            db_path=self.db_path,
        )
        wid = user["workspace_id"]

        # Test 1: payment.succeeded with explicit metadata.workspace_id & plan_tier
        dodo_payload = {
            "livemode": False,
            "business_id": "bus_stratamark_01",
            "type": "payment.succeeded",
            "timestamp": "2026-12-12T16:40:00Z",
            "data": {
                "payload_type": "Payment",
                "payment_id": "pay_dodo_001",
                "total_amount": 2400,
                "currency": "USD",
                "status": "succeeded",
                "metadata": {"workspace_id": wid, "plan_tier": "PRO"},
                "customer": {"email": "alex@nygrowth.us", "name": "Alex Mercer"},
            },
        }
        raw = json.dumps(dodo_payload).encode("utf-8")
        wh_id = "msg_dodo_001"
        wh_ts = "1765557600"
        wh_sig = billing.compute_standard_webhook_signature(raw, secret, wh_id, wh_ts)

        with mock.patch.dict("os.environ", {"BILLING_WEBHOOK_SECRET": secret}):
            # Wrong signature rejected with 401
            r_bad = self.client.post(
                "/billing/webhook",
                content=raw,
                headers={
                    "Content-Type": "application/json",
                    "webhook-id": wh_id,
                    "webhook-timestamp": wh_ts,
                    "webhook-signature": "v1,invalidbase64==",
                },
            )
            self.assertEqual(r_bad.status_code, 401)

            # Valid Standard Webhooks signature upgrades FREE -> PRO (100 runs)
            r_ok = self.client.post(
                "/billing/webhook",
                content=raw,
                headers={
                    "Content-Type": "application/json",
                    "webhook-id": wh_id,
                    "webhook-timestamp": wh_ts,
                    "webhook-signature": wh_sig,
                },
            )
            self.assertEqual(r_ok.status_code, 200)
            self.assertTrue(r_ok.json()["processed"])
            self.assertEqual(r_ok.json()["workspace"]["plan_tier"], "PRO")
            self.assertEqual(r_ok.json()["workspace"]["monthly_run_limit"], 100)

            # Test 2: Email-fallback lookup (no metadata_workspace_id) upgrades to AGENCY by $79 amount
            dodo_agency = {
                "livemode": False,
                "business_id": "bus_stratamark_01",
                "type": "subscription.active",
                "timestamp": "2026-12-12T16:45:00Z",
                "data": {
                    "payload_type": "Subscription",
                    "subscription_id": "sub_dodo_790",
                    "recurring_pre_tax_amount": 7900,
                    "currency": "USD",
                    "metadata": {},
                    "customer": {"email": "alex@nygrowth.us"},
                },
            }
            raw2 = json.dumps(dodo_agency).encode("utf-8")
            sig2 = billing.compute_standard_webhook_signature(raw2, secret, "msg_dodo_002", "1765557900")
            r_ag = self.client.post(
                "/billing/webhook",
                content=raw2,
                headers={
                    "Content-Type": "application/json",
                    "webhook-id": "msg_dodo_002",
                    "webhook-timestamp": "1765557900",
                    "webhook-signature": sig2,
                },
            )
            self.assertEqual(r_ag.status_code, 200)
            self.assertEqual(r_ag.json()["workspace"]["plan_tier"], "AGENCY")
            self.assertEqual(r_ag.json()["workspace"]["monthly_run_limit"], 500)

    def test_build_checkout_url_injects_workspace_id_per_gateway(self):
        with mock.patch.dict(
            "os.environ",
            {
                "PRO_CHECKOUT_URL": '"https://test.checkout.dodopayments.com/buy/pdt_pro_123"',
                "AGENCY_CHECKOUT_URL": "https://buy.stripe.com/test_xyz",
                "PRO_CHECKOUT_URL_INR": "https://rzp.io/l/stratamark-pro",
            },
        ):
            dodo_url = billing.build_checkout_url("PRO", "london-roast", user_email="founder@roast.co.uk")
            self.assertIn("metadata_workspace_id=london-roast", dodo_url)
            self.assertIn("metadata_plan_tier=PRO", dodo_url)
            self.assertIn("email=founder%40roast.co.uk", dodo_url)
            self.assertIn("redirect_url=https%3A%2F%2Fstratamark-ai.streamlit.app", dodo_url)

            st_url = billing.build_checkout_url("AGENCY", "austin-digital", user_email="ceo@austin.io")
            self.assertIn("client_reference_id=austin-digital", st_url)
            self.assertIn("prefilled_email=ceo%40austin.io", st_url)

            in_url = billing.build_checkout_url("PRO", "jaipur-crafts", region="INDIA")
            self.assertIn("workspace_id=jaipur-crafts", in_url)
            self.assertIn("plan_tier=PRO", in_url)


if __name__ == "__main__":
    unittest.main()
