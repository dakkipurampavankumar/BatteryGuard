"""Terminal dashboard for BatteryGuard.

Reads telemetry exclusively from ``/sys/kernel/batteryguard/`` (or fixture
paths during unit tests) and renders a live dashboard using Rich, with a clean
plain-text fallback when Rich is unavailable.
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from io import StringIO
from pathlib import Path
from typing import Any, Optional

from batteryguard.metrics import (
    BatteryMetrics,
    build_demo_metrics,
    compute_metrics,
    format_capacity,
    format_current,
    format_power,
    format_voltage,
)
from batteryguard.reader import (
    DEFAULT_SYSFS_PATH,
    BatteryGuardError,
    BatteryMissingError,
    ModuleNotLoadedError,
    SysfsPermissionError,
    read_sysfs_battery,
)

try:
    from rich import box
    from rich.console import Console
    from rich.live import Live
    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text

    RICH_AVAILABLE = True
except ImportError:  # pragma: no cover - exercised via plain fallback
    RICH_AVAILABLE = False


def _capacity_bar(capacity_pct: Optional[int], width: int = 20) -> str:
    """Create an ASCII/Unicode capacity bar suitable for both Rich and plain text."""
    if capacity_pct is None:
        return "[unavailable]"
    filled = round((capacity_pct / 100.0) * width)
    filled = max(0, min(width, filled))
    return f"[{'#' * filled}{'-' * (width - filled)}] {capacity_pct}%"


def _status_style(status: str) -> str:
    return {
        "Charging": "bold green",
        "Discharging": "bold yellow",
        "Full": "bold cyan",
        "Not charging": "bold blue",
        "Unknown": "bold magenta",
    }.get(status, "bold red")


def render_plain_dashboard(
    metrics: Optional[BatteryMetrics],
    *,
    sysfs_path: Path,
    error_message: Optional[str] = None,
    last_refresh: Optional[datetime] = None,
) -> str:
    """Render a clean plain-text dashboard when Rich is unavailable."""
    lines: list[str] = []
    lines.append("=" * 68)
    lines.append("BatteryGuard - Linux Kernel-Level Battery Monitoring System")
    if metrics is not None and metrics.is_demo:
        lines.append("[DEMO DATA] Simulated fixture values - NOT live kernel telemetry")
    else:
        lines.append(f"Kernel sysfs source: {sysfs_path}")
    lines.append("=" * 68)

    if error_message is not None:
        lines.append(f"MONITORING STATUS : ERROR - {error_message}")
        last_str = (
            last_refresh.strftime("%Y-%m-%d %H:%M:%S")
            if last_refresh is not None
            else "Never"
        )
        lines.append(f"Last Refresh      : {last_str}")
        lines.append("=" * 68)
        return "\n".join(lines)

    assert metrics is not None
    lines.append("[Battery Overview]")
    lines.append(f"  Battery Device    : {metrics.battery_name}")
    lines.append(
        f"  Capacity          : {format_capacity(metrics.capacity_pct)} "
        f"{_capacity_bar(metrics.capacity_pct)}"
    )
    lines.append(f"  Charging Status   : {metrics.status}")
    lines.append(f"  State Indicator   : [{metrics.indicator}]")

    lines.append("")
    lines.append("[Electrical Information]")
    lines.append(
        f"  Voltage           : {format_voltage(metrics.voltage_v, metrics.voltage_uv)}"
    )
    lines.append(
        f"  Current           : {format_current(metrics.current_a, metrics.current_ua)}"
    )
    lines.append(
        f"  Power Consumption : "
        f"{format_power(metrics.power_w, metrics.is_power_estimated, metrics.power_uw)}"
    )
    lines.append(f"  Power Source      : {metrics.power_source_label}")

    lines.append("")
    lines.append("[Monitoring Information]")
    if metrics.capacity_pct is None:
        warn_text = f"Unknown (capacity N/A; threshold {metrics.threshold_pct}%)"
    elif metrics.low_battery_warning:
        warn_text = (
            f"LOW BATTERY WARNING ({metrics.capacity_pct}% <= {metrics.threshold_pct}%)"
        )
    else:
        warn_text = f"OK (threshold: {metrics.threshold_pct}%)"
    lines.append(f"  Low-Battery Alert : {warn_text}")
    mode_label = (
        "DEMO MODE (Simulated Fixture Data)"
        if metrics.is_demo
        else "ACTIVE (Live Kernel Sysfs Telemetry)"
    )
    lines.append(f"  Monitoring Status : {mode_label}")
    lines.append(
        f"  Last Refresh      : {metrics.timestamp.strftime('%Y-%m-%d %H:%M:%S')}"
    )
    if metrics.unavailable_fields:
        unavail_details = ", ".join(
            f"{field} ({metrics.field_errors.get(field, 'unavailable')})"
            for field in metrics.unavailable_fields
        )
    else:
        unavail_details = "None (all properties supported)"
    lines.append(f"  Unavailable Props : {unavail_details}")
    lines.append("=" * 68)
    return "\n".join(lines)


def build_rich_renderable(
    metrics: Optional[BatteryMetrics],
    *,
    sysfs_path: Path,
    error_message: Optional[str] = None,
    last_refresh: Optional[datetime] = None,
) -> Any:
    """Build a Rich renderable object for the terminal dashboard."""
    master = Table.grid(expand=True)
    master.add_column()

    if metrics is not None and metrics.is_demo:
        banner = Panel(
            Text(
                "DEMO DATA MODE - Displaying simulated fixture values, "
                "NOT live kernel telemetry.",
                style="bold black on yellow",
                justify="center",
            ),
            style="yellow",
            box=box.HEAVY,
        )
        master.add_row(banner)

    header_text = Text()
    header_text.append(
        "BatteryGuard - Linux Kernel-Level Battery Monitor\n", style="bold cyan"
    )
    source_desc = (
        "Source: <DEMO_FIXTURE> (Simulated)"
        if (metrics is not None and metrics.is_demo)
        else f"Source: {sysfs_path}"
    )
    header_text.append(source_desc, style="dim")
    master.add_row(Panel(header_text, box=box.ROUNDED, border_style="cyan"))

    if error_message is not None:
        last_str = (
            last_refresh.strftime("%Y-%m-%d %H:%M:%S")
            if last_refresh is not None
            else "Never"
        )
        err_text = Text()
        err_text.append("Monitoring Status: ", style="bold")
        err_text.append("ERROR / UNAVAILABLE\n", style="bold red")
        err_text.append(f"Details: {error_message}\n", style="red")
        err_text.append(f"Last Successful Refresh: {last_str}", style="dim")
        master.add_row(
            Panel(
                err_text,
                title="[bold red]Telemetry Unavailable[/bold red]",
                border_style="red",
                box=box.ROUNDED,
            )
        )
        return master

    assert metrics is not None

    overview = Table(show_header=False, box=None, expand=True, padding=(0, 1))
    overview.add_column("Field", style="bold white", width=25, no_wrap=True)
    overview.add_column("Value", ratio=1)
    overview.add_row("Battery Device", Text(metrics.battery_name))
    cap_style = (
        "bold red"
        if metrics.low_battery_warning
        else ("bold green" if metrics.capacity_pct is not None else "dim")
    )
    overview.add_row(
        "Capacity",
        Text(
            f"{format_capacity(metrics.capacity_pct)}   "
            f"{_capacity_bar(metrics.capacity_pct)}",
            style=cap_style,
        ),
    )
    overview.add_row(
        "Charging Status",
        Text(metrics.status, style=_status_style(metrics.status)),
    )
    overview.add_row(
        "Charge Indicator",
        Text(f"[{metrics.indicator}]", style=_status_style(metrics.status)),
    )
    master.add_row(
        Panel(
            overview,
            title="[bold]Battery Overview[/bold]",
            border_style="green",
            box=box.ROUNDED,
        )
    )

    electrical = Table(show_header=False, box=None, expand=True, padding=(0, 1))
    electrical.add_column("Field", style="bold white", width=25, no_wrap=True)
    electrical.add_column("Value", ratio=1)
    electrical.add_row(
        "Voltage", Text(format_voltage(metrics.voltage_v, metrics.voltage_uv))
    )
    electrical.add_row(
        "Current", Text(format_current(metrics.current_a, metrics.current_ua))
    )
    power_str = format_power(
        metrics.power_w, metrics.is_power_estimated, metrics.power_uw
    )
    power_style = "yellow" if metrics.is_power_estimated else "white"
    electrical.add_row("Power Consumption", Text(power_str, style=power_style))
    electrical.add_row("Power Source", Text(metrics.power_source_label))
    master.add_row(
        Panel(
            electrical,
            title="[bold]Electrical Information[/bold]",
            border_style="blue",
            box=box.ROUNDED,
        )
    )

    monitoring = Table(show_header=False, box=None, expand=True, padding=(0, 1))
    monitoring.add_column("Field", style="bold white", width=25, no_wrap=True)
    monitoring.add_column("Value", ratio=1)
    if metrics.capacity_pct is None:
        warn_widget = Text(
            f"Unknown (capacity N/A; threshold {metrics.threshold_pct}%)",
            style="yellow",
        )
    elif metrics.low_battery_warning:
        warn_widget = Text(
            f"LOW BATTERY WARNING ({metrics.capacity_pct}% <= {metrics.threshold_pct}%)",
            style="bold white on red",
        )
    else:
        warn_widget = Text(
            f"OK (threshold: {metrics.threshold_pct}%)", style="green"
        )
    monitoring.add_row("Low-Battery Warning", warn_widget)

    status_label = (
        "DEMO MODE (Simulated Fixture Data)"
        if metrics.is_demo
        else "ACTIVE (Live Kernel Sysfs Telemetry)"
    )
    monitoring.add_row(
        "Monitoring Status",
        Text(status_label, style="yellow" if metrics.is_demo else "green"),
    )
    monitoring.add_row(
        "Last Successful Refresh",
        Text(metrics.timestamp.strftime("%Y-%m-%d %H:%M:%S")),
    )
    if metrics.unavailable_fields:
        unavail_str = ", ".join(
            f"{field} ({metrics.field_errors.get(field, 'unavailable')})"
            for field in metrics.unavailable_fields
        )
        unavail_widget = Text(unavail_str, style="yellow")
    else:
        unavail_widget = Text("None (all attributes available)", style="dim")
    monitoring.add_row("Unavailable Properties", unavail_widget)

    master.add_row(
        Panel(
            monitoring,
            title="[bold]Monitoring Information[/bold]",
            border_style="magenta",
            box=box.ROUNDED,
        )
    )
    return master


def render_dashboard_text(
    metrics: Optional[BatteryMetrics],
    *,
    sysfs_path: Path,
    error_message: Optional[str] = None,
    last_refresh: Optional[datetime] = None,
    use_rich: bool = RICH_AVAILABLE,
) -> str:
    """Render either the Rich or plain-text dashboard into a string."""
    if not use_rich or not RICH_AVAILABLE:
        return render_plain_dashboard(
            metrics,
            sysfs_path=sysfs_path,
            error_message=error_message,
            last_refresh=last_refresh,
        )
    buf = StringIO()
    console = Console(file=buf, force_terminal=False, width=88, color_system=None)
    console.print(
        build_rich_renderable(
            metrics,
            sysfs_path=sysfs_path,
            error_message=error_message,
            last_refresh=last_refresh,
        )
    )
    return buf.getvalue()


def _collect_snapshot(
    *, sysfs_path: Path, threshold: int, demo: bool
) -> tuple[Optional[BatteryMetrics], Optional[str]]:
    """Fetch one metrics snapshot or return a user-friendly error message."""
    if demo:
        return build_demo_metrics(threshold_pct=threshold), None
    try:
        reading = read_sysfs_battery(sysfs_path)
        return compute_metrics(reading, threshold_pct=threshold, is_demo=False), None
    except (
        ModuleNotLoadedError,
        SysfsPermissionError,
        BatteryMissingError,
        BatteryGuardError,
        ValueError,
    ) as exc:
        return None, str(exc)


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    """Parse BatteryGuard dashboard CLI arguments."""
    parser = argparse.ArgumentParser(
        prog="python3 -m batteryguard.dashboard",
        description=(
            "BatteryGuard terminal dashboard. Reads live battery data from "
            "/sys/kernel/batteryguard/ exposed by the BatteryGuard kernel module."
        ),
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=2.0,
        help="Refresh interval in seconds for live monitoring (default: 2.0).",
    )
    parser.add_argument(
        "--threshold",
        type=int,
        default=20,
        help="Low-battery warning threshold percentage 0-100 (default: 20).",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Perform a single refresh and exit.",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Display clearly labelled DEMO DATA fixtures instead of kernel sysfs.",
    )
    parser.add_argument(
        "--sysfs-path",
        type=Path,
        default=DEFAULT_SYSFS_PATH,
        help=f"Custom BatteryGuard sysfs path (default: {DEFAULT_SYSFS_PATH}).",
    )
    parser.add_argument(
        "--plain",
        action="store_true",
        help="Use plain-text output instead of Rich formatting.",
    )
    args = parser.parse_args(argv)
    if args.interval <= 0:
        parser.error("--interval must be greater than 0")
    if not 0 <= args.threshold <= 100:
        parser.error("--threshold must be between 0 and 100")
    return args


def run_dashboard(
    args: argparse.Namespace,
    *,
    stdout: Optional[Any] = None,
    stderr: Optional[Any] = None,
) -> int:
    """Execute single-refresh or live dashboard loop."""
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    use_rich = RICH_AVAILABLE and not args.plain
    last_refresh: Optional[datetime] = None

    if args.once:
        metrics, error_message = _collect_snapshot(
            sysfs_path=args.sysfs_path,
            threshold=args.threshold,
            demo=args.demo,
        )
        if metrics is not None:
            last_refresh = metrics.timestamp
        if use_rich and out is sys.stdout:
            console = Console()
            console.print(
                build_rich_renderable(
                    metrics,
                    sysfs_path=args.sysfs_path,
                    error_message=error_message,
                    last_refresh=last_refresh,
                )
            )
        else:
            print(
                render_dashboard_text(
                    metrics,
                    sysfs_path=args.sysfs_path,
                    error_message=error_message,
                    last_refresh=last_refresh,
                    use_rich=use_rich,
                ),
                file=out,
            )
        return 0 if error_message is None else 1

    try:
        if use_rich:
            console = Console()
            metrics, error_message = _collect_snapshot(
                sysfs_path=args.sysfs_path,
                threshold=args.threshold,
                demo=args.demo,
            )
            if metrics is not None:
                last_refresh = metrics.timestamp
            with Live(
                build_rich_renderable(
                    metrics,
                    sysfs_path=args.sysfs_path,
                    error_message=error_message,
                    last_refresh=last_refresh,
                ),
                console=console,
                refresh_per_second=4,
                screen=False,
            ) as live:
                while True:
                    time.sleep(args.interval)
                    metrics, error_message = _collect_snapshot(
                        sysfs_path=args.sysfs_path,
                        threshold=args.threshold,
                        demo=args.demo,
                    )
                    if metrics is not None:
                        last_refresh = metrics.timestamp
                    live.update(
                        build_rich_renderable(
                            metrics,
                            sysfs_path=args.sysfs_path,
                            error_message=error_message,
                            last_refresh=last_refresh,
                        )
                    )
        else:
            while True:
                metrics, error_message = _collect_snapshot(
                    sysfs_path=args.sysfs_path,
                    threshold=args.threshold,
                    demo=args.demo,
                )
                if metrics is not None:
                    last_refresh = metrics.timestamp
                if out.isatty():
                    print("\033[2J\033[H", end="", file=out)
                print(
                    render_plain_dashboard(
                        metrics,
                        sysfs_path=args.sysfs_path,
                        error_message=error_message,
                        last_refresh=last_refresh,
                    ),
                    file=out,
                )
                print("Press Ctrl+C to stop monitoring.", file=out)
                out.flush()
                time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nBatteryGuard monitoring stopped cleanly.", file=err)
        return 0


def main(argv: Optional[list[str]] = None) -> int:
    """Entry point for BatteryGuard CLI."""
    args = parse_args(argv)
    return run_dashboard(args)


if __name__ == "__main__":
    raise SystemExit(main())
