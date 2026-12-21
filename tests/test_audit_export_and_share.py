import csv
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from api.server import app
from database.db import list_activity_events
from safety import guardrails
from utils.exports import build_audit_log_csv


class AuditExportTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.log_path = Path(self._tmp.name) / "activity_log.jsonl"
        self._patcher = mock.patch.object(guardrails, "LOG_FILE", self.log_path)
        self._patcher.start()
        self.client = TestClient(app)

    def tearDown(self):
        self._patcher.stop()
        self._tmp.cleanup()

    def test_build_audit_log_csv_sanitizes_formula_injection_and_formats_details(self):
        events = [
            {
                "timestamp": "2026-12-19T09:00:00+00:00",
                "action": "=HYPERLINK(\"http://evil.test\")",
                "status": "+APPROVED",
                "details": {"workspace_id": "acme-co", "budget": 2000},
            },
            {
                "timestamp": "2026-12-19T09:05:00+00:00",
                "action": "SPEND_LEAK_AUDIT",
                "status": "COMPLETED",
                "details": "@SUM(A1:A5)",
            },
        ]
        csv_text = build_audit_log_csv(events, workspace_name="=EvilWS")
        rows = list(csv.reader(io.StringIO(csv_text)))
        self.assertEqual(rows[0], ["Timestamp", "Action", "Status", "Workspace", "Details"])
        self.assertEqual(len(rows), 3)
        self.assertTrue(rows[1][1].startswith("'=HYPERLINK"))
        self.assertTrue(rows[1][2].startswith("'+APPROVED"))
        self.assertTrue(rows[1][3].startswith("'=EvilWS"))
        self.assertIn('"budget": 2000', rows[1][4])
        self.assertTrue(rows[2][4].startswith("'@SUM"))

    def test_log_activity_tags_workspace_id_and_isolates_queries(self):
        guardrails.log_activity("SPEND_LEAK_AUDIT", {"workspace_id": "client-a", "waste": 420}, status="COMPLETED")
        guardrails.log_activity("SPEND_LEAK_AUDIT", {"workspace_id": "client-b", "waste": 910}, status="COMPLETED")

        a_events = list_activity_events(limit=20, workspace_id="client-a", db_path=guardrails.get_default_db_path())
        b_events = list_activity_events(limit=20, workspace_id="client-b", db_path=guardrails.get_default_db_path())

        self.assertEqual(len(a_events), 1)
        self.assertEqual(a_events[0]["details"]["waste"], 420)
        self.assertEqual(len(b_events), 1)
        self.assertEqual(b_events[0]["details"]["waste"], 910)

    def test_workspace_audit_export_endpoint_json_csv_and_auth(self):
        guardrails.log_activity("BUDGET_CHECK", {"workspace_id": "alpha-agency", "max_daily": 100}, status="APPROVED")

        with mock.patch.dict("os.environ", {"STRATAMARK_API_KEY": "audit-secret"}):
            unauth = self.client.get("/workspaces/alpha-agency/audit-export")
            self.assertEqual(unauth.status_code, 401)

            r_json = self.client.get(
                "/workspaces/alpha-agency/audit-export?limit=10",
                headers={"X-API-Key": "audit-secret"},
            )
            self.assertEqual(r_json.status_code, 200)
            payload = r_json.json()
            self.assertEqual(payload["workspace_id"], "alpha-agency")
            self.assertEqual(payload["row_count"], 1)
            self.assertIn("BUDGET_CHECK", payload["csv"])

            r_csv = self.client.get(
                "/workspaces/alpha-agency/audit-export?format=csv",
                headers={"X-API-Key": "audit-secret"},
            )
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn("alpha-agency-audit-log.csv", r_csv.headers["content-disposition"])
            self.assertIn("Timestamp,Action,Status,Workspace,Details", r_csv.text)
            self.assertIn("BUDGET_CHECK", r_csv.text)

            r_bad = self.client.get(
                "/workspaces/alpha-agency/audit-export?limit=notanumber",
                headers={"X-API-Key": "audit-secret"},
            )
            self.assertEqual(r_bad.status_code, 400)

    def test_health_endpoint_reports_active_version(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["version"], "5.37")


if __name__ == "__main__":
    unittest.main()
