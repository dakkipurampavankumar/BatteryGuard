# BatteryGuard 5-Minute Live Demonstration Guide

Use this timed script during your Operating Systems (`1BCS304`) evaluation to present **BatteryGuard** clearly and confidently.

---

## Pre-Demo Setup (Before the Examiner Arrives)

1. Open a terminal inside the `BatteryGuard` project directory.
2. Verify system readiness (read-only):
   ```bash
   bash scripts/check_system.sh
   ```
3. Ensure `kernel/batteryguard.ko` is built cleanly for the currently booted kernel:
   ```bash
   make clean && make module
   ```
4. Keep your laptop charger accessible so you can unplug/replug it live during Minute 3–4.

---

## Minute 0:00 – 1:00 | Architecture & Problem Statement

**What to show:** Open `README.md` or [ARCHITECTURE.md](ARCHITECTURE.md) Mermaid diagram.

**What to say:**
> "Our project, **BatteryGuard (Team 19)**, solves continuous battery monitoring at the Linux kernel level. Instead of writing a hardware driver from scratch that conflicts with the laptop's built-in ACPI driver, our loadable kernel module (`batteryguard.ko`) connects to Linux's existing **Power Supply Framework**, exposes clean read-only files under `/sys/kernel/batteryguard/`, and feeds a Python terminal dashboard. We also use the kernel ring buffer (`dmesg`) strictly for lifecycle diagnostics."

Run quick pre-check:
```bash
ls /sys/class/power_supply/
modinfo kernel/batteryguard.ko
```
Point out:
- `BAT0` (or `BAT1` on your machine) is the existing power supply device.
- `vermagic` matches `uname -r` and `parm: battery_name` makes the target configurable.

---

## Minute 1:00 – 2:00 | Loading the Kernel Module & Checking `dmesg`

**What to run:**
```bash
sudo insmod kernel/batteryguard.ko battery_name=BAT0
lsmod | grep batteryguard
sudo dmesg | grep batteryguard | tail -n 10
```

**What to highlight to the examiner:**
- Show `Battery device 'BAT0' detected`.
- If `current_now` prints a `pr_warn` (`Property 'current_now' unavailable on 'BAT0'`), point it out proudly: *"Our laptop's ACPI battery exposes `voltage_now` and `power_now`, not `current_now`—and our module detects and logs that cleanly once at startup without spamming `dmesg`."*
- Show `Sysfs interface created at /sys/kernel/batteryguard`.

---

## Minute 2:00 – 3:00 | Inspecting the Custom Sysfs Interface

**What to run:**
```bash
ls -l /sys/kernel/batteryguard/
cat /sys/kernel/batteryguard/battery_name
cat /sys/kernel/batteryguard/capacity
cat /sys/kernel/batteryguard/status
cat /sys/kernel/batteryguard/voltage_now
cat /sys/kernel/batteryguard/power_now
```
*(Optional: try `cat /sys/kernel/batteryguard/current_now` to demonstrate honest kernel error propagation when hardware doesn't support it—it returns an OS error rather than a fake `0`.)*

**What to highlight:**
- Permissions are `-r--r--r--` (`0444`, read-only).
- Numeric values follow kernel units: `%`, microvolts (`uV`), microwatts (`uW`).
- `status` is converted from an integer enum into a human string (`Full`, `Charging`, `Discharging`).

---

## Minute 3:00 – 4:15 | Live Python Dashboard & Charger Transition

**What to run:**
First demonstrate a single refresh, then launch the live 2-second monitor:
```bash
PYTHONPATH=userspace python3 -m batteryguard.dashboard --once
PYTHONPATH=userspace python3 -m batteryguard.dashboard --interval 2 --threshold 20
```

**Live interaction:**
1. Unplug the AC charger -> wait ~2–4 seconds -> point out `Charging Status` changing to `Discharging`, `Charge Indicator` changing to `[DISCHARGING]`, and `Power Consumption` changing from `0.00 W` to active battery discharge wattage.
2. Plug the AC charger back in -> point out `Charging` / `Full` transition.
3. Press `Ctrl+C` -> point out the clean shutdown message (`BatteryGuard monitoring stopped cleanly.`).

*(If demonstrating UI without root on a locked-down machine, run `PYTHONPATH=userspace python3 -m batteryguard.dashboard --demo --once` and explicitly point out the yellow `DEMO DATA MODE` banner.)*

---

## Minute 4:15 – 5:00 | Clean Unload & Automated Unit Tests

**What to run:**
```bash
sudo rmmod batteryguard
sudo dmesg | grep batteryguard | tail -n 5
ls /sys/kernel/batteryguard/   # Confirms removal: No such file or directory
make test
```

**Closing summary:**
- Show `BatteryGuard unloaded` in `dmesg`.
- Confirm `/sys/kernel/batteryguard/` is completely removed (`rmmod` cleaned up all kobject & attribute resources).
- Show all 25 Python unit tests passing (`Ran 25 tests ... OK`).

---

## Common Errors & Troubleshooting

| Error | Cause | Fix |
| :--- | :--- | :--- |
| `insmod: ERROR: could not insert module: No such device` | Target battery isn't named `BAT0` (e.g., `BAT1`). | Check `ls /sys/class/power_supply/` and pass `battery_name=BAT1`. |
| `insmod: ERROR: could not insert module: Operation not permitted` or `Key was rejected by service` | Secure Boot / kernel module signature enforcement blocks unsigned `.ko` files. | Test in a Linux VM without Secure Boot, or sign `batteryguard.ko` with a MOK key (do not disable security features without system owner consent). |
| `insmod: ERROR: could not insert module: Invalid module format` | Kernel updated without rebooting (`uname -r` != built headers). | Reboot into matching kernel, then run `make clean && make module`. |
| `make: *** /lib/modules/.../build: No such file or directory` | Kernel headers package missing. | Install headers (`linux-headers` on Arch, `linux-headers-$(uname -r)` on Ubuntu). |
| `ModuleNotFoundError: No module named 'batteryguard'` | Ran `python3 -m batteryguard.dashboard` without `PYTHONPATH`. | Run from root with `PYTHONPATH=userspace` or `cd userspace` first. |
| Dashboard says `No module named 'rich'` | `rich` not installed; actually handled automatically! | Our code automatically falls back to plain-text mode (`RICH_AVAILABLE = False`), or install `python-rich`. |
