import shutil
import subprocess
import unittest
from pathlib import Path
from starlette.testclient import TestClient

from api.server import app

ROOT = Path(__file__).resolve().parent.parent


class Stage525ProposalAndStatusTests(unittest.TestCase):
    def test_health_version_and_github_pages_cors_header(self):
        client = TestClient(app)
        res = client.get("/health", headers={"Origin": "https://rajatdudeja64-cpu.github.io"})
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["version"], "5.27")
        self.assertEqual(
            res.headers.get("access-control-allow-origin"),
            "https://rajatdudeja64-cpu.github.io",
        )

    def test_cors_blocks_untrusted_origin_on_preflight(self):
        client = TestClient(app)
        res = client.options(
            "/health",
            headers={
                "Origin": "https://untrusted-site.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        self.assertNotEqual(
            res.headers.get("access-control-allow-origin"),
            "https://untrusted-site.example.com",
        )

    def test_public_index_includes_agency_proposal_tool_and_status_link(self):
        html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        for token in [
            'id="proposalTool"',
            'id="propAgencyInput"',
            'id="propProspectInput"',
            'id="downloadProposalBtn"',
            'id="copyProposalPitchBtn"',
            'href="status.html"',
        ]:
            self.assertIn(token, html)

    def test_public_status_page_structure_and_live_health_target(self):
        status_html = (ROOT / "docs" / "status.html").read_text(encoding="utf-8")
        for token in [
            "https://stratamark-ai-api.onrender.com/health",
            "Production REST API (Render)",
            "Cloud Database (Neon PostgreSQL)",
            "Sentry AI Agent Observability",
            "GitHub Actions Automated CI",
            "Financial &amp; Publishing Guardrails",
            "actions/workflows/ci.yml/badge.svg",
        ]:
            self.assertIn(token, status_html)

    def test_public_app_js_proposal_generator_and_syntax(self):
        js_path = ROOT / "docs" / "app.js"
        js_text = js_path.read_text(encoding="utf-8")
        for token in [
            "function computeAgencyProposalSummary(",
            "function buildPublicAgencyProposalHtml(",
            "function initAgencyProposalTool(",
            "escapeHtml(prospect)",
            "PAUSED",
            "DRAFT",
        ]:
            self.assertIn(token, js_text)

        node_bin = shutil.which("node")
        if node_bin:
            proc = subprocess.run([node_bin, "--check", str(js_path)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)


if __name__ == "__main__":
    unittest.main()
