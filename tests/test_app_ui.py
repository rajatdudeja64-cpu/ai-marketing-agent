import tempfile
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

from agents import ads_agent, content_agent, research_agent, strategy_agent
from agents.strategy_presets import BUSINESS_PROFILES, MARKETING_STRATEGIES
from safety import guardrails

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


class StreamlitAppTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.log_path = Path(self._tmp.name) / "activity_log.jsonl"
        self._patcher = mock.patch.object(guardrails, "LOG_FILE", self.log_path)
        self._patcher.start()

    def tearDown(self):
        self._patcher.stop()
        self._tmp.cleanup()

    def test_initial_render_and_strategy_switching(self):
        at = AppTest.from_file(APP_PATH, default_timeout=10)
        at.run()
        self.assertEqual(len(at.exception), 0)
        self.assertEqual(at.session_state["profile_choice"], "StrataMark AI")
        self.assertEqual(at.session_state["biz_name"], "StrataMark AI")
        self.assertEqual(at.session_state["strategy_choice"], MARKETING_STRATEGIES[0]["name"])
        self.assertEqual(at.session_state["cfg_google_share"], MARKETING_STRATEGIES[0]["google_ads_share"])

        # Switch to a different preset within OmniAssist AI
        target = MARKETING_STRATEGIES[2]
        at.sidebar.radio[0].set_value(target["name"]).run()
        self.assertEqual(len(at.exception), 0)
        self.assertEqual(at.session_state["cfg_google_share"], target["google_ads_share"])
        self.assertEqual(at.session_state["cfg_offer"], target["offer"])

        # Switch business profile to Milkbasket (Demo) and verify defaults + strategies swap cleanly
        milk = BUSINESS_PROFILES[1]
        at.sidebar.selectbox(key="profile_choice").set_value(milk["id"]).run()
        self.assertEqual(len(at.exception), 0)
        self.assertEqual(at.session_state["biz_name"], "Milkbasket")
        self.assertEqual(at.session_state["strategy_choice"], milk["strategies"][0]["name"])
        self.assertEqual(at.session_state["ads_final_url"], "https://www.milkbasket.com")

    def test_workflow_submission_renders_all_tabs(self):
        def fake_ask(prompt):
            if "Strategy Agent" in prompt:
                return {
                    "strategy_name": "Morning Habit Acquisition",
                    "positioning": "Fresh milk by 7 AM.",
                    "target_persona": "Working households in Delhi NCR",
                    "offer": "Free 7-day delivery",
                    "tone": "Direct",
                    "primary_channel": "Google Search",
                    "google_ads_monthly_budget": 14000,
                    "instagram_monthly_budget": 6000,
                    "core_steps": ["Bid on search", "Run 7-day trial", "Retarget day 5"],
                }
            if "Research Agent" in prompt:
                return {
                    "high_intent_keywords": [
                        {"keyword": "daily milk delivery", "match_type": "Exact"},
                        {"keyword": "milk subscription delhi", "match_type": "Phrase"},
                    ],
                    "negative_keywords": ["dairy jobs", "milk recipe"],
                    "target_locations": ["Gurugram", "Noida"],
                    "audience_interests": ["Fresh groceries"],
                }
            return {
                "google_ads_headlines": ["Fresh 7 AM Milk", "Free 7-Day Trial", "Order By Midnight"],
                "google_ads_descriptions": [
                    "Order fresh milk by midnight and get doorstep delivery before 7 AM.",
                    "Subscribe once and skip daily reorders across Delhi NCR.",
                ],
                "instagram_posts": [
                    {
                        "format": "Reel",
                        "visual_idea": "7 AM doorstep crate",
                        "caption": "Fresh milk before breakfast.",
                        "hashtags": ["#Milkbasket", "#DelhiNCR"],
                    }
                ],
            }

        at = AppTest.from_file(APP_PATH, default_timeout=10)
        at.run()
        with mock.patch.object(strategy_agent, "ask_gemini_json", side_effect=fake_ask), \
             mock.patch.object(research_agent, "ask_gemini_json", side_effect=fake_ask), \
             mock.patch.object(content_agent, "ask_gemini_json", side_effect=fake_ask):
            at.button[0].click().run()

        self.assertEqual(len(at.exception), 0)
        self.assertFalse(at.session_state["last_result"]["blocked"])
        tab_labels = [t.label for t in at.tabs]
        for expected_tab in ("1. Strategy", "2. Keywords & Audience", "3. Ads & Instagram", "4. Launch to Google Ads", "5. Publish to Instagram"):
            self.assertIn(expected_tab, tab_labels)
        self.assertEqual(len(at.tabs), 11)
        self.assertEqual(len(at.error), 0)
        self.assertTrue(any("1-Click Client Export Pack" in e.label for e in at.expander))

    def test_emergency_stop_blocks_workflow(self):
        at = AppTest.from_file(APP_PATH, default_timeout=10)
        at.run()
        at.sidebar.toggle[0].set_value(True).run()
        at.button[0].click().run()
        self.assertEqual(len(at.exception), 0)
        self.assertTrue(at.session_state["last_result"]["blocked"])
        self.assertTrue(any("Emergency Stop" in e.value for e in at.error))

    def test_refresh_live_campaigns_renders_dataframe(self):
        sample_rows = [
            {
                "Campaign ID": "24554585401",
                "Campaign Name": "Milkbasket - Morning Habit - AI Search",
                "Status": "PAUSED",
                "Channel": "SEARCH",
                "Daily Budget": "466.67",
                "Impressions (30d)": 0,
                "Clicks (30d)": 0,
                "Cost (30d)": "0.00",
            }
        ]
        at = AppTest.from_file(APP_PATH, default_timeout=10)
        at.run()
        with mock.patch.object(ads_agent, "list_campaigns", return_value=[]):
            pass
        at.session_state["live_campaigns"] = sample_rows
        at.run()
        self.assertEqual(len(at.exception), 0)
        self.assertEqual(len(at.dataframe), 1)

    def test_instagram_overview_renders_profile_and_posts(self):
        at = AppTest.from_file(APP_PATH, default_timeout=10)
        at.run()
        at.session_state["instagram_overview"] = {
            "profile": {
                "id": "17841463635019567",
                "username": "omniassist_ai",
                "name": "OmniAssist AI",
                "biography": "Personal AI Assistant",
                "followers_count": 9935,
                "follows_count": 10,
                "media_count": 1,
            },
            "recent_media": [
                {
                    "Media ID": "1",
                    "Type": "IMAGE",
                    "Caption": "Hello world",
                    "Likes": 50,
                    "Comments": 5,
                    "Timestamp": "2026-11-30T00:00:00+0000",
                    "Permalink": "https://www.instagram.com/p/test/",
                }
            ],
        }
        at.run()
        self.assertEqual(len(at.exception), 0)
        self.assertEqual(len(at.dataframe), 1)
        self.assertTrue(any("omniassist_ai" in m.value for m in at.markdown))

    def test_analytics_report_renders_health_score_and_recommendations(self):
        at = AppTest.from_file(APP_PATH, default_timeout=10)
        at.run()
        at.session_state["analytics_report"] = {
            "snapshot": {},
            "analysis": {
                "executive_summary": "Ready to scale posting cadence on @omniassist_ai.",
                "health_score": 78,
                "top_wins": ["Strong initial follower base"],
                "priority_recommendations": [
                    {
                        "Channel": "Instagram",
                        "Priority": "High",
                        "Recommended Action": "Publish 3 weekly Reels",
                        "Expected Impact": "Higher engagement",
                        "Requires Approval": "Yes",
                    }
                ],
                "next_7_day_checklist": ["Approve 1 Instagram post in Tab 5"],
            },
        }
        at.run()
        self.assertEqual(len(at.exception), 0)
        self.assertEqual(len(at.dataframe), 1)
        self.assertTrue(any("78 / 100" in m.value for m in at.metric))

    def test_admin_passcode_locks_dashboard_until_unlocked(self):
        with mock.patch.dict("os.environ", {"APP_PASSCODE": "secret-123"}):
            at = AppTest.from_file(APP_PATH, default_timeout=10)
            at.run()
            self.assertEqual(len(at.exception), 0)
            # Locked: sidebar controls must not render yet, and customer signup welcomes visitors first
            self.assertEqual(len(at.sidebar.radio), 0)
            self.assertTrue(any("Launch Your Free Cloud Workspace" in t.value for t in at.title))

            # Wrong passcode shows error and stays locked (button 2 = Admin Unlock)
            at.text_input(key="admin_passcode_input").set_value("wrong")
            at.button[2].click().run()
            self.assertTrue(any("Incorrect passcode" in e.value for e in at.error))
            self.assertEqual(len(at.sidebar.radio), 0)

            # Correct passcode unlocks full Control Center
            at.text_input(key="admin_passcode_input").set_value("secret-123")
            at.button[2].click().run()
            self.assertEqual(len(at.exception), 0)
            self.assertGreaterEqual(len(at.sidebar.radio), 1)
            self.assertEqual(at.session_state["auth_role"], "ADMIN")

    def test_customer_signup_enters_isolated_workspace_with_admin_controls_disabled(self):
        with mock.patch.dict("os.environ", {"APP_PASSCODE": "secret-123"}):
            at = AppTest.from_file(APP_PATH, default_timeout=10)
            at.run()
            self.assertEqual(len(at.exception), 0)

            at.text_input(key="cust_reg_name").set_value("Priya Verma")
            at.text_input(key="cust_reg_biz").set_value("Bloom Florals")
            at.text_input(key="cust_reg_email").set_value("priya@bloomflorals.in")
            at.text_input(key="cust_reg_pass").set_value("StrongPass!99")
            # Submit the first form button (0=Create Free Account, 1=Customer Sign In, 2=Admin Unlock)
            at.button[0].click().run()

            self.assertEqual(len(at.exception), 0)
            self.assertEqual(at.session_state["auth_role"], "CUSTOMER")
            self.assertNotEqual(at.session_state["active_workspace_id"], "ws_stratamark_default")
            self.assertTrue(any("Bloom Florals" in info.value for info in at.sidebar.info))
            # Live Google Ads and Instagram refresh buttons must be disabled for CUSTOMER role
            refresh_btns = [
                b for b in at.button
                if "Refresh Live Campaigns" in b.label or "Refresh Instagram Profile" in b.label
            ]
            self.assertEqual(len(refresh_btns), 2)
            self.assertTrue(all(b.disabled for b in refresh_btns))

    def test_admin_create_workspace_switches_without_widget_error(self):
        at = AppTest.from_file(APP_PATH, default_timeout=10)
        at.run()
        self.assertEqual(len(at.exception), 0)

        at.sidebar.text_input(key="new_ws_name").set_value("London Test Studio")
        at.sidebar.selectbox(key="new_ws_plan").set_value("FREE")
        at.sidebar.button(key="create_ws_btn").click().run()

        self.assertEqual(len(at.exception), 0)
        self.assertEqual(at.session_state["active_workspace_id"], "london-test-studio")

    def test_customer_connects_encrypted_google_ads_vault_and_unlocks_read_only_sync(self):
        with mock.patch.dict("os.environ", {"APP_PASSCODE": "secret-123"}):
            at = AppTest.from_file(APP_PATH, default_timeout=10)
            at.run()
            self.assertEqual(len(at.exception), 0)

            at.text_input(key="cust_reg_name").set_value("Alex Morgan")
            at.text_input(key="cust_reg_biz").set_value("Apex SaaS UK")
            at.text_input(key="cust_reg_email").set_value("alex@apexsaas.co.uk")
            at.text_input(key="cust_reg_pass").set_value("StrongPass!99")
            # Submit Create Free Account button (Tab 1, left column)
            at.button[0].click().run()
            self.assertEqual(len(at.exception), 0)
            self.assertEqual(at.session_state["auth_role"], "CUSTOMER")

            # Initially Google Ads Refresh is disabled until customer saves own credentials
            self.assertEqual(at.session_state["biz_currency"], "USD")
            self.assertEqual(at.session_state["biz_budget"], 2000)
            self.assertTrue(any("Quick-Start Onboarding Checklist (0 / 4 Complete)" in e.label for e in at.expander))

            gads_btn_before = next(b for b in at.button if "Refresh Live Campaigns" in b.label)
            self.assertTrue(gads_btn_before.disabled)

            # Save encrypted Google Ads credentials in sidebar vault
            raw_token = "ya29.CUSTOMER_PRIVATE_TOKEN_8844"
            at.sidebar.text_input(key="cust_vault_gads_cid").set_value("987-654-3210")
            at.sidebar.text_input(key="cust_vault_gads_tok").set_value(raw_token)
            at.sidebar.button(key="cust_vault_gads_save_btn").click().run()
            self.assertEqual(len(at.exception), 0)

            # Read-only Google Ads sync unlocks and onboarding checklist advances to 1 / 4; plaintext never shown
            self.assertTrue(any("Quick-Start Onboarding Checklist (1 / 4 Complete)" in e.label for e in at.expander))
            gads_btn_after = next(b for b in at.button if "Refresh Live Campaigns" in b.label)
            self.assertFalse(gads_btn_after.disabled)
            success_msgs = [s.value for s in at.sidebar.success]
            self.assertTrue(any("987-654-3210" in m and "••••8844" in m for m in success_msgs))
            self.assertFalse(any(raw_token in m for m in success_msgs))

            # Disconnect locks it back cleanly
            at.sidebar.button(key="cust_vault_gads_clear_btn").click().run()
            self.assertEqual(len(at.exception), 0)
            gads_btn_disconnected = next(b for b in at.button if "Refresh Live Campaigns" in b.label)
            self.assertTrue(gads_btn_disconnected.disabled)

    def test_spend_leak_auditor_runs_and_displays_waste_metrics(self):
        at = AppTest.from_file(APP_PATH, default_timeout=10)
        at.run()
        self.assertEqual(len(at.exception), 0)
        at.button(key="run_spend_audit_btn").click().run()
        self.assertEqual(len(at.exception), 0)
        report = at.session_state["spend_leak_audit"]
        self.assertGreater(report["estimated_monthly_waste"], 0)
        self.assertGreaterEqual(len(report["flagged_keywords"]), 2)
        self.assertTrue(any("Ad Efficiency Score" in m.label for m in at.metric))

    def test_viewer_role_is_read_only_and_cannot_run_workflow_or_manage_team(self):
        from database import auth

        db_path = self.log_path.with_name("marketing_agent.db")
        owner = auth.register_user(
            email="agency.owner@test.co",
            password="OwnerPass!123",
            full_name="Agency Owner",
            business_name="Client Agency",
            plan_tier="AGENCY",
            db_path=db_path,
        )
        auth.invite_workspace_member(
            workspace_id=owner["workspace_id"],
            email="client.viewer@test.co",
            full_name="Client Viewer",
            password="ViewerPass!123",
            role="VIEWER",
            db_path=db_path,
        )

        with mock.patch.dict("os.environ", {"APP_PASSCODE": "secret-123"}):
            at = AppTest.from_file(APP_PATH, default_timeout=10)
            at.run()
            self.assertEqual(len(at.exception), 0)
            at.text_input(key="cust_login_email").set_value("client.viewer@test.co")
            at.text_input(key="cust_login_pass").set_value("ViewerPass!123")
            at.button[1].click().run()

            self.assertEqual(len(at.exception), 0)
            self.assertEqual(at.session_state["auth_user"]["role"], "VIEWER")
            run_btn = next(b for b in at.button if "Run Multi-Agent Workflow" in b.label)
            self.assertTrue(run_btn.disabled)
            self.assertFalse(any("Team Members & Roles" in e.label for e in at.sidebar.expander))
            self.assertTrue(any("VIEWER (read-only)" in i.value for i in at.info))


if __name__ == "__main__":
    unittest.main()
