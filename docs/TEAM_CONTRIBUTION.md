# Team 19 Contribution Plan (Editable)

**Course:** Operating Systems (`1BCS304`) — BMS Institute of Technology and Management  
**Project Number:** Team 19  
**Project Title:** Linux Kernel Module for Battery Monitoring (`BatteryGuard`)  

> **Note:** This table defines the suggested division of responsibilities and deliverables across the three Team 19 members for the **Teamwork (5 Marks)** evaluation rubric. Individual assignments and completion status can be updated before final submission.

---

## Team 19 Roster

- `1BY25CS186` — **Mohammed Sohrab**
- `1BY25CS340` — **Dakkipuram Pavan Kumar**
- `1TD25CS249` — **Ryan Mathews**

---

## Team Role Allocation (3 Members)

| Role | Assigned Member (Name & USN) | Primary Ownership | Key Deliverables | Status (Edit) |
| :--- | :--- | :--- | :--- | :--- |
| **Member 1** | **Dakkipuram Pavan Kumar (`1BY25CS340`)** *(Edit if reassigned)* | **Kernel Module, Power Supply API & Sysfs Integration** | `kernel/batteryguard.c` (`battery_name` module parameter, `power_supply_get_by_name()` / `power_supply_put()`, `power_supply_get_property()`, status conversion, `/sys/kernel/batteryguard/` `kobject` + `__KOBJ_ATTR_RO()` attributes, `pr_info`/`pr_warn`/`pr_err` logging, init/exit cleanup), `kernel/Makefile`, `checkpatch.pl` & `modinfo` verification. | `[Editable by Team]` |
| **Member 2** | **Mohammed Sohrab (`1BY25CS186`)** *(Edit if reassigned)* | **Python User-Space Dashboard & Data Processing** | `userspace/batteryguard/reader.py` (strict `/sys/kernel/batteryguard/` reading, error classification), `metrics.py` (`uV`/`uA`/`uW` conversion, labelled `V * \|I\|` fallback estimate, low-battery threshold), `dashboard.py` (Rich UI, plain fallback, `--once`, `--demo`, `Ctrl+C`), `userspace/pyproject.toml`. | `[Editable by Team]` |
| **Member 3** | **Ryan Mathews (`1TD25CS249`)** *(Edit if reassigned)* | **Testing, System Verification & Documentation** | `tests/` mock sysfs fixtures (`test_reader.py`, `test_metrics.py`, `test_dashboard.py`), `scripts/check_system.sh`, `scripts/build.sh`, runtime `insmod`/`dmesg`/`rmmod` verification, and architecture/learning/viva docs. | `[Editable by Team]` |

---

## Viva Preparation Checklist for Every Member

Regardless of primary module ownership, every team member must be able to explain:
1. Why BatteryGuard builds on top of the Linux Power Supply Framework rather than replacing the ACPI driver.
2. What happens when `insmod`, `cat /sys/kernel/batteryguard/capacity`, and `rmmod` are executed.
3. Why the Python dashboard reads `/sys/kernel/batteryguard/` instead of `/sys/class/power_supply/`.
4. How `N/A` and estimated power values are handled honestly without fabricating measurements.
