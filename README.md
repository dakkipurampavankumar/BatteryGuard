# BatteryGuard — Linux Kernel-Level Battery Monitoring System

**Institution:** BMS Institute of Technology and Management (BMSIT&M), Bengaluru  
**Course:** Operating Systems (`1BCS304`)  
**Project Number:** Team 19  
**Team Members:** Mohammed Sohrab (`1BY25CS186`), Dakkipuram Pavan Kumar (`1BY25CS340`), Ryan Mathews (`1TD25CS249`)  
**Official Project Title:** Linux Kernel Module for Battery Monitoring  

---

## Problem Statement

> *"Battery-powered embedded systems require continuous monitoring of battery voltage, charging status, and power consumption for IoT system."*

## Project Objective

Develop a working Linux loadable kernel module (`batteryguard.ko`) prototype that reads battery telemetry from the Linux kernel's existing Power Supply Framework, exposes the data through a clean custom read-only `sysfs` interface (`/sys/kernel/batteryguard/`), and pairs it with a Python user-space terminal dashboard for continuous monitoring, unit conversion, unavailable-property handling, and low-battery alerts.

> **Important Architectural Distinction:**  
> BatteryGuard does **not** replace the existing hardware/ACPI battery driver, implement raw ACPI/I2C/SMBus fuel-gauge register reads, or build a new Linux kernel. Instead, it is a genuine kernel-space monitoring module built on top of the existing Linux Power Supply Framework (`power_supply_get_by_name()` and `power_supply_get_property()`).

---

## Features

- **Configurable Battery Discovery (`kernel/batteryguard.c`):** Accepts `battery_name=<name>` as a module parameter (default `BAT0`), detects missing devices gracefully (`-ENODEV`), and manages kernel references safely per read (`power_supply_get_by_name()` / `power_supply_put()`).
- **Custom Read-Only Sysfs Interface (`/sys/kernel/batteryguard/`):** Exposes `battery_name`, `capacity`, `status`, `voltage_now`, `current_now`, and `power_now` with `0444` read-only permissions via a kernel `kobject` under `kernel_kobj`.
- **Honest Unavailable-Property Handling:** Propagates real kernel error codes (such as `-ENODATA` / `-EINVAL`) when hardware does not support a property instead of fabricating zeros.
- **Controlled Kernel Logging:** Logs initialization, battery detection, sysfs creation, initial property unavailability warnings, errors, and unload events to the kernel ring buffer (`dmesg`) without spamming continuous readings.
- **Rich Terminal Dashboard (`userspace/batteryguard/dashboard.py`):** Displays battery overview, charge/discharge indicator, electrical units (`V`, `A`, `W`), labelled power fallback estimation (`V × |I|`) when hardware omits `power_now`, low-battery warnings, unavailable indicators (`N/A`), and a plain-text fallback if `rich` is absent.
- **Explicit Demo Mode (`--demo`):** Demonstrates the UI with clearly flagged **`DEMO DATA`** fixtures when the kernel module is not loaded.
- **Automated Test Suite (`tests/`):** 25 Python `unittest` cases using mock sysfs fixtures, plus Kbuild compilation and Linux `checkpatch.pl` verification.

---

## System Architecture

```mermaid
flowchart TD
    HW["Physical Battery"] --> FW["Battery Management Hardware / Firmware"]
    FW --> DRV["Existing Hardware-Specific Linux Driver (e.g., ACPI Battery)"]
    DRV --> PSF["Linux Power Supply Framework (Existing Kernel Infrastructure)"]
    PSF -->|"power_supply_get_by_name / get_property"| LKM["BatteryGuard Kernel Module (Team 19 - Kernel Space)"]
    LKM -->|"kobject + sysfs_create_group"| SYSFS["Custom Read-Only Sysfs: /sys/kernel/batteryguard/ (Team 19 - Kernel ABI)"]
    SYSFS -->|"open / read syscalls"| DASH["Python User-Space Dashboard (Team 19 - User Space)"]
    DASH --> OUT["Battery Measurements, Units & Low-Battery Warnings"]

    LKM -->|"pr_info / pr_warn / pr_err"| KLOG["Kernel Logging Functions"]
    KLOG --> RING["Kernel Ring Buffer"]
    RING --> DMESG["dmesg (Debugging Path)"]
```

### Component Ownership & Privilege Boundary

| Component | Layer / Privilege | Ownership |
| :--- | :--- | :--- |
| Physical battery & EC/PMIC firmware | Hardware / Firmware | Existing System Hardware |
| ACPI / fuel-gauge battery driver | Kernel Space | Existing Linux Kernel |
| Linux Power Supply Framework | Kernel Space | Existing Linux Kernel |
| `kernel/batteryguard.c` (`batteryguard.ko`) | Kernel Space | **Developed by Team 19** |
| `/sys/kernel/batteryguard/*` | Kernel-to-User ABI (`sysfs`) | **Developed by Team 19** |
| Kernel ring buffer & `dmesg` | Kernel Space / Diagnostic | Existing Linux Kernel |
| `userspace/batteryguard/` (`reader.py`, `metrics.py`, `dashboard.py`) | User Space | **Developed by Team 19** |

---

## Technologies Used

- **Kernel Space:** C, Linux Loadable Kernel Module (LKM), Linux Power Supply Framework (`<linux/power_supply.h>`), `kobject` & `sysfs` (`<linux/kobject.h>`, `<linux/sysfs.h>`), Kbuild.
- **User Space:** Python 3, `rich` terminal UI library (with plain-text fallback), `argparse`.
- **Testing & Tooling:** Python `unittest`, mock sysfs fixtures, `make`, `modinfo`, `nm`, Linux `checkpatch.pl`.

---

## Software & Hardware Requirements

Verified development environment used during build and static checks:
- **OS:** Arch Linux (kernel `7.3.11-arch1-2 x86_64`)
- **Kernel Headers:** `/lib/modules/7.3.11-arch1-2/build` (`linux-headers`)
- **Compiler & Build:** `gcc 16.2.1`, GNU `make 4.4.1`
- **Python:** Python `3.14.10` (requires Python `>= 3.10`), `rich 15.0.0` (optional; plain fallback works without it)
- **Hardware Battery Tested For Inspection:** `/sys/class/power_supply/BAT0` (Hewlett-Packard Li-ion via ACPI `PNP0C0A`; exposes `capacity`, `status`, `voltage_now`, `power_now`, and omits `current_now`).

---

## Installation of Dependencies

Run the read-only system checker first to see what is installed on your machine:

```bash
bash scripts/check_system.sh
```

If kernel build headers or Python Rich are missing, install them manually for your distribution:

- **Arch Linux:**
  ```bash
  sudo pacman -S base-devel linux-headers python python-rich
  ```
- **Ubuntu / Debian:**
  ```bash
  sudo apt update
  sudo apt install build-essential linux-headers-$(uname -r) python3 python3-rich
  ```
- **Fedora:**
  ```bash
  sudo dnf install gcc make kernel-devel-$(uname -r) python3 python3-rich
  ```

---

## Build Instructions

Compile the kernel module without root privileges:

```bash
git clone https://github.com/dakkipurampavankumar/BatteryGuard.git
cd BatteryGuard
make module
```

Or run both module compilation and all Python unit tests together:

```bash
bash scripts/build.sh
```

---

## Loading & Unloading Instructions (Manual Privileged Commands)

> **Safety Note:** Loading kernel modules requires administrator privileges (`sudo`). The commands below are run manually by the student/user on a Linux machine with kernel module loading enabled (Secure Boot may require signing or disabling Secure Boot in firmware if module signature enforcement rejects unsigned `.ko` files).

1. **Check available battery names first:**
   ```bash
   ls /sys/class/power_supply/
   ```
2. **Load the module** (replace `BAT0` if your laptop uses `BAT1`):
   ```bash
   sudo insmod kernel/batteryguard.ko battery_name=BAT0
   ```
3. **Verify kernel log messages:**
   ```bash
   sudo dmesg | grep batteryguard
   ```
4. **Inspect the custom sysfs interface:**
   ```bash
   ls -l /sys/kernel/batteryguard/
   cat /sys/kernel/batteryguard/battery_name
   cat /sys/kernel/batteryguard/capacity
   cat /sys/kernel/batteryguard/status
   cat /sys/kernel/batteryguard/voltage_now
   cat /sys/kernel/batteryguard/power_now
   ```
   *(Note: if `current_now` is unsupported by your hardware driver, `cat /sys/kernel/batteryguard/current_now` returns an OS error such as `Invalid argument` or `No data available`—this is expected.)*
5. **Unload the module when finished:**
   ```bash
   sudo rmmod batteryguard
   sudo dmesg | tail -n 10
   ls /sys/kernel/batteryguard/   # Should report No such file or directory
   ```

---

## Dashboard Instructions

Run from the `BatteryGuard` project root (or install editable with `pip install -e ./userspace`):

- **Single refresh (live kernel module required):**
  ```bash
  PYTHONPATH=userspace python3 -m batteryguard.dashboard --once
  ```
- **Continuous live dashboard (refreshes every 2 seconds by default; `Ctrl+C` to exit):**
  ```bash
  PYTHONPATH=userspace python3 -m batteryguard.dashboard
  ```
- **Custom refresh interval and low-battery threshold:**
  ```bash
  PYTHONPATH=userspace python3 -m batteryguard.dashboard --interval 5 --threshold 25
  ```
- **Plain-text mode (no Rich formatting):**
  ```bash
  PYTHONPATH=userspace python3 -m batteryguard.dashboard --once --plain
  ```
- **UI Demonstration without loading the module (clearly labelled `DEMO DATA`):**
  ```bash
  PYTHONPATH=userspace python3 -m batteryguard.dashboard --demo --once
  ```

---

## Testing Instructions

- **Run all 25 Python unit tests (uses mock sysfs fixtures; no kernel module required):**
  ```bash
  make test
  ```
- **Check kernel module metadata and symbols:**
  ```bash
  modinfo kernel/batteryguard.ko
  nm -u kernel/batteryguard.ko
  ```
- **Run Linux kernel coding-style check:**
  ```bash
  /lib/modules/$(uname -r)/build/scripts/checkpatch.pl --no-tree -f kernel/batteryguard.c
  ```

See [docs/TESTING.md](docs/TESTING.md) for recorded build/unit test outputs and runtime integration verification.

---

## Limitations

- Depends on an existing Linux battery driver registered with the Power Supply Framework; it cannot read batteries that lack a kernel driver.
- Exposes read-only telemetry only (`0444`); does not support charging threshold control or hardware writes.
- Properties omitted by the underlying hardware driver (for example, `current_now` on HP `BAT0`) remain unavailable (`N/A` in user space).
- Continuous monitoring uses periodic sysfs polling (default 2s) rather than kernel netlink/uevent push notifications.

## Future Improvements

- Expose optional additional Power Supply properties when supported (`cycle_count`, `temp`, `energy_now`, `energy_full`, `time_to_empty_now`).
- Add `power_supply_reg_notifier()` support or `sysfs_notify()` to wake user space immediately on status transitions instead of fixed polling.
- Support monitoring multiple batteries dynamically (e.g., dual-battery laptops `BAT0` + `BAT1`) using subdirectories under `/sys/kernel/batteryguard/`.

---

## Documentation Index

- [Architecture Guide](docs/ARCHITECTURE.md)
- [Beginner Learning Guide](docs/LEARNING_GUIDE.md)
- [Kernel Module Explained](docs/KERNEL_MODULE_EXPLAINED.md)
- [Viva Preparation (35 Q&As)](docs/VIVA_PREPARATION.md)
- [5-Minute Demonstration Guide](docs/DEMONSTRATION_GUIDE.md)
- [Testing & Verification](docs/TESTING.md)
- [Team Contribution Plan](docs/TEAM_CONTRIBUTION.md)
