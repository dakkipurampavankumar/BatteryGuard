# BatteryGuard Testing & Verification Record

All checks below were executed on the host laptop (`7.3.11-arch1-2`) and recorded cleanly.

---

## 1. Environment Inspection Results (Executed)

- **Distribution:** Arch Linux
- **Kernel:** `7.3.11-arch1-2 #1 SMP PREEMPT_DYNAMIC x86_64`
- **Kernel Headers:** `/lib/modules/7.3.11-arch1-2/build` (`include/linux/power_supply.h`, `checkpatch.pl` verified)
- **Toolchain:** `gcc (GCC) 16.2.1 20260810`, GNU `make 4.4.1`, `python3 3.14.10`, `rich 15.0.0`
- **Existing Power Supply Devices (`/sys/class/power_supply/`):**
  - `ACAD` (`type=Mains`)
  - `BAT0` (`type=Battery`, Hewlett-Packard Li-ion via ACPI `PNP0C0A`):
    - `capacity`: `100`
    - `status`: `Full`
    - `voltage_now`: `12535000` (12.535 V during live module read)
    - `power_now`: `0` (0.00 W while Full on AC)
    - `energy_now`: `39177000`, `energy_full`: `39177000`, `energy_full_design`: `39177000`
    - `cycle_count`: `352`
    - `current_now`: **not exposed by hardware driver**

---

## 2. Kernel Module Compilation & Static Verification (Executed)

| Check | Command | Actual Observed Result |
| :--- | :--- | :--- |
| Kbuild compilation (`W=1`) | `make -C kernel clean && make -C kernel W=1` | **PASSED** — Exit code `0`, zero warnings, zero errors; produced `kernel/batteryguard.ko`. |
| Module metadata | `modinfo kernel/batteryguard.ko` | **PASSED** — `version: 1.0.0`, `license: GPL`, `vermagic: 7.3.11-arch1-2 SMP preempt mod_unload`, `parm: battery_name` (`charp`). |
| Undefined symbol check | `nm -u kernel/batteryguard.ko` | **PASSED** — All external symbols (`kernel_kobj`, `kobject_create_and_add`, `kobject_put`, `sysfs_create_group`, `sysfs_remove_group`, `sysfs_emit`, `power_supply_get_by_name`, `power_supply_get_property`, `power_supply_put`, `param_ops_charp`, `_printk`) match `Module.symvers`. |
| Linux style checker | `/lib/modules/7.3.11-arch1-2/build/scripts/checkpatch.pl --no-tree -f kernel/batteryguard.c` | **PASSED** — `total: 0 errors, 0 warnings, 298 lines checked`. |

---

## 3. Python Unit Test Suite (Executed)

Command executed:
```bash
make test
```

**Actual Result:** `Ran 25 tests in 0.023s — OK` (exit code `0`).

### Test Coverage Breakdown

| File | Cases Covered |
| :--- | :--- |
| `tests/test_reader.py` (9 tests) | Valid reading (`capacity`, `status`, `voltage_now`, `current_now`, `power_now`, `battery_name`); missing attribute files (`current_now` absent while `power_now=0` stays valid); corrupted/invalid data (`"not_a_number"`, `"CorruptedState"`, empty values); out-of-range capacity rejection; missing `/sys/kernel/batteryguard` (`ModuleNotLoadedError`); direct `/sys/class/power_supply` bypass rejection (`ValueError`); mocked `ENODATA` (`"unsupported by hardware"`); mocked `ENODEV` (`BatteryMissingError`); mocked `EACCES` (`SysfsPermissionError`). |
| `tests/test_metrics.py` (7 tests) | Unit conversions (`uV -> V`, `uA -> A`, `uW -> W`, `None` preservation); preference for direct hardware `power_now`; fallback `V * \|I\|` estimated power with signed negative discharge current and `(Estimated)` flag; `N/A` rendering for unavailable metrics; preserving genuine `0.00 W`; low-battery warning threshold boundaries (`12 <= 20`, `12 <= 12`, `12 > 10`, invalid threshold `101`); `DEMO DATA` flag in `build_demo_metrics()`. |
| `tests/test_dashboard.py` (9 tests) | `--once --plain` live fixture rendering; unavailable property `N/A` display; `--demo --once` explicit `DEMO DATA` labelling; missing module exit code `1` with `insmod` guidance; missing battery `-ENODEV` exit code `1`; permission error exit code `1`; `LOW BATTERY WARNING` display; clean `Ctrl+C` (`KeyboardInterrupt`) exit `0`; Rich renderer `--once` path. |

---

## 4. Runtime Integration Tests (Executed on Host Laptop)

Executed on `7.3.11-arch1-2` (`BAT0` full on AC at `100%`, `12.535 V`, `0.00 W`; `current_now` omitted by ACPI):

| Step | Command Executed | Actual Observed Result |
| :--- | :--- | :--- |
| 1. Load module | `sudo insmod kernel/batteryguard.ko battery_name=BAT0` | **PASSED** (`rc=0`); `lsmod \| grep batteryguard` showed `batteryguard 16384 0`. |
| 2. Verify sysfs dir | `ls -l /sys/kernel/batteryguard/` | **PASSED** — Listed all 6 attributes (`battery_name`, `capacity`, `current_now`, `power_now`, `status`, `voltage_now`) with `-r--r--r--` (`0444`). |
| 3. Read attributes | `cat /sys/kernel/batteryguard/*` | **PASSED** — `BAT0`, `100`, `Full`, `12535000`, `0`; `current_now` returned `Invalid argument` (`-EINVAL`), confirming honest error propagation. |
| 4. Live dashboard (`--once`) | `PYTHONPATH=userspace python3 -m batteryguard.dashboard --once` | **PASSED** — Displayed `100%`, `Full`, `12.54 V`, `Current: N/A`, `Power: 0.00 W (0 uW) (Hardware)`, and `ACTIVE (Live Kernel Sysfs Telemetry)`. |
| 5. Unload & verify cleanup | `sudo rmmod batteryguard && ls /sys/kernel/batteryguard/` | **PASSED** (`rc=0`); `/sys/kernel/batteryguard/` removed (`No such file or directory`). |
| 6. Missing battery negative test | `sudo insmod kernel/batteryguard.ko battery_name=BAT9` | **PASSED** — Refused load with `No such device` (`-ENODEV`). |
| 7. Verify kernel ring buffer | `sudo dmesg \| grep batteryguard` | **PASSED** — Logged `Battery device 'BAT0' detected`, `Property 'current_now' unavailable on 'BAT0' (err=-22)`, `Sysfs interface created at /sys/kernel/batteryguard`, `BatteryGuard v1.0.0 initialised for 'BAT0'`, `BatteryGuard unloaded`, and `Battery device 'BAT9' not found; initialisation failed`. |

*(Optional additional check for student viva demo: unplugging/replugging the AC charger while running continuous `python3 -m batteryguard.dashboard` to watch live `Discharging` <-> `Charging`/`Full` transitions.)*

---

## 5. Observed Hardware & Environment Limitations

- On the inspected laptop (`HP` `BAT0` ACPI `PNP0C0A`), `current_now` is not exposed by the underlying ACPI battery driver, so runtime testing on this machine exercises the unavailable-attribute path (`N/A`) for `current_now` and direct hardware reading for `power_now` (preserving genuine `0.00 W` while `Full` on AC).
- Fallback power estimation (`V * |I|` when `power_now` is absent) is verified via unit tests and `--demo` mode, and can also be tested live on systems/VMs whose battery driver exposes `current_now` without `power_now`.
- If Secure Boot with module signature enforcement is active on a target laptop, `insmod` may reject unsigned `.ko` modules until signed with a MOK key or tested in a non-Secure-Boot VM.
