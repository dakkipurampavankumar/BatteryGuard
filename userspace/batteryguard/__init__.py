"""BatteryGuard user-space monitoring package.

Reads battery telemetry exclusively from the custom kernel sysfs interface
created by the ``batteryguard`` kernel module (``/sys/kernel/batteryguard/``)
and formats it for terminal monitoring.
"""

__version__ = "1.0.0"

from batteryguard.metrics import (
    BatteryMetrics,
    build_demo_metrics,
    compute_metrics,
)
from batteryguard.reader import (
    DEFAULT_SYSFS_PATH,
    BatteryGuardError,
    BatteryMissingError,
    ModuleNotLoadedError,
    RawBatteryReading,
    SysfsPermissionError,
    read_sysfs_battery,
)

__all__ = [
    "__version__",
    "DEFAULT_SYSFS_PATH",
    "BatteryGuardError",
    "BatteryMetrics",
    "BatteryMissingError",
    "ModuleNotLoadedError",
    "RawBatteryReading",
    "SysfsPermissionError",
    "build_demo_metrics",
    "compute_metrics",
    "read_sysfs_battery",
]
