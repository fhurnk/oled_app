from __future__ import annotations

import os
import io
import json
import logging
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from oled_v2.launcher import (
    diagnostics_smoke,
    console_write,
    main,
    launch_desktop,
    legacy_series_smoke,
    packaging_smoke,
    recalculation_smoke,
    report_smoke,
    series_smoke,
    status_lines,
    webview2_runtime_status,
)
from oled_v2.logging_setup import log_directory, remove_expired_logs


class V2LauncherTests(unittest.TestCase):
    def test_desktop_startup_error_is_visible_without_console(self) -> None:
        with patch("oled_v2.launcher.launch_desktop", side_effect=RuntimeError("test failure")), \
                patch("oled_v2.launcher.sys.stderr", None), \
                patch("oled_v2.launcher.configure_logging") as log, \
                patch("oled_v2.launcher.show_windows_error") as dialog:
            self.assertEqual(main([]), 1)
            log.return_value.exception.assert_called_once()
            self.assertIn("test failure", dialog.call_args.args[1])
            log.side_effect = PermissionError()
            self.assertEqual(main([]), 1)
            self.assertEqual(dialog.call_count, 2)

    def test_cli_failure_returns_code_without_unhandled_windowed_exception(self) -> None:
        with patch("oled_v2.launcher.status_lines", side_effect=RuntimeError("smoke failed")):
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(main(["--status"]), 1)

    def test_windowed_build_can_finish_cli_action_without_stdout(self) -> None:
        with patch("oled_v2.launcher.sys.stdout", None):
            console_write("completed")
        detached = Mock()
        detached.write.side_effect = OSError("detached")
        with patch("oled_v2.launcher.sys.stdout", detached):
            console_write("completed")

    def test_status_keeps_tkinter_as_stable_default(self) -> None:
        self.assertIn(
            "Stable default launcher: oled_modular_app.py (Tkinter)",
            status_lines(),
        )

    def test_webview2_runtime_is_found_in_version_folder(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            version = Path(folder) / "123.45.67.8"
            version.mkdir()
            (version / "msedgewebview2.exe").write_bytes(b"test")

            status = webview2_runtime_status([Path(folder)])

        self.assertTrue(status["available"])
        self.assertEqual(status["version"], "123.45.67.8")

    def test_missing_webview2_returns_operator_facing_error(self) -> None:
        dependencies = {
            "fastapi": True, "uvicorn": True, "websockets": True,
            "webview": True, "static_index": True,
            "webview2_runtime": False, "webview2_version": None,
        }
        with patch("oled_v2.launcher.dependency_status", return_value=dependencies):
            with patch("oled_v2.launcher.show_windows_error") as show:
                with redirect_stderr(io.StringIO()):
                    self.assertEqual(launch_desktop(), 2)
        show.assert_called_once()
        self.assertIn("WebView2", show.call_args.args[0])

    def test_log_directory_can_be_redirected_for_tests_and_portable_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict("os.environ", {"OLED_V2_LOG_DIR": folder}):
                self.assertEqual(log_directory(), Path(folder))

    def test_expired_log_cleanup_keeps_non_log_files(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old_log = root / "old.log"
            old_log.write_text("old", encoding="utf-8")
            other = root / "keep.txt"
            other.write_text("keep", encoding="utf-8")
            expired = time.time() - (31 * 24 * 60 * 60)
            os.utime(old_log, (expired, expired))

            remove_expired_logs(root, retention_days=30)

            self.assertFalse(old_log.exists())
            self.assertTrue(other.exists())

    def test_series_smoke_creates_and_reopens_compatible_journal(self) -> None:
        output = io.StringIO()
        logger = logging.getLogger("oled-v2-series-smoke-test")
        with patch("oled_v2.launcher.configure_logging", return_value=logger):
            with redirect_stdout(output):
                self.assertEqual(series_smoke(), 0)
        payload = json.loads(output.getvalue())

        self.assertEqual(payload["status"], "completed")
        self.assertEqual(payload["pixels"], 48)
        self.assertEqual(payload["spectrum_queue"], 4)
        self.assertTrue(payload["reopened"])

    def test_legacy_series_smoke_preserves_v191_data(self) -> None:
        output = io.StringIO()
        logger = logging.getLogger("oled-v2-legacy-series-smoke-test")
        with patch("oled_v2.launcher.configure_logging", return_value=logger):
            with redirect_stdout(output):
                self.assertEqual(legacy_series_smoke(), 0)
        payload = json.loads(output.getvalue())

        self.assertEqual(payload["status"], "completed")
        self.assertEqual(payload["source_version"], "1.9.1")
        self.assertEqual(payload["pixels"], 48)
        self.assertEqual(payload["measurements"], 1)
        self.assertTrue(payload["config_unchanged"])
        self.assertTrue(payload["custom_sheet_preserved"])
        self.assertTrue(payload["pixel_result_preserved"])

    def test_report_smoke_builds_diagnostic_workbook(self) -> None:
        output = io.StringIO()
        logger = logging.getLogger("oled-v2-report-smoke-test")
        with patch("oled_v2.launcher.configure_logging", return_value=logger):
            with redirect_stdout(output):
                self.assertEqual(report_smoke(), 0)
        payload = json.loads(output.getvalue())

        self.assertEqual(payload["status"], "completed")
        self.assertTrue(payload["workbook_verified"])

    def test_recalculation_smoke_runs_both_operations(self) -> None:
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(recalculation_smoke(), 0)
        payload = json.loads(output.getvalue())

        self.assertEqual(payload["status"], "completed")
        self.assertTrue(payload["spectral_calibration_verified"])
        self.assertGreaterEqual(payload["luminance_workbooks_updated"], 2)

    def test_diagnostics_smoke_filters_session_secrets(self) -> None:
        output = io.StringIO()
        with patch("oled_v2.launcher.configure_logging", return_value=logging.getLogger("oled-v2-diagnostics-smoke-test")):
            with redirect_stdout(output):
                self.assertEqual(diagnostics_smoke(), 0)
        payload = json.loads(output.getvalue())

        self.assertEqual(payload["secrets"], "filtered")
        self.assertGreaterEqual(payload["operations"], 7)

    def test_packaging_smoke_checks_writable_user_data(self) -> None:
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / "report.json"
            with patch.dict(os.environ, {
                "OLED_APP_DATA_DIR": folder,
                "OLED_V2_PACKAGING_SMOKE_REPORT": str(report),
            }):
                with patch("oled_v2.launcher.webview2_runtime_status", return_value={
                    "available": True, "version": "123.45", "path": folder,
                }):
                    with redirect_stdout(output):
                        self.assertEqual(packaging_smoke(), 0)
            report_payload = json.loads(report.read_text(encoding="utf-8"))
        payload = json.loads(output.getvalue())
        self.assertTrue(payload["write_access"])
        self.assertEqual(payload["webview2"], "123.45")
        self.assertIn("default_series_root", payload)
        self.assertIn("simulator_config_path", payload)
        self.assertIn("camera_download_dir", payload)
        self.assertEqual(report_payload, payload)


if __name__ == "__main__":
    unittest.main()
