import unittest
from unittest import mock

from utils import telemetry


class TelemetryHardeningTests(unittest.TestCase):
    def test_sanitize_sentry_dsn_strips_quotes_prefixes_and_commas(self):
        clean = "https://abc123@o123.ingest.us.sentry.io/456"
        self.assertEqual(telemetry.sanitize_sentry_dsn(f'"{clean}"'), clean)
        self.assertEqual(telemetry.sanitize_sentry_dsn(f"'{clean}',"), clean)
        self.assertEqual(telemetry.sanitize_sentry_dsn(f'SENTRY_DSN="{clean}"'), clean)
        self.assertEqual(telemetry.sanitize_sentry_dsn(f'dsn="{clean}",'), clean)

    def test_sanitize_sentry_dsn_rejects_missing_scheme(self):
        self.assertEqual(telemetry.sanitize_sentry_dsn(""), "")
        self.assertEqual(telemetry.sanitize_sentry_dsn("not-a-url"), "")
        self.assertEqual(telemetry.sanitize_sentry_dsn("ftp://example.com/1"), "")

    def test_init_sentry_never_crashes_on_sdk_bad_dsn_error(self):
        with mock.patch.object(telemetry, "_SENTRY_INITIALIZED", False), \
             mock.patch.object(telemetry.sentry_sdk, "init", side_effect=RuntimeError("BadDsn")):
            ok = telemetry.init_sentry_telemetry(dsn="https://broken@bad")
            self.assertFalse(ok)
            self.assertFalse(telemetry.is_sentry_enabled())

    def test_init_sentry_sanitizes_quoted_env_var_before_passing_to_sdk(self):
        clean = "https://abc123@o123.ingest.us.sentry.io/456"
        with mock.patch.object(telemetry, "_SENTRY_INITIALIZED", False), \
             mock.patch.dict("os.environ", {"SENTRY_DSN": f'"{clean}"'}), \
             mock.patch.object(telemetry.sentry_sdk, "init") as m_init:
            ok = telemetry.init_sentry_telemetry()
            self.assertTrue(ok)
            self.assertEqual(m_init.call_args.kwargs["dsn"], clean)


if __name__ == "__main__":
    unittest.main()
