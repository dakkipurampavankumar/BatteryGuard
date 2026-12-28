"""Unit tests for batteryguard.metrics conversions, estimation, and alerts."""

from __future__ import annotations

import unittest
from datetime import datetime
from pathlib import Path

from batteryguard.metrics import (
    build_demo_metrics,
    compute_metrics,
    estimate_power_uw,
    format_capacity,
    format_current,
    format_power,
    format_voltage,
    ua_to_amps,
    uv_to_volts,
    uw_to_watts,
)
from batteryguard.reader import RawBatteryReading, read_sysfs_battery

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


class TestMetrics(unittest.TestCase):
    """Tests for unit conversion, fallback power estimation, alerts, and demo."""

    def test_unit_conversions(self) -> None:
        self.assertAlmostEqual(uv_to_volts(12_516_000), 12.516)
        self.assertAlmostEqual(ua_to_amps(-1_600_000), -1.6)
        self.assertAlmostEqual(uw_to_watts(18_900_000), 18.9)
        self.assertEqual(uw_to_watts(0), 0.0)
        self.assertIsNone(uv_to_volts(None))
        self.assertIsNone(ua_to_amps(None))
        self.assertIsNone(uw_to_watts(None))

    def test_direct_hardware_power_preferred_over_estimate(self) -> None:
        reading = read_sysfs_battery(FIXTURES_DIR / "healthy_charging")
        metrics = compute_metrics(reading, threshold_pct=20)

        self.assertEqual(metrics.capacity_pct, 82)
        self.assertEqual(metrics.status, "Charging")
        self.assertEqual(metrics.indicator, "CHARGING")
        self.assertAlmostEqual(metrics.voltage_v, 12.6)
        self.assertAlmostEqual(metrics.current_a, 1.5)
        self.assertAlmostEqual(metrics.power_w, 18.9)
        self.assertFalse(metrics.is_power_estimated)
        self.assertEqual(metrics.power_source_label, "Hardware (power_now)")
        self.assertFalse(metrics.low_battery_warning)

    def test_estimated_power_from_voltage_and_signed_current(self) -> None:
        reading = read_sysfs_battery(FIXTURES_DIR / "discharging_estimated_power")
        metrics = compute_metrics(reading, threshold_pct=20)

        # 11.5 V * |-1.6 A| = 18.4 W = 18,400,000 uW
        self.assertEqual(estimate_power_uw(11_500_000, -1_600_000), 18_400_000)
        self.assertTrue(metrics.is_power_estimated)
        self.assertAlmostEqual(metrics.power_w, 18.4)
        self.assertEqual(metrics.power_uw, 18_400_000)
        self.assertIn("Estimated", metrics.power_source_label)
        self.assertIn("(Estimated)", format_power(metrics.power_w, True, metrics.power_uw))

    def test_unavailable_measurements_render_as_na(self) -> None:
        reading = RawBatteryReading(
            sysfs_path=Path("/sys/kernel/batteryguard"),
            battery_name="BAT0",
            capacity_pct=None,
            status=None,
            voltage_uv=12_000_000,
            current_ua=None,
            power_uw=None,
            unavailable_fields=("capacity", "status", "current_now", "power_now"),
            errors={
                "capacity": "missing",
                "status": "missing",
                "current_now": "unsupported",
                "power_now": "unsupported",
            },
            timestamp=datetime.now(),
        )
        metrics = compute_metrics(reading, threshold_pct=20)

        self.assertIsNone(metrics.power_w)
        self.assertFalse(metrics.is_power_estimated)
        self.assertEqual(metrics.power_source_label, "Unavailable")
        self.assertEqual(format_capacity(metrics.capacity_pct), "N/A")
        self.assertEqual(format_current(metrics.current_a), "N/A")
        self.assertEqual(format_power(metrics.power_w, metrics.is_power_estimated), "N/A")
        self.assertFalse(metrics.low_battery_warning)

    def test_zero_power_is_not_na(self) -> None:
        reading = read_sysfs_battery(FIXTURES_DIR / "acpi_no_current")
        metrics = compute_metrics(reading)

        self.assertEqual(metrics.power_w, 0.0)
        self.assertFalse(metrics.is_power_estimated)
        self.assertEqual(format_power(metrics.power_w, False, metrics.power_uw), "0.00 W (0 uW) (Hardware)")
        self.assertEqual(format_current(metrics.current_a, metrics.current_ua), "N/A")
        self.assertEqual(format_voltage(metrics.voltage_v, metrics.voltage_uv), "12.52 V (12,516,000 uV)")

    def test_low_battery_alert_threshold(self) -> None:
        reading = read_sysfs_battery(FIXTURES_DIR / "low_battery")

        alert_20 = compute_metrics(reading, threshold_pct=20)
        self.assertTrue(alert_20.low_battery_warning)

        alert_12 = compute_metrics(reading, threshold_pct=12)
        self.assertTrue(alert_12.low_battery_warning)

        alert_10 = compute_metrics(reading, threshold_pct=10)
        self.assertFalse(alert_10.low_battery_warning)

        with self.assertRaises(ValueError):
            compute_metrics(reading, threshold_pct=101)

    def test_demo_mode_metrics_explicitly_marked(self) -> None:
        demo = build_demo_metrics(threshold_pct=20)
        self.assertTrue(demo.is_demo)
        self.assertIn("DEMO", demo.battery_name)
        self.assertIsNotNone(demo.capacity_pct)
        self.assertTrue(demo.is_power_estimated)


if __name__ == "__main__":
    unittest.main()
