"""Unit tests for batteryguard.reader using mock sysfs fixtures."""

from __future__ import annotations

import errno
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from batteryguard.reader import (
    BatteryMissingError,
    ModuleNotLoadedError,
    SysfsPermissionError,
    read_sysfs_battery,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


class TestSysfsReader(unittest.TestCase):
    """Tests for reading BatteryGuard attributes from sysfs directories."""

    def test_read_healthy_charging_fixture(self) -> None:
        reading = read_sysfs_battery(FIXTURES_DIR / "healthy_charging")

        self.assertEqual(reading.battery_name, "BAT0")
        self.assertEqual(reading.capacity_pct, 82)
        self.assertEqual(reading.status, "Charging")
        self.assertEqual(reading.voltage_uv, 12_600_000)
        self.assertEqual(reading.current_ua, 1_500_000)
        self.assertEqual(reading.power_uw, 18_900_000)
        self.assertEqual(reading.unavailable_fields, ())
        self.assertEqual(reading.errors, {})

    def test_read_missing_attribute_files(self) -> None:
        reading = read_sysfs_battery(FIXTURES_DIR / "acpi_no_current")

        self.assertEqual(reading.battery_name, "BAT0")
        self.assertEqual(reading.capacity_pct, 100)
        self.assertEqual(reading.status, "Full")
        self.assertEqual(reading.voltage_uv, 12_516_000)
        self.assertIsNone(reading.current_ua)
        # Valid hardware 0 uW when Full on AC must not be treated as missing.
        self.assertEqual(reading.power_uw, 0)
        self.assertEqual(reading.unavailable_fields, ("current_now",))
        self.assertIn("current_now", reading.errors)

    def test_read_invalid_data_returns_none_without_crashing(self) -> None:
        reading = read_sysfs_battery(FIXTURES_DIR / "invalid_data")

        self.assertEqual(reading.battery_name, "BAT0")
        self.assertIsNone(reading.capacity_pct)
        self.assertIsNone(reading.status)
        self.assertIsNone(reading.voltage_uv)
        self.assertIsNone(reading.current_ua)
        self.assertIsNone(reading.power_uw)
        self.assertEqual(
            set(reading.unavailable_fields),
            {"capacity", "status", "voltage_now", "current_now", "power_now"},
        )
        self.assertIn("invalid integer", reading.errors["capacity"])
        self.assertIn("invalid status", reading.errors["status"])

    def test_out_of_range_capacity_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "battery_name").write_text("BAT0\n", encoding="utf-8")
            (root / "capacity").write_text("150\n", encoding="utf-8")
            (root / "status").write_text("Full\n", encoding="utf-8")

            reading = read_sysfs_battery(root)
            self.assertIsNone(reading.capacity_pct)
            self.assertIn("out-of-range", reading.errors["capacity"])

    def test_missing_kernel_module_directory_raises(self) -> None:
        missing_path = FIXTURES_DIR / "does_not_exist_batteryguard"
        with self.assertRaises(ModuleNotLoadedError) as ctx:
            read_sysfs_battery(missing_path)
        self.assertIn("insmod", str(ctx.exception))

    def test_refuses_direct_power_supply_bypass(self) -> None:
        with self.assertRaises(ValueError):
            read_sysfs_battery(Path("/sys/class/power_supply/BAT0"))
        with self.assertRaises(ValueError):
            read_sysfs_battery(Path("/sys/class/power_supply"))

    def test_hardware_enodata_marks_property_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            for name, val in {
                "battery_name": "BAT0\n",
                "capacity": "75\n",
                "status": "Discharging\n",
                "voltage_now": "12000000\n",
                "current_now": "0\n",
                "power_now": "0\n",
            }.items():
                (root / name).write_text(val, encoding="utf-8")

            orig_read_text = Path.read_text

            def fake_read_text(self: Path, *args, **kwargs) -> str:
                if self.name == "current_now":
                    raise OSError(errno.ENODATA, "No data available")
                return orig_read_text(self, *args, **kwargs)

            with patch.object(Path, "read_text", fake_read_text):
                reading = read_sysfs_battery(root)

            self.assertIsNone(reading.current_ua)
            self.assertIn("current_now", reading.unavailable_fields)
            self.assertIn("unsupported by hardware", reading.errors["current_now"])

    def test_missing_battery_enodev_raises_battery_missing_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            for name in (
                "battery_name",
                "capacity",
                "status",
                "voltage_now",
                "current_now",
                "power_now",
            ):
                (root / name).write_text("BAT0\n", encoding="utf-8")

            orig_read_text = Path.read_text

            def fake_read_text(self: Path, *args, **kwargs) -> str:
                if self.name != "battery_name":
                    raise OSError(errno.ENODEV, "No such device")
                return orig_read_text(self, *args, **kwargs)

            with patch.object(Path, "read_text", fake_read_text):
                with self.assertRaises(BatteryMissingError):
                    read_sysfs_battery(root)

    def test_permission_denied_raises_sysfs_permission_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "battery_name").write_text("BAT0\n", encoding="utf-8")

            def fake_read_text(self: Path, *args, **kwargs) -> str:
                raise PermissionError(errno.EACCES, "Permission denied")

            with patch.object(Path, "read_text", fake_read_text):
                with self.assertRaises(SysfsPermissionError):
                    read_sysfs_battery(root)


if __name__ == "__main__":
    unittest.main()
