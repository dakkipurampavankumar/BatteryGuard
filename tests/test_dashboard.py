"""Unit tests for batteryguard.dashboard CLI and presentation."""

from __future__ import annotations

import errno
import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from batteryguard.dashboard import main, parse_args, run_dashboard

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


class TestDashboard(unittest.TestCase):
    """Tests for single-refresh dashboard, demo mode, fallback, and errors."""

    def test_once_with_fixture_succeeds(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        args = parse_args(
            [
                "--once",
                "--plain",
                "--sysfs-path",
                str(FIXTURES_DIR / "healthy_charging"),
            ]
        )
        rc = run_dashboard(args, stdout=stdout, stderr=stderr)

        output = stdout.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn("BAT0", output)
        self.assertIn("82%", output)
        self.assertIn("Charging", output)
        self.assertIn("12.60 V", output)
        self.assertIn("1.50 A", output)
        self.assertIn("18.90 W", output)
        self.assertNotIn("DEMO DATA", output)

    def test_once_with_unavailable_property_displays_na(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        args = parse_args(
            [
                "--once",
                "--plain",
                "--sysfs-path",
                str(FIXTURES_DIR / "acpi_no_current"),
            ]
        )
        rc = run_dashboard(args, stdout=stdout, stderr=stderr)

        output = stdout.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn("Full", output)
        self.assertIn("Current           : N/A", output)
        self.assertIn("0.00 W", output)
        self.assertIn("current_now", output)

    def test_demo_mode_is_explicitly_labelled(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        args = parse_args(["--demo", "--once", "--plain"])
        rc = run_dashboard(args, stdout=stdout, stderr=stderr)

        output = stdout.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn("DEMO DATA", output)
        self.assertIn("DEMO MODE", output)
        self.assertIn("Estimated", output)

    def test_missing_module_once_returns_nonzero_with_guidance(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        args = parse_args(
            [
                "--once",
                "--plain",
                "--sysfs-path",
                str(FIXTURES_DIR / "nonexistent_sysfs"),
            ]
        )
        rc = run_dashboard(args, stdout=stdout, stderr=stderr)

        output = stdout.getvalue()
        self.assertEqual(rc, 1)
        self.assertIn("ERROR", output)
        self.assertIn("insmod", output)

    def test_missing_battery_once_returns_nonzero_gracefully(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        args = parse_args(
            [
                "--once",
                "--plain",
                "--sysfs-path",
                str(FIXTURES_DIR / "healthy_charging"),
            ]
        )

        orig_read_text = Path.read_text

        def fake_read_text(self: Path, *args_inner, **kwargs) -> str:
            if self.name != "battery_name":
                raise OSError(errno.ENODEV, "No such device")
            return orig_read_text(self, *args_inner, **kwargs)

        with patch.object(Path, "read_text", fake_read_text):
            rc = run_dashboard(args, stdout=stdout, stderr=stderr)

        output = stdout.getvalue()
        self.assertEqual(rc, 1)
        self.assertIn("ERROR", output)
        self.assertIn("-ENODEV", output)

    def test_low_battery_warning_shown_in_output(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        args = parse_args(
            [
                "--once",
                "--plain",
                "--threshold",
                "20",
                "--sysfs-path",
                str(FIXTURES_DIR / "low_battery"),
            ]
        )
        rc = run_dashboard(args, stdout=stdout, stderr=stderr)

        output = stdout.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn("LOW BATTERY WARNING", output)
        self.assertIn("12%", output)

    def test_permission_error_once_returns_nonzero_with_guidance(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        args = parse_args(
            [
                "--once",
                "--plain",
                "--sysfs-path",
                str(FIXTURES_DIR / "healthy_charging"),
            ]
        )

        def fake_read_text(self: Path, *args_inner, **kwargs) -> str:
            raise PermissionError(errno.EACCES, "Permission denied")

        with patch.object(Path, "read_text", fake_read_text):
            rc = run_dashboard(args, stdout=stdout, stderr=stderr)

        output = stdout.getvalue()
        self.assertEqual(rc, 1)
        self.assertIn("Permission denied", output)

    def test_keyboard_interrupt_stops_cleanly(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        args = parse_args(
            [
                "--demo",
                "--plain",
                "--interval",
                "0.1",
            ]
        )

        with patch("batteryguard.dashboard.time.sleep", side_effect=KeyboardInterrupt):
            rc = run_dashboard(args, stdout=stdout, stderr=stderr)

        self.assertEqual(rc, 0)
        self.assertIn("stopped cleanly", stderr.getvalue())

    def test_rich_renderer_path_succeeds(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(
                [
                    "--once",
                    "--sysfs-path",
                    str(FIXTURES_DIR / "healthy_charging"),
                ]
            )
        self.assertEqual(rc, 0)
        rendered = buf.getvalue()
        self.assertIn("Battery Overview", rendered)
        self.assertIn("BAT0", rendered)
        self.assertIn("18.90 W", rendered)


if __name__ == "__main__":
    unittest.main()
