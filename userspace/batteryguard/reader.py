"""Sysfs reader for the BatteryGuard Linux kernel module.

Strictly reads telemetry from the custom ``/sys/kernel/batteryguard/`` sysfs
directory exposed by ``batteryguard.ko``. Direct reads from
``/sys/class/power_supply/`` are intentionally rejected so the custom kernel
module remains the sole telemetry source in normal mode.
"""

from __future__ import annotations

import errno
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

DEFAULT_SYSFS_PATH = Path("/sys/kernel/batteryguard")
FORBIDDEN_CLASS_PATH = Path("/sys/class/power_supply")

VALID_STATUSES = frozenset(
    {"Charging", "Discharging", "Not charging", "Full", "Unknown"}
)


class BatteryGuardError(Exception):
    """Base exception for BatteryGuard sysfs reading errors."""


class ModuleNotLoadedError(BatteryGuardError):
    """Raised when /sys/kernel/batteryguard/ does not exist."""


class SysfsPermissionError(BatteryGuardError):
    """Raised when the user lacks read permission on BatteryGuard sysfs files."""


class BatteryMissingError(BatteryGuardError):
    """Raised when the configured battery disappears from the Power Supply core."""


@dataclass(frozen=True)
class RawBatteryReading:
    """Raw values read directly from the BatteryGuard sysfs interface.

    Units match the Linux Power Supply Framework conventions preserved by the
    kernel module:
    - capacity_pct: percentage (0-100)
    - voltage_uv: microvolts (uV)
    - current_ua: microamps (uA, may be signed)
    - power_uw: microwatts (uW)
    """

    sysfs_path: Path
    battery_name: Optional[str]
    capacity_pct: Optional[int]
    status: Optional[str]
    voltage_uv: Optional[int]
    current_ua: Optional[int]
    power_uw: Optional[int]
    unavailable_fields: tuple[str, ...]
    errors: dict[str, str]
    timestamp: datetime


def _ensure_not_power_supply_bypass(sysfs_path: Path) -> None:
    """Refuse direct reads from /sys/class/power_supply/."""
    raw_str = str(sysfs_path)
    forbidden_str = str(FORBIDDEN_CLASS_PATH)
    if raw_str == forbidden_str or raw_str.startswith(forbidden_str + "/"):
        raise ValueError(
            "Direct reads from /sys/class/power_supply/ are forbidden; "
            "BatteryGuard must read from /sys/kernel/batteryguard/."
        )

    try:
        resolved = sysfs_path.resolve(strict=False)
        resolved_forbidden = FORBIDDEN_CLASS_PATH.resolve(strict=False)
        if resolved == resolved_forbidden or resolved_forbidden in resolved.parents:
            raise ValueError(
                "Direct reads from /sys/class/power_supply/ are forbidden; "
                "BatteryGuard must read from /sys/kernel/batteryguard/."
            )
    except OSError:
        pass


def _read_attr_text(attr_path: Path) -> tuple[Optional[str], Optional[str], Optional[int]]:
    """Read a single sysfs attribute file, classifying OS and hardware errors."""
    try:
        content = attr_path.read_text(encoding="utf-8").strip()
        return content, None, None
    except FileNotFoundError:
        return None, "missing attribute file", errno.ENOENT
    except PermissionError as exc:
        raise SysfsPermissionError(
            f"Permission denied reading '{attr_path}'. Check permissions with "
            f"'ls -l {attr_path.parent}'."
        ) from exc
    except OSError as exc:
        if exc.errno in (errno.EACCES, errno.EPERM):
            raise SysfsPermissionError(
                f"Permission denied reading '{attr_path}'."
            ) from exc
        if exc.errno == errno.ENODEV:
            return None, "battery device not present (-ENODEV)", errno.ENODEV
        unsupported_errnos = {
            errno.ENODATA,
            errno.EOPNOTSUPP,
            errno.EINVAL,
        }
        enotsup = getattr(errno, "ENOTSUP", None)
        if enotsup is not None:
            unsupported_errnos.add(enotsup)
        if exc.errno in unsupported_errnos:
            return None, f"unsupported by hardware (errno={exc.errno})", exc.errno
        return None, f"read error: {exc.strerror or exc.errno}", exc.errno


def _parse_int_attr(
    attr_name: str,
    raw_text: Optional[str],
    read_error: Optional[str],
    *,
    min_value: Optional[int] = None,
    max_value: Optional[int] = None,
) -> tuple[Optional[int], Optional[str]]:
    """Parse an integer sysfs attribute without crashing on invalid data."""
    if read_error is not None:
        return None, read_error
    if raw_text is None or raw_text == "":
        return None, f"empty value in '{attr_name}'"
    try:
        value = int(raw_text, 10)
    except ValueError:
        return None, f"invalid integer {raw_text!r} in '{attr_name}'"

    if min_value is not None and value < min_value:
        return None, f"out-of-range value {value} in '{attr_name}'"
    if max_value is not None and value > max_value:
        return None, f"out-of-range value {value} in '{attr_name}'"
    return value, None


def _parse_status_attr(
    raw_text: Optional[str], read_error: Optional[str]
) -> tuple[Optional[str], Optional[str]]:
    """Validate battery status string emitted by the kernel module."""
    if read_error is not None:
        return None, read_error
    if raw_text is None or raw_text == "":
        return None, "empty value in 'status'"
    if raw_text not in VALID_STATUSES:
        return None, f"invalid status {raw_text!r}"
    return raw_text, None


def read_sysfs_battery(sysfs_path: Path = DEFAULT_SYSFS_PATH) -> RawBatteryReading:
    """Read all exposed BatteryGuard attributes from sysfs.

    Parameters
    ----------
    sysfs_path:
        Directory exposing BatteryGuard attributes (defaults to
        ``/sys/kernel/batteryguard``). Must never point into
        ``/sys/class/power_supply``.
    """
    path = Path(sysfs_path)
    _ensure_not_power_supply_bypass(path)

    if not path.exists() or not path.is_dir():
        raise ModuleNotLoadedError(
            f"BatteryGuard sysfs interface not found at '{path}'. "
            "Load the kernel module first: sudo insmod kernel/batteryguard.ko"
        )

    try:
        # Probe directory readability early so permission issues give clear guidance.
        list(path.iterdir())
    except PermissionError as exc:
        raise SysfsPermissionError(
            f"Permission denied listing '{path}'."
        ) from exc

    errors: dict[str, str] = {}
    unavailable: list[str] = []
    enodev_hits = 0

    name_text, name_err, name_errno = _read_attr_text(path / "battery_name")
    if name_err is not None or not name_text:
        battery_name = None
        unavailable.append("battery_name")
        errors["battery_name"] = name_err or "empty value in 'battery_name'"
        if name_errno == errno.ENODEV:
            enodev_hits += 1
    else:
        battery_name = name_text

    telemetry_specs = ("capacity", "status", "voltage_now", "current_now", "power_now")
    raw_results: dict[str, tuple[Optional[str], Optional[str], Optional[int]]] = {}
    for attr_name in telemetry_specs:
        text, err, err_no = _read_attr_text(path / attr_name)
        raw_results[attr_name] = (text, err, err_no)
        if err_no == errno.ENODEV:
            enodev_hits += 1

    # If the kernel module reported -ENODEV on telemetry attributes, the target
    # battery device disappeared after module load.
    if enodev_hits == len(telemetry_specs) or (
        enodev_hits > 0
        and all(raw_results[name][0] is None for name in telemetry_specs)
    ):
        raise BatteryMissingError(
            f"Configured battery '{battery_name or 'unknown'}' is missing "
            "or detached from the Linux Power Supply subsystem (-ENODEV)."
        )

    capacity_pct, cap_err = _parse_int_attr(
        "capacity",
        raw_results["capacity"][0],
        raw_results["capacity"][1],
        min_value=0,
        max_value=100,
    )
    if cap_err is not None:
        unavailable.append("capacity")
        errors["capacity"] = cap_err

    status, status_err = _parse_status_attr(
        raw_results["status"][0], raw_results["status"][1]
    )
    if status_err is not None:
        unavailable.append("status")
        errors["status"] = status_err

    voltage_uv, volt_err = _parse_int_attr(
        "voltage_now",
        raw_results["voltage_now"][0],
        raw_results["voltage_now"][1],
        min_value=0,
    )
    if volt_err is not None:
        unavailable.append("voltage_now")
        errors["voltage_now"] = volt_err

    # Current can be signed (negative while discharging on fuel-gauge drivers).
    current_ua, curr_err = _parse_int_attr(
        "current_now",
        raw_results["current_now"][0],
        raw_results["current_now"][1],
    )
    if curr_err is not None:
        unavailable.append("current_now")
        errors["current_now"] = curr_err

    power_uw, power_err = _parse_int_attr(
        "power_now",
        raw_results["power_now"][0],
        raw_results["power_now"][1],
    )
    if power_err is not None:
        unavailable.append("power_now")
        errors["power_now"] = power_err

    return RawBatteryReading(
        sysfs_path=path,
        battery_name=battery_name,
        capacity_pct=capacity_pct,
        status=status,
        voltage_uv=voltage_uv,
        current_ua=current_ua,
        power_uw=power_uw,
        unavailable_fields=tuple(unavailable),
        errors=errors,
        timestamp=datetime.now(),
    )
