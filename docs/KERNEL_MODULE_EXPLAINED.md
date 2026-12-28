# Kernel Module Explained (`kernel/batteryguard.c`)

This document walks through our actual C implementation in [batteryguard.c](../kernel/batteryguard.c) in execution and structural order, explaining every symbol and function against the Linux `7.3.11` kernel headers verified on this system.

---

## 1. Logging Prefix, Headers, and Module Parameters

### Key Macros & Declarations
- `#define pr_fmt(fmt) KBUILD_MODNAME ": " fmt`  
  Automatically prepends `"batteryguard: "` to every `pr_info()`, `pr_warn()`, and `pr_err()` call so `dmesg` output is easy to filter.
- `static char *battery_name = "BAT0";` + `module_param(battery_name, charp, 0444);`  
  Declares a read-only (`0444`) string module parameter exposed at `/sys/module/batteryguard/parameters/battery_name`. Allows changing the target device at load time without recompiling:
  ```bash
  sudo insmod kernel/batteryguard.ko battery_name=BAT1
  ```
- `static struct kobject *batteryguard_kobj;`  
  Holds the pointer to the `/sys/kernel/batteryguard` directory object created at init and freed at exit.

---

## 2. Helper Functions

### `batteryguard_status_str(int status)`
1. **What it does:** Maps an integer `POWER_SUPPLY_STATUS_*` enum value to a human-readable string (`"Charging"`, `"Discharging"`, `"Not charging"`, `"Full"`, `"Unknown"`).
2. **Why it exists:** Raw enum integers (`1`, `2`, `4`) are meaningless to users and break Linux sysfs text conventions.
3. **What happens internally:** A `switch` statement matches constants defined in `<linux/power_supply.h>` and returns a static string literal pointer.
4. **Linux API used:** `POWER_SUPPLY_STATUS_*` enum constants from `<linux/power_supply.h>`.
5. **Architecture fit:** Used by `status_show()` before emitting the `status` sysfs file.
6. **What could go wrong:** If a future kernel adds a new status enum value not handled explicitly, the `default:` branch safely returns `"Unknown"` instead of an invalid pointer.

---

### `batteryguard_read_prop(enum power_supply_property psp, union power_supply_propval *val)`
1. **What it does:** Looks up `battery_name`, reads one Power Supply property into `*val`, and releases the kernel reference immediately.
2. **Why it exists:** Centralizes reference management and property lookup in one helper so none of the sysfs attributes duplicate boilerplate or forget `power_supply_put()`.
3. **What happens internally:**
   - Calls `power_supply_get_by_name(battery_name)` to locate the `struct power_supply` and increment its reference counter.
   - If `NULL`, returns `-ENODEV` (battery missing).
   - Calls `power_supply_get_property(psy, psp, val)`.
   - Calls `power_supply_put(psy)` before returning `ret`.
4. **Linux API used:** `power_supply_get_by_name()`, `power_supply_get_property()`, `power_supply_put()` (`EXPORT_SYMBOL_GPL`).
5. **Architecture fit:** This is the bridge between our BatteryGuard module and the Linux Power Supply Framework.
6. **What could go wrong:**
   - If `power_supply_put()` were omitted, the kernel reference count on `BAT0` would leak and prevent underlying drivers from unloading.
   - If a pointer were cached globally from `init` to `exit`, hot-unplugging or reloading the underlying battery driver could leave a stale device reference. Per-read acquire/release avoids stale pointers and requires no shared lock.

---

### `batteryguard_emit_int_prop(char *buf, enum power_supply_property psp)`
1. **What it does:** Reads an integer battery property and formats it as `"<integer>\n"` into the sysfs output buffer.
2. **Why it exists:** Eliminates duplicate error-checking and formatting code across `capacity_show`, `voltage_now_show`, `current_now_show`, and `power_now_show`.
3. **What happens internally:** Calls `batteryguard_read_prop(psp, &val)`. If `ret < 0`, returns the negative error directly to sysfs (never substitutes `0`). Otherwise formats `val.intval` with `sysfs_emit()`.
4. **Linux API used:** `sysfs_emit()` (`<linux/sysfs.h>`), which safely bounds output to `PAGE_SIZE` (4096 bytes on x86_64).
5. **Architecture fit:** Keeps numeric units (`%`, `uV`, `uA`, `uW`) exact so Python performs floating-point conversion in user space (kernels avoid floating point).
6. **What could go wrong:** Returning `0` on error would lie to user space; returning `ret` causes `read()` in user space to fail honestly with `ENODATA` / `EINVAL` / `ENODEV`.

---

### `batteryguard_probe_properties(struct power_supply *psy)`
1. **What it does:** Checks each of the 5 telemetry properties once during module initialization and logs a single `pr_warn()` for any property the hardware does not expose.
2. **Why it exists:** Provides clear diagnostic visibility in `dmesg` (e.g., logging that `current_now` is unavailable on HP `BAT0`) without flooding the kernel ring buffer during ongoing dashboard reads.
3. **What happens internally:** Iterates through a static table of `{prop, label}` entries and invokes `power_supply_get_property(psy, prop, &val)`.
4. **Linux API used:** `power_supply_get_property()`, `ARRAY_SIZE()`, `pr_warn()`.
5. **Architecture fit:** Runs strictly once inside `__init batteryguard_init()`.
6. **What could go wrong:** None fatal; even if all properties fail at probe time, warnings are logged and sysfs attributes still reflect accurate per-read status.

---

## 3. Sysfs Attribute Callbacks & Attribute Group

### `battery_name_show()`, `capacity_show()`, `status_show()`, `voltage_now_show()`, `current_now_show()`, `power_now_show()`
1. **What they do:** Implement the read callbacks for the 6 files in `/sys/kernel/batteryguard/`.
2. **Why they exist:** Linux sysfs maps `read()` operations on each virtual file to its registered `.show` function pointer.
3. **What happens internally:**
   - `battery_name_show`: formats `battery_name` via `sysfs_emit(buf, "%s\n", battery_name)`.
   - `status_show`: queries `POWER_SUPPLY_PROP_STATUS`, converts the enum using `batteryguard_status_str()`, and formats with `sysfs_emit()`.
   - `capacity_show`, `voltage_now_show`, `current_now_show`, `power_now_show`: delegate to `batteryguard_emit_int_prop()` with the matching `POWER_SUPPLY_PROP_*` constant.
   - Note on `power_now_show`: intentionally returns the direct hardware result (or negative errno if unsupported) rather than mixing an estimated `V * I` calculation into `power_now`, ensuring raw hardware sysfs data is never confused with a derived estimate.
4. **Linux API used:** `__KOBJ_ATTR_RO()` (`<linux/kobject.h>`), `struct kobj_attribute`, `struct attribute_group`, `sysfs_emit()`.
5. **Architecture fit:** Forms the custom kernel-to-user ABI under `/sys/kernel/batteryguard/` with `0444` (world-readable, non-writable) permissions.
6. **What could go wrong:** Using `sprintf()` instead of `sysfs_emit()` risks buffer bounds mistakes; using permissions like `0666` would violate sysfs safety checks (`VERIFY_OCTAL_PERMISSIONS` rejects world-writable sysfs files at compile time).

---

## 4. Lifecycle Entry Points: Initialization and Cleanup

### `batteryguard_init(void)` (`__init`)
1. **What it does:** Initializes the module when loaded via `insmod`.
2. **Why it exists:** Required `module_init()` entry point.
3. **What happens internally (in acquisition order):**
   1. Rejects empty `battery_name` (`-EINVAL`).
   2. Verifies the target battery exists using `power_supply_get_by_name(battery_name)` (`-ENODEV` if absent), logs detection, probes initial property availability, and releases `psy` via `power_supply_put(psy)`.
   3. Creates `/sys/kernel/batteryguard/` using `kobject_create_and_add("batteryguard", kernel_kobj)` (`-ENOMEM` on failure).
   4. Populates the 6 attributes via `sysfs_create_group()`. If this fails, it **unwinds** by calling `kobject_put(batteryguard_kobj)` before returning the error!
   5. Logs sysfs creation and initialization success.
4. **Linux API used:** `module_init()`, `__init`, `power_supply_get_by_name()`, `power_supply_put()`, `kobject_create_and_add()`, `sysfs_create_group()`, `kobject_put()`, `pr_info()`, `pr_err()`.
5. **Architecture fit:** Guarantees either full setup or zero leftover kernel objects if loading fails.
6. **What could go wrong:** Passing a wrong `battery_name` (e.g., `BAT9`) causes `power_supply_get_by_name()` to return `NULL`, logging an explicit error and returning `-ENODEV` safely.

---

### `batteryguard_exit(void)` (`__exit`)
1. **What it does:** Tears down all kernel resources when unloaded via `rmmod`.
2. **Why it exists:** Required `module_exit()` cleanup handler; without it, Linux refuses to unload the module or panics on dangling sysfs callbacks.
3. **What happens internally (reverse of acquisition order):**
   1. Calls `sysfs_remove_group(batteryguard_kobj, &batteryguard_attr_group)` to remove the 6 files.
   2. Calls `kobject_put(batteryguard_kobj)` to drop the kref reference count to 0, removing `/sys/kernel/batteryguard/` and freeing memory.
   3. Sets `batteryguard_kobj = NULL` and logs `"BatteryGuard unloaded"`.
4. **Linux API used:** `module_exit()`, `__exit`, `sysfs_remove_group()`, `kobject_put()`, `pr_info()`.
5. **Architecture fit:** Leaves the running kernel in the exact clean state it was in before `insmod`.
6. **What could go wrong:** Reversing the order (calling `kobject_put()` before `sysfs_remove_group()`, or forgetting `kobject_put()`) would leak kernel memory or leave broken sysfs entries.

---

## 5. Module Metadata

```c
MODULE_LICENSE("GPL");
MODULE_AUTHOR("BMSIT CSE Team 19");
MODULE_DESCRIPTION("BatteryGuard: Read-only sysfs battery monitor using Linux Power Supply API");
MODULE_VERSION(BATTERYGUARD_VERSION);
```

`MODULE_LICENSE("GPL")` is functionally required because symbols like `power_supply_get_by_name`, `power_supply_get_property`, `kernel_kobj`, `kobject_create_and_add`, `sysfs_create_group`, and `sysfs_emit` are exported by the Linux kernel using `EXPORT_SYMBOL_GPL` (verified in `Module.symvers`). Without a GPL-compatible license, the kernel linker (`modpost` and `insmod`) refuses to resolve those symbols.
