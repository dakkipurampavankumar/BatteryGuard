# BatteryGuard Beginner Learning Guide

Welcome! This guide explains every operating systems concept behind **BatteryGuard** in clear, everyday language for a second-year Computer Science student who already knows basic C programming.

---

## 1. What Is the Linux Kernel?

When you write a normal C program (`main()`, `printf()`), your program cannot directly touch hardware, physical RAM addresses, or CPU control registers. Instead, your program runs on top of the **Linux kernel**—the core supervisor program of the operating system that starts at boot and manages:
- CPU scheduling (deciding which process runs)
- Memory management (virtual memory and isolation)
- Filesystems (turning disk blocks and virtual interfaces into files)
- Hardware devices (via device drivers)

**Analogy:** If applications are passengers and shops in a city, the kernel is the city's power, water, and traffic authority—everyone depends on it, and only authorized personnel can operate the control room.

---

## 2. Kernel Space vs. User Space

Linux divides memory and CPU privilege into two worlds:

| Feature | User Space | Kernel Space |
| :--- | :--- | :--- |
| **Who runs here?** | Python dashboard, browser, terminal, `ls`, `cat` | Linux kernel core, filesystems, device drivers, `batteryguard.ko` |
| **Privilege level (x86_64)** | Ring 3 (unprivileged) | Ring 0 (full hardware & memory privilege) |
| **Crash impact** | Only that program crashes (e.g., segmentation fault) | Can crash or freeze the entire OS (kernel panic) |
| **Standard C library (`libc`)** | Available (`printf`, `malloc`, `fopen`) | **Not available** (uses kernel functions like `printk`, `sysfs_emit`, `kmalloc`) |

To cross from User Space into Kernel Space safely, programs use **system calls** (like `open()`, `read()`, `write()`, `close()`).

---

## 3. What Is a Linux Kernel Module (LKM)?

Normally, adding new code to the kernel would require recompiling the entire Linux kernel and rebooting. A **Loadable Kernel Module (`.ko` file)** solves this: it is compiled C code that can be dynamically inserted into a running kernel with `insmod` and removed cleanly with `rmmod`—without rebooting!

Think of an LKM like a **plug-in** for the operating system kernel. Because it runs inside Kernel Space, it must carefully clean up every directory, file, and reference it created when unloaded.

---

## 4. What Is a Device Driver & What Already Exists for Batteries?

A **device driver** is kernel code that knows how to talk to a specific piece of hardware (like an ACPI Embedded Controller or an I2C battery fuel-gauge chip) and translate raw hardware signals into standard OS interfaces.

On a modern laptop, Linux **already has** a battery driver (for example, the ACPI battery driver `PNP0C0A` on our test machine) that reads battery registers and plugs into the **Linux Power Supply Framework**.

### Why does Linux have the Power Supply Framework?
Different laptops and phones use completely different battery chips (ACPI, I2C TI BQ27xxx, PMIC ADCs). If every application had to understand every chip, monitoring would be chaos. So Linux provides one common middle layer (`include/linux/power_supply.h`) where all battery drivers report standardized properties:
- `POWER_SUPPLY_PROP_CAPACITY` (percentage `0–100`)
- `POWER_SUPPLY_PROP_STATUS` (enum: Charging, Discharging, Full, etc.)
- `POWER_SUPPLY_PROP_VOLTAGE_NOW` (microvolts, `uV`)
- `POWER_SUPPLY_PROP_CURRENT_NOW` (microamps, `uA`)
- `POWER_SUPPLY_PROP_POWER_NOW` (microwatts, `uW`)

**Where BatteryGuard fits:** BatteryGuard does *not* replace the ACPI chip driver. Instead, our kernel module acts as a **monitoring client** inside the kernel that asks the Power Supply Framework for these properties and publishes them under our own custom interface.

---

## 5. How Battery Properties Are Retrieved in Our C Code

In `kernel/batteryguard.c`, retrieving a property takes three simple steps inside `batteryguard_read_prop()`:

1. **Find the battery:** `psy = power_supply_get_by_name(battery_name);`  
   This asks the Power Supply Framework for the battery named `"BAT0"` (or whatever name you passed at `insmod` time). If found, Linux increments its reference counter so the kernel won't destroy the object while we are using it.
2. **Ask for the property:** `ret = power_supply_get_property(psy, psp, &val);`  
   We pass a `union power_supply_propval val`. The kernel fills `val.intval` if the property exists, or returns a negative error code (like `-EINVAL` or `-ENODATA`) if the battery hardware does not support that sensor.
3. **Return the reference:** `power_supply_put(psy);`  
   Just like calling `free()` after `malloc()`, every `power_supply_get_by_name()` must be balanced by `power_supply_put()`.

---

## 6. What Is `sysfs` and How Do Callbacks Work?

**sysfs** (`/sys`) is a virtual in-memory filesystem provided by the Linux kernel. Its files do not live on your SSD/HDD! When you read a file inside `/sys`, there is no stored text waiting on disk—instead, the kernel calls a C function inside a kernel module right at the moment you read the file, and that function prints the current value into a temporary buffer.

In BatteryGuard:
- `kobject_create_and_add("batteryguard", kernel_kobj)` creates the virtual folder `/sys/kernel/batteryguard/`.
- `sysfs_create_group(...)` creates 6 read-only (`0444`) files inside it:
  `battery_name`, `capacity`, `status`, `voltage_now`, `current_now`, `power_now`.
- Each file is tied to a C callback function named `<attr>_show()` via `__KOBJ_ATTR_RO(...)`.

---

## 7. Complete Journey of One Reading (`capacity = 78%`)

Follow what happens when our Python dashboard reads `capacity`:

1. **Python (`reader.py`):** Executes `Path("/sys/kernel/batteryguard/capacity").read_text()`.
2. **System Call:** Python's runtime invokes the Linux `openat()` and `read()` system calls. The CPU switches from **User Space** to **Kernel Space**.
3. **VFS / sysfs Routing:** Linux sees the file belongs to `sysfs` and invokes `capacity_show()` inside `batteryguard.c`.
4. **Power Supply Lookup:** `capacity_show()` calls `batteryguard_emit_int_prop()`, which acquires `BAT0` with `power_supply_get_by_name("BAT0")` and calls `power_supply_get_property(psy, POWER_SUPPLY_PROP_CAPACITY, &val)`.
5. **Underlying Driver:** The Power Supply core calls the laptop's ACPI battery driver, which returns `val.intval = 78`.
6. **Release & Format:** `batteryguard_read_prop()` calls `power_supply_put(psy)`. Then `sysfs_emit(buf, "%d\n", 78)` writes `"78\n"` into the sysfs output buffer.
7. **Return to User Space:** The kernel passes `"78\n"` back from `read()` to Python.
8. **Display (`metrics.py` & `dashboard.py`):** Python parses `78`, checks `78 <= 20` (no low-battery alert), builds the progress bar, and updates the Rich dashboard!

---

## 8. Kernel Ring Buffer, `printk`, `pr_info`, and `dmesg`

Inside the kernel there is no terminal `stdout`. Instead, kernel messages go into a fixed-size circular memory buffer called the **kernel ring buffer**.

- `printk()` is the kernel's logging function.
- `pr_info()`, `pr_warn()`, and `pr_err()` are clean helper macros around `printk()` that tag messages with severity (`INFO`, `WARNING`, `ERROR`). With `#define pr_fmt(fmt) KBUILD_MODNAME ": " fmt`, all our messages automatically start with `batteryguard: `.
- `dmesg` is the user-space command that reads and displays the kernel ring buffer.

**Why don't we print battery percentage into `dmesg` every 2 seconds?**  
Because the ring buffer is a shared diagnostic log! Flooding it with sensor readings would push out important kernel warnings from Wi-Fi, disk, or USB drivers. `sysfs` is for structured data; `dmesg` is for lifecycle and error diagnostics.

---

## 9. What Happens During Loading (`insmod`) and Unloading (`rmmod`)

- **Loading (`sudo insmod kernel/batteryguard.ko battery_name=BAT0`):**
  1. Linux checks module license (`GPL`) and kernel version (`vermagic`).
  2. Runs `batteryguard_init()`:
     - Checks `battery_name` is non-empty.
     - Verifies the battery exists using `power_supply_get_by_name()`.
     - Probes the 5 properties once and logs `pr_warn()` for any unsupported ones (e.g., `current_now` on our HP test laptop).
     - Creates `/sys/kernel/batteryguard/` and its 6 read-only attribute files.
     - Logs `"BatteryGuard v1.0.0 initialised for 'BAT0'"`.
  3. If any step fails, `batteryguard_init()` cleans up anything already created and returns a negative error (such as `-ENODEV` or `-ENOMEM`).

- **Unloading (`sudo rmmod batteryguard`):**
  1. Linux waits for any active sysfs reads to finish.
  2. Runs `batteryguard_exit()`:
     - Removes the 6 sysfs files (`sysfs_remove_group()`).
     - Frees the `kobject` and removes `/sys/kernel/batteryguard/` (`kobject_put()`).
     - Logs `"BatteryGuard unloaded"`.
