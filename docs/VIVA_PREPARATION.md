# BatteryGuard Viva Preparation Guide (35 Questions & Answers)

This guide covers fundamental Operating Systems concepts, Linux kernel programming, our BatteryGuard architecture, and common follow-up questions asked during project evaluations.

---

## Section A: Operating Systems & Kernel Fundamentals

### 1. What is the difference between kernel space and user space?
**Answer:** User space is where normal applications (like our Python dashboard) execute with restricted CPU privileges (Ring 3 on x86_64) and isolated virtual memory. Kernel space is where the core Linux OS and loadable kernel modules (`batteryguard.ko`) run with full hardware privilege (Ring 0) and shared kernel memory.  
**Follow-up:** *Why can't our C module use `printf()` or `malloc()`?*  
Because standard C library (`libc`) runs in user space and relies on OS system calls. Inside kernel space, there is no `libc`; we use kernel APIs such as `pr_info()`/`printk()` and `sysfs_emit()`.

### 2. What is a Loadable Kernel Module (LKM), and why is it useful?
**Answer:** An LKM is compiled kernel object code (`.ko`) that can be dynamically inserted into (`insmod`) and removed from (`rmmod`) a running Linux kernel without recompiling the whole kernel or rebooting. This speeds up driver development, debugging, and modular hardware support.

### 3. What is a device driver, and did we write a hardware battery driver?
**Answer:** A device driver is kernel code that controls hardware directly (for instance, talking over ACPI, I2C, or SPI) and exposes a standard OS interface. **No, we did not write a hardware-specific battery driver or replace the ACPI driver.** We built a kernel-space monitoring module (`batteryguard.ko`) on top of Linux's existing **Power Supply Framework**, which already receives telemetry from the laptop's ACPI battery driver.

### 4. What happens at the hardware/CPU level when Python reads a file from `/sys/kernel/batteryguard/`?
**Answer:** Python calls `openat()`, `read()`, and `close()` **system calls**. A system call triggers a controlled CPU privilege transition from User Mode to Kernel Mode (`syscall` instruction on x86_64). The kernel's Virtual File System (VFS) routes the read to `sysfs`/`kernfs`, which invokes our module's `*_show()` C function and copies the resulting string back to Python's user buffer.

### 5. What is the Linux Power Supply Framework?
**Answer:** It is a core kernel subsystem (`drivers/power/supply/`, header `<linux/power_supply.h>`) that standardizes how batteries, AC adapters, and USB chargers expose data across diverse hardware. Drivers register a `struct power_supply`, and consumers query properties using `power_supply_get_property()` with enum keys like `POWER_SUPPLY_PROP_CAPACITY`.

### 6. Why did we build on the Power Supply Framework instead of reading ACPI ports or I2C registers directly?
**Answer:**
1. The laptop's existing ACPI battery driver (`PNP0C0A`) already owns that hardware interface.
2. Direct hardware registers differ across every laptop vendor and SoC.
3. Using the Power Supply Framework makes BatteryGuard hardware-independent, safe, and portable across ACPI laptops and embedded Linux boards (e.g., Raspberry Pi / BeagleBone fuel gauges).

---

## Section B: Sysfs, Kernel Ring Buffer, and Logging

### 7. What is `sysfs`, and how is it different from `/dev` or `/proc`?
**Answer:**
- `sysfs` (`/sys`) is a virtual filesystem designed for structured kernel objects, devices, and single-value attributes (one value per file).
- `/dev` exposes device special files (character/block nodes like `/dev/tty0`) for stream or block I/O.
- `/proc` originally exposed process information (`/proc/<pid>`) and miscellaneous system info.
In BatteryGuard, `/sys/kernel/batteryguard/` follows modern Linux `sysfs` rules: one clean value per read-only (`0444`) attribute.

### 8. Why does BatteryGuard live under `/sys/kernel/batteryguard/` instead of `/sys/class/power_supply/`?
**Answer:** `/sys/class/power_supply/` is owned by the Linux Power Supply class for registered power supply hardware drivers (like `BAT0` and `ACAD`). BatteryGuard is a custom monitoring interface attached to `kernel_kobj` (`/sys/kernel/`), cleanly distinguishing our custom module's ABI from the existing system drivers.

### 9. Explain `kobject` and `attribute_group` in our code.
**Answer:** A `struct kobject` represents a directory in `sysfs`. Calling `kobject_create_and_add("batteryguard", kernel_kobj)` creates `/sys/kernel/batteryguard/`. An `attribute_group` bundles our 6 `kobj_attribute` descriptors (`battery_name`, `capacity`, `status`, `voltage_now`, `current_now`, `power_now`) so `sysfs_create_group()` creates all 6 files atomically and `sysfs_remove_group()` removes them cleanly.

### 10. Why do we use `sysfs_emit()` instead of `sprintf()` or `snprintf()`?
**Answer:** `sysfs_emit()` is Linux's modern helper (available since Linux 5.10 and verified in our 7.3.11 `<linux/sysfs.h>`) specifically for sysfs `show()` callbacks. It guarantees output never overflows the kernel's `PAGE_SIZE` (4096-byte) sysfs buffer and warns if misused on an unaligned buffer.

### 11. What is the kernel ring buffer, and how do `printk` and `dmesg` relate to it?
**Answer:** The kernel ring buffer is a fixed-size circular buffer in kernel RAM that stores kernel log messages. `printk()` (wrapped by `pr_info()`, `pr_warn()`, `pr_err()`) writes formatted log lines with severity levels into this buffer. The user-space `dmesg` tool reads and prints entries from that ring buffer.

### 12. Why shouldn't BatteryGuard print battery voltage or percentage into `dmesg` every 2 seconds?
**Answer:** Because the kernel ring buffer is circular and fixed-size: continuous polling logs would spam `dmesg` and overwrite critical kernel warnings from storage, networking, or USB subsystems. `dmesg` is for diagnostics (init, capability probe, errors, unload); `sysfs` is the telemetry data interface.

### 13. What does `#define pr_fmt(fmt) KBUILD_MODNAME ": " fmt` do?
**Answer:** It tells kernel logging macros (`pr_info`, `pr_warn`, `pr_err`) to automatically prepend `"batteryguard: "` to every log message, making `sudo dmesg | grep batteryguard` clean and reliable.

---

## Section C: Kernel Module Implementation & APIs

### 14. Walk through what `batteryguard_init()` does step by step.
**Answer:**
1. Validates `battery_name` is non-NULL and non-empty (`-EINVAL` otherwise).
2. Calls `power_supply_get_by_name(battery_name)` to verify the target battery exists (`-ENODEV` if not found).
3. Logs detection and calls `batteryguard_probe_properties(psy)` once to warn about unsupported properties in `dmesg`, then calls `power_supply_put(psy)`.
4. Creates `/sys/kernel/batteryguard/` via `kobject_create_and_add("batteryguard", kernel_kobj)`.
5. Creates the 6 sysfs files via `sysfs_create_group()`. If that fails, it unwinds by calling `kobject_put(batteryguard_kobj)` before returning the error.
6. Logs initialization success.

### 15. What does `batteryguard_exit()` do, and why does order matter?
**Answer:** First it calls `sysfs_remove_group(batteryguard_kobj, &batteryguard_attr_group)` to remove the 6 attribute files, then calls `kobject_put(batteryguard_kobj)` to drop the kref and remove `/sys/kernel/batteryguard/`, and finally logs `"BatteryGuard unloaded"`. Order matters because attributes belong to the `kobject` directory and must be torn down before releasing the `kobject`.

### 16. How does BatteryGuard handle missing batteries at load time vs. runtime?
**Answer:**
- **Load time:** If `insmod batteryguard.ko battery_name=BAT9` cannot find `BAT9`, `power_supply_get_by_name()` returns `NULL`, `batteryguard_init()` logs an error, creates no sysfs files, and returns `-ENODEV` so `insmod` fails cleanly.
- **Runtime:** If the battery disappears after loading, each sysfs callback calls `power_supply_get_by_name()`, gets `NULL`, and returns `-ENODEV` to Python, which raises `BatteryMissingError` and displays an error panel without crashing.

### 17. Why do we acquire and release `struct power_supply *` on every sysfs read instead of storing it globally?
**Answer:** Storing a global `struct power_supply *` from `init` to `exit` risks holding a stale pointer if the battery driver reloads or hot-unplugs, and would require locking across concurrent readers. Acquiring via `power_supply_get_by_name()` and releasing via `power_supply_put()` inside `batteryguard_read_prop()` guarantees every read sees a live device, prevents reference leaks, and stays lock-free and thread-safe.

### 18. Follow-up: What happens if you call `power_supply_get_by_name()` and forget `power_supply_put()`?
**Answer:** The device reference count leaks upward on every sysfs read. As a result, the underlying battery driver could never be unloaded cleanly and memory for `struct power_supply` could never be freed.

### 19. How does `batteryguard.c` convert charging status into strings?
**Answer:** `power_supply_get_property(..., POWER_SUPPLY_PROP_STATUS, &val)` returns an integer enum (`POWER_SUPPLY_STATUS_CHARGING`, `DISCHARGING`, `NOT_CHARGING`, `FULL`, `UNKNOWN`). `batteryguard_status_str()` uses a `switch` statement on those exact kernel constants to return readable strings like `"Charging"` or `"Full"`.

### 20. What units do Linux Power Supply properties use, and why not convert to Volts/Watts inside the kernel?
**Answer:** Linux Power Supply standard units are percentage (`capacity`), **microvolts (`uV`)**, **microamps (`uA`)**, and **microwatts (`uW`)**. We preserve integer micro-units in the kernel because floating-point arithmetic (`float`/`double`) is avoided in kernel space (CPU FPU/SIMD registers aren't saved on kernel entry by default). User-space Python safely performs floating-point division by `1,000,000`.

### 21. Why is `MODULE_LICENSE("GPL")` mandatory in `batteryguard.c`?
**Answer:** Symbols such as `power_supply_get_by_name`, `power_supply_get_property`, `kernel_kobj`, `kobject_create_and_add`, `sysfs_create_group`, and `sysfs_emit` are exported with `EXPORT_SYMBOL_GPL` in Linux. If a module specifies a proprietary license, `modpost` and the kernel loader refuse to link those GPL-only symbols.

### 22. What does `module_param(battery_name, charp, 0444)` achieve?
**Answer:** It lets an administrator or student pass `battery_name=BAT1` when running `insmod`, avoiding hardcoded laptop-specific device names. The permission `0444` exposes the parameter read-only under `/sys/module/batteryguard/parameters/battery_name`.

---

## Section D: Hardware Behaviour, Power Calculation & Error Handling

### 23. What happens on hardware that does not support a property, such as `current_now` on our test HP laptop?
**Answer:** `power_supply_get_property()` returns a negative kernel error code (such as `-EINVAL` or `-ENODATA`). Our kernel module propagates that error directly from the sysfs `show()` callback rather than returning `0`. In Python, `reader.py` catches `OSError` (`EINVAL`/`ENODATA`/`EOPNOTSUPP`), marks `current_now` unavailable (`None`), and the dashboard displays `N/A`.

### 24. Why shouldn't the kernel return `0` when `current_now` or `power_now` is unsupported?
**Answer:** Because `0` is a valid real measurement! On our test HP laptop (`BAT0`), when `status` is `Full` and plugged into AC power, `power_now` genuinely reads `0` uW (0.00 W battery draw). Returning `0` for an unsupported sensor would make "zero watts" indistinguishable from "sensor not present."

### 25. How is power consumption determined if hardware omits `power_now`?
**Answer:** First, BatteryGuard queries `POWER_SUPPLY_PROP_POWER_NOW` directly from hardware. If hardware omits `power_now` (`None`) while both `voltage_now` (`uV`) and `current_now` (`uA`) are available, `metrics.py` computes an estimated power magnitude:
$$P_{\mu\text{W}} = \left\lfloor \frac{|V_{\mu\text{V}}| \times |I_{\mu\text{A}}|}{10^6} \right\rfloor, \qquad P_{\text{W}} = \frac{|V_{\mu\text{V}}|}{10^6} \times \frac{|I_{\mu\text{A}}|}{10^6}$$
and displays `(Estimated)` explicitly so it is never confused with a direct hardware measurement.

### 26. Why do we take `abs(current_ua)` when estimating power?
**Answer:** Many battery fuel-gauge drivers use signed current conventions—negative `current_now` during discharging (e.g., `-1,600,000 uA`) and positive during charging. Using `abs(current_ua)` preserves the signed current display (`-1.60 A (discharge)`) while ensuring estimated power magnitude is non-negative (`18.40 W (Estimated)`).

### 27. Why does our kernel `power_now_show` return an error on unsupported `POWER_SUPPLY_PROP_POWER_NOW` instead of writing the `V * I` estimate into `/sys/kernel/batteryguard/power_now`?
**Answer:** Because sysfs attributes follow "one clean value per file" and our specification forbids presenting estimated values as direct hardware measurements. Keeping `power_now` purely hardware-backed ensures `cat /sys/kernel/batteryguard/power_now` never disguises a derived value as a sensor reading, while Python transparently performs and labels the `V * |I|` fallback when needed.

### 28. Why are our sysfs attributes read-only (`0444`) instead of writable (`0644`)?
**Answer:** BatteryGuard is a read-only monitoring module. Making telemetry files writable would serve no purpose and violate least-privilege principles. Even better, `__KOBJ_ATTR_RO()` sets `0444` and omits `.store` callbacks, enforced at compile time by `VERIFY_OCTAL_PERMISSIONS`.

---

## Section E: Python Dashboard, Testing & Build System

### 29. Why does `reader.py` explicitly raise `ValueError` if given `/sys/class/power_supply/`?
**Answer:** To guarantee architectural integrity: the dashboard must read our custom kernel module's `/sys/kernel/batteryguard/` interface rather than secretly bypassing it and reading Linux's built-in `/sys/class/power_supply/` directly.

### 30. How does the Python dashboard work if the `rich` library is not installed?
**Answer:** `dashboard.py` wraps `import rich` in a `try/except ImportError` block (`RICH_AVAILABLE`). If `rich` is missing (or `--plain` is passed), it cleanly falls back to `render_plain_dashboard()`, which renders structured ASCII tables using only Python's standard library.

### 31. What is `--demo` mode, and how do you prevent anyone from mistaking it for live hardware data?
**Answer:** `--demo` uses static fixture values (`BAT0 (DEMO)`, 64%, Discharging) so the UI can be demonstrated even without root privileges or when the module isn't loaded. It displays a prominent banner (`DEMO DATA MODE - Displaying simulated fixture values, NOT live kernel telemetry`) and marks Monitoring Status as `DEMO MODE`.

### 32. What is Kbuild and what does `make -C /lib/modules/$(uname -r)/build M=$(PWD) modules` mean?
**Answer:** **Kbuild** is the Linux kernel's build system. `-C /lib/modules/$(uname -r)/build` switches into the running kernel's build directory (which contains `.config`, `Module.symvers`, and kernel compiler flags), and `M=$(PWD) modules` tells Kbuild to return to our `kernel/` directory and compile `obj-m += batteryguard.o` into `batteryguard.ko`.

### 33. What is `vermagic` in `modinfo`, and why does it matter?
**Answer:** `vermagic` (in our build: `7.3.11-arch1-2 SMP preempt mod_unload`) records the exact kernel version and configuration flags against which `batteryguard.ko` was compiled. The kernel checks `vermagic` during `insmod` to refuse loading modules compiled for an incompatible kernel ABI.

### 34. How did you test BatteryGuard?
**Answer:**
1. Compiled `kernel/batteryguard.ko` against `7.3.11-arch1-2` headers with `W=1` (0 warnings).
2. Verified coding style using Linux's `checkpatch.pl` (0 errors, 0 warnings) and inspected `modinfo` + `nm -u` symbols.
3. Loaded `batteryguard.ko` on the host laptop, read `/sys/kernel/batteryguard/*`, verified `dmesg` logs, tested `BAT9` rejection (`-ENODEV`), ran the live dashboard, and cleanly unloaded via `rmmod`.
4. Built 25 Python `unittest` tests using mock sysfs fixtures in `tests/fixtures/` and `unittest.mock.patch` for `ENODEV`, `ENODATA`, `EACCES`, and `KeyboardInterrupt`—covering all parsing, unit conversion, estimation, threshold alerts, and error-handling paths.

### 35. What might prevent `sudo insmod kernel/batteryguard.ko` from succeeding on a student's laptop, and how would you debug it?
**Answer:** Common causes:
1. **Secure Boot / Module Signing Enforcement:** Kernel lockdown rejects unsigned third-party `.ko` modules (`Operation not permitted` / `Key was rejected by service`). Fix: test in a VM or sign the `.ko` with an enrolled MOK key (or disable Secure Boot intentionally with system owner consent).
2. **Wrong `battery_name`:** Laptop uses `BAT1` instead of `BAT0` -> `-ENODEV` in `dmesg`. Fix: pass `battery_name=BAT1`.
3. **Kernel updated after build without rebooting:** `uname -r` differs from `/lib/modules/...` headers -> `Invalid module format`. Fix: reboot into the matching kernel and run `make clean && make module`.
