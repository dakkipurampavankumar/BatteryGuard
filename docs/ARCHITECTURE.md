# BatteryGuard System Architecture

This document describes the complete layered architecture of **BatteryGuard**, clearly separating existing Linux kernel infrastructure from the components developed by **Team 19** across kernel space and user space.

---

## 1. End-to-End Architecture Diagram

```mermaid
flowchart TD
    subgraph HW["Hardware & Firmware Layer (Existing)"]
        BAT["Physical Li-Ion Battery"]
        EC["Battery Management Hardware / Embedded Controller / Fuel Gauge"]
        BAT --> EC
    end

    subgraph KERNEL["Linux Kernel Space"]
        subgraph EXISTING_K["Existing Linux Kernel Infrastructure"]
            ACPI["Hardware-Specific Battery Driver (e.g. ACPI PNP0C0A / Fuel Gauge)"]
            PSF["Linux Power Supply Framework (drivers/power/supply)"]
            KLOG["Kernel Logging (printk / pr_info / pr_warn / pr_err)"]
            RING["Kernel Ring Buffer"]
        end

        subgraph TEAM_K["Team 19 Kernel Components"]
            BG_MOD["BatteryGuard LKM: kernel/batteryguard.c"]
            BG_SYSFS["Custom Read-Only Sysfs Interface: /sys/kernel/batteryguard/"]
        end

        EC --> ACPI
        ACPI --> PSF
        PSF -->|"power_supply_get_by_name / power_supply_get_property"| BG_MOD
        BG_MOD -->|"kobject_create_and_add + sysfs_create_group"| BG_SYSFS
        BG_MOD -->|"Lifecycle & capability logs only"| KLOG
        KLOG --> RING
    end

    subgraph USER["Linux User Space"]
        DMESG["dmesg Utility (Debugging Path)"]
        subgraph TEAM_U["Team 19 User-Space Application"]
            READER["reader.py (Reads /sys/kernel/batteryguard/)"]
            METRICS["metrics.py (Unit Conversion, Estimation, Thresholds)"]
            DASH["dashboard.py (Rich Terminal Dashboard + Plain Fallback)"]
            READER --> METRICS --> DASH
        end
        OUT["Live Battery Measurements, States & Low-Battery Warnings"]
        DASH --> OUT
    end

    BG_SYSFS -->|"open / read syscalls"| READER
    RING --> DMESG
```

---

## 2. Layer-by-Layer Breakdown

| Layer | Space | Ownership | Responsibility |
| :--- | :--- | :--- | :--- |
| **1. Physical Battery** | Hardware | Existing System | Chemical energy storage; exhibits terminal voltage, charge/discharge current, and state of charge. |
| **2. Battery Management Hardware / Firmware** | Hardware / Firmware | Existing System | Fuel-gauge IC or Embedded Controller (EC) + ACPI firmware that samples cell voltage, current/power, and remaining energy. |
| **3. Existing Hardware-Specific Linux Driver** | Kernel Space | Existing Linux Kernel | Platform/bus driver (on our test laptop, ACPI battery driver `PNP0C0A`) that communicates with EC/I2C/ACPI and registers a `struct power_supply` device. |
| **4. Linux Power Supply Framework** | Kernel Space | Existing Linux Kernel | Core kernel subsystem (`include/linux/power_supply.h`) that standardizes battery properties (`POWER_SUPPLY_PROP_*`) and units (`uV`, `uA`, `uW`, `%`) across all battery drivers. |
| **5. BatteryGuard Kernel Module (`batteryguard.ko`)** | Kernel Space | **Team 19** | Discovers the configured battery via `power_supply_get_by_name()`, queries properties via `power_supply_get_property()`, translates status enums to strings, and manages lifecycle safely. |
| **6. Custom Sysfs Interface (`/sys/kernel/batteryguard/`)** | Kernel-to-User ABI | **Team 19** | Read-only (`0444`) virtual files (`battery_name`, `capacity`, `status`, `voltage_now`, `current_now`, `power_now`) attached under `kernel_kobj`. |
| **7. Python Dashboard (`userspace/batteryguard/`)** | User Space | **Team 19** | Reads `/sys/kernel/batteryguard/` exclusively, converts micro-units (`uV`, `uA`, `uW`) into `V`, `A`, `W`, computes labelled `V * |I|` power estimates when hardware omits `power_now`, and flags low-battery alerts. |
| **8. Kernel Logging & Ring Buffer (`dmesg`)** | Kernel Space -> User Space | Existing Infrastructure + Team 19 log calls | Records module load, battery detection, initial unsupported-property warnings, errors, and module unload events for diagnostics. |

---

## 3. Why This Architecture? (Scope Clarification)

1. **Why not write a raw ACPI or I2C battery driver from scratch?**  
   Writing a hardware driver requires knowing board-specific EC ports or I2C fuel-gauge register maps (and would conflict with the kernel's already-loaded ACPI battery driver claiming `PNP0C0A`). Building on the **Linux Power Supply Framework** lets BatteryGuard work portably across laptops and embedded Linux boards that already expose a `power_supply` device.
2. **Why not read `/sys/class/power_supply/BAT0/` directly in Python?**  
   The educational goal of this Operating Systems project is to understand and implement the **kernel-space boundary** (LKM initialization/cleanup, kernel APIs, reference management, `kobject`/`sysfs` attribute callbacks, and `dmesg` diagnostics). Therefore, `reader.py` intentionally enforces reading `/sys/kernel/batteryguard/` and rejects `/sys/class/power_supply/` paths.

---

## 4. Complete Trace of One Battery-Reading Cycle

Suppose the user dashboard refreshes and reads **Capacity = 82%**:

1. **User space initiates read (`reader.py`):** Python calls `Path("/sys/kernel/batteryguard/capacity").read_text()`, which invokes the `openat()`, `read()`, and `close()` system calls into the Linux kernel.
2. **VFS & sysfs/kernfs dispatch:** The kernel Virtual File System (VFS) routes the `read()` syscall on `/sys/kernel/batteryguard/capacity` through `kernfs` and `kobj_sysfs_ops` to our module's `capacity_show()` callback in `kernel/batteryguard.c`.
3. **Battery lookup & reference acquisition (`batteryguard_read_prop`):** `capacity_show()` calls `batteryguard_emit_int_prop()`, which calls `power_supply_get_by_name(battery_name)` (default `"BAT0"`). This increments the target `struct power_supply` device's reference count so it cannot be freed mid-read.
4. **Property query (`power_supply_get_property`):** BatteryGuard requests `POWER_SUPPLY_PROP_CAPACITY`. The Power Supply core invokes the underlying driver's `.get_property()` callback (e.g., ACPI battery query), populating `val.intval = 82`.
5. **Reference release:** BatteryGuard immediately calls `power_supply_put(psy)` to release the reference.
6. **Sysfs formatting:** `sysfs_emit(buf, "%d\n", 82)` writes `"82\n"` safely into the kernel page buffer and returns the byte count.
7. **Return to user space:** The kernel copies `"82\n"` into Python's user-space buffer.
8. **Metric computation & UI rendering (`metrics.py`, `dashboard.py`):** Python parses `82`, checks `82 <= threshold_pct`, formats `82%` with its bar gauge, and renders the updated Rich terminal panel.

---

## 5. Data Path vs. Debugging / Logging Path

BatteryGuard cleanly separates **telemetry delivery** from **kernel diagnostics**:

| Aspect | Data Path | Debugging / Logging Path |
| :--- | :--- | :--- |
| **Mechanism** | `sysfs` virtual files (`/sys/kernel/batteryguard/*`) | `pr_info()`, `pr_warn()`, `pr_err()` -> `printk` ring buffer |
| **Audience** | User-space dashboard (`reader.py`) and `cat` | Developer / evaluator inspecting `dmesg` |
| **Frequency** | On demand (every 2 seconds when dashboard polls) | Lifecycle & rare events only (load, capability probe, errors, unload) |
| **Rule Followed** | One clean value per file; negative errno if unsupported | Never prints continuous sensor values into `dmesg` |
