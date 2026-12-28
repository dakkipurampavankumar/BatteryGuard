"""Metric conversion, power fallback estimation, and alert logic for BatteryGuard."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from batteryguard.reader import RawBatteryReading

MICRO_TO_UNIT = 1_000_000.0
MILLI_TO_UNIT = 1_000.0

STATUS_INDICATORS: dict[str, str] = {
    "Charging": "CHARGING",
    "Discharging": "DISCHARGING",
    "Full": "FULL",
    "Not charging": "NOT CHARGING",
    "Unknown": "UNKNOWN",
}


@dataclass(frozen=True)
class BatteryMetrics:
    """Human-readable battery measurements derived from RawBatteryReading."""

    battery_name: str
    capacity_pct: Optional[int]
    status: str
    indicator: str
    voltage_v: Optional[float]
    voltage_uv: Optional[int]
    current_a: Optional[float]
    current_ua: Optional[int]
    power_w: Optional[float]
    power_uw: Optional[int]
    is_power_estimated: bool
    power_source_label: str
    low_battery_warning: bool
    threshold_pct: int
    unavailable_fields: tuple[str, ...]
    field_errors: dict[str, str]
    timestamp: datetime
    is_demo: bool = False


def uv_to_volts(microvolts: Optional[int]) -> Optional[float]:
    """Convert microvolts (uV) to volts (V)."""
    if microvolts is None:
        return None
    return microvolts / MICRO_TO_UNIT


def ua_to_amps(microamps: Optional[int]) -> Optional[float]:
    """Convert microamps (uA) to amperes (A), preserving sign convention."""
    if microamps is None:
        return None
    return microamps / MICRO_TO_UNIT


def uw_to_watts(microwatts: Optional[int]) -> Optional[float]:
    """Convert microwatts (uW) to watts (W)."""
    if microwatts is None:
        return None
    return microwatts / MICRO_TO_UNIT


def estimate_power_uw(voltage_uv: int, current_ua: int) -> int:
    """Estimate power in microwatts from voltage (uV) and signed current (uA).

    Uses ``abs(current_ua)`` so fuel gauges that report discharging current as
    negative still yield a positive power magnitude in microwatts:
      (uV * |uA|) / 1_000_000 = uW
    """
    return (abs(voltage_uv) * abs(current_ua)) // 1_000_000


def compute_metrics(
    reading: RawBatteryReading,
    threshold_pct: int = 20,
    *,
    is_demo: bool = False,
) -> BatteryMetrics:
    """Convert raw kernel telemetry into dashboard-ready metrics."""
    if not 0 <= threshold_pct <= 100:
        raise ValueError(
            f"threshold_pct must be between 0 and 100, got {threshold_pct}"
        )

    voltage_v = uv_to_volts(reading.voltage_uv)
    current_a = ua_to_amps(reading.current_ua)

    if reading.power_uw is not None:
        power_uw: Optional[int] = reading.power_uw
        power_w: Optional[float] = uw_to_watts(reading.power_uw)
        is_power_estimated = False
        power_source_label = "Hardware (power_now)"
    elif reading.voltage_uv is not None and reading.current_ua is not None:
        power_uw = estimate_power_uw(reading.voltage_uv, reading.current_ua)
        power_w = (abs(reading.voltage_uv) / MICRO_TO_UNIT) * (
            abs(reading.current_ua) / MICRO_TO_UNIT
        )
        is_power_estimated = True
        power_source_label = "Estimated (V * |I|)"
    else:
        power_uw = None
        power_w = None
        is_power_estimated = False
        power_source_label = "Unavailable"

    status = reading.status if reading.status is not None else "N/A"
    indicator = STATUS_INDICATORS.get(status, "UNAVAILABLE")

    low_battery_warning = (
        reading.capacity_pct is not None and reading.capacity_pct <= threshold_pct
    )

    return BatteryMetrics(
        battery_name=reading.battery_name or "N/A",
        capacity_pct=reading.capacity_pct,
        status=status,
        indicator=indicator,
        voltage_v=voltage_v,
        voltage_uv=reading.voltage_uv,
        current_a=current_a,
        current_ua=reading.current_ua,
        power_w=power_w,
        power_uw=power_uw,
        is_power_estimated=is_power_estimated,
        power_source_label=power_source_label,
        low_battery_warning=low_battery_warning,
        threshold_pct=threshold_pct,
        unavailable_fields=reading.unavailable_fields,
        field_errors=dict(reading.errors),
        timestamp=reading.timestamp,
        is_demo=is_demo,
    )


def get_demo_reading() -> RawBatteryReading:
    """Return clearly identified simulated fixture values for --demo mode."""
    return RawBatteryReading(
        sysfs_path=Path("<DEMO_FIXTURE>"),
        battery_name="BAT0 (DEMO)",
        capacity_pct=64,
        status="Discharging",
        voltage_uv=11_850_000,
        current_ua=-1_250_000,
        power_uw=None,
        unavailable_fields=("power_now",),
        errors={"power_now": "simulated hardware omission (demo)"},
        timestamp=datetime.now(),
    )


def build_demo_metrics(threshold_pct: int = 20) -> BatteryMetrics:
    """Build clearly flagged DEMO DATA metrics when kernel module is absent."""
    return compute_metrics(
        get_demo_reading(),
        threshold_pct=threshold_pct,
        is_demo=True,
    )


def format_capacity(capacity_pct: Optional[int]) -> str:
    """Format battery capacity percentage or return N/A."""
    if capacity_pct is None:
        return "N/A"
    return f"{capacity_pct}%"


def format_voltage(voltage_v: Optional[float], voltage_uv: Optional[int] = None) -> str:
    """Format voltage in volts (with raw uV in parentheses) or return N/A."""
    if voltage_v is None:
        return "N/A"
    if voltage_uv is not None:
        return f"{voltage_v:.2f} V ({voltage_uv:,} uV)"
    return f"{voltage_v:.2f} V"


def format_current(current_a: Optional[float], current_ua: Optional[int] = None) -> str:
    """Format current in amperes (with raw uA) or return N/A."""
    if current_a is None:
        return "N/A"
    polarity = ""
    if current_a < 0:
        polarity = " (discharge)"
    elif current_a > 0:
        polarity = " (charge)"
    if current_ua is not None:
        return f"{current_a:.2f} A ({current_ua:,} uA){polarity}"
    return f"{current_a:.2f} A{polarity}"


def format_power(
    power_w: Optional[float],
    is_estimated: bool,
    power_uw: Optional[int] = None,
) -> str:
    """Format power in watts, clearly distinguishing estimates from hardware."""
    if power_w is None:
        return "N/A"
    tag = " (Estimated)" if is_estimated else " (Hardware)"
    if power_uw is not None:
        return f"{power_w:.2f} W ({power_uw:,} uW){tag}"
    return f"{power_w:.2f} W{tag}"
