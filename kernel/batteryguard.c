// SPDX-License-Identifier: GPL-2.0-only
/*
 * BatteryGuard - Linux Kernel-Level Battery Monitoring Module
 *
 * BMS Institute of Technology and Management (BMSIT&M)
 * Course: Operating Systems (1BCS304) | Project 19
 *
 * Architecture role:
 *   Reads battery telemetry from an existing battery driver via the Linux
 *   Power Supply Framework (power_supply_get_by_name / power_supply_get_property)
 *   and exposes clean, read-only sysfs attributes under:
 *     /sys/kernel/batteryguard/
 *
 * Note:
 *   This module does NOT communicate directly with ACPI/I2C/fuel-gauge hardware
 *   or replace the existing battery driver; it safely builds on top of the
 *   kernel's Power Supply core.
 */

#define pr_fmt(fmt) KBUILD_MODNAME ": " fmt

#include <linux/errno.h>
#include <linux/init.h>
#include <linux/kernel.h>
#include <linux/kobject.h>
#include <linux/module.h>
#include <linux/moduleparam.h>
#include <linux/power_supply.h>
#include <linux/sysfs.h>

#define BATTERYGUARD_VERSION "1.0.0"

/*
 * Configurable target battery name in /sys/class/power_supply/.
 * Defaults to "BAT0", which matches common ACPI laptop batteries, and can be
 * overridden at load time:
 *   sudo insmod batteryguard.ko battery_name=BAT1
 */
static char *battery_name = "BAT0";
module_param(battery_name, charp, 0444);
MODULE_PARM_DESC(battery_name,
		 "Power supply battery device name to monitor (default: BAT0)");

/* Kernel object backing /sys/kernel/batteryguard/ */
static struct kobject *batteryguard_kobj;

/*
 * batteryguard_status_str - Convert kernel power supply status enum to string.
 * @status: Integer status code returned for POWER_SUPPLY_PROP_STATUS.
 *
 * Return: Human-readable status string matching Linux power_supply sysfs ABI.
 */
static const char *batteryguard_status_str(int status)
{
	switch (status) {
	case POWER_SUPPLY_STATUS_CHARGING:
		return "Charging";
	case POWER_SUPPLY_STATUS_DISCHARGING:
		return "Discharging";
	case POWER_SUPPLY_STATUS_NOT_CHARGING:
		return "Not charging";
	case POWER_SUPPLY_STATUS_FULL:
		return "Full";
	case POWER_SUPPLY_STATUS_UNKNOWN:
	default:
		return "Unknown";
	}
}

/*
 * batteryguard_read_prop - Safely look up target battery and read one property.
 * @psp: Power supply property identifier to query.
 * @val: Output union populated by the Power Supply Framework on success.
 *
 * Acquires and immediately releases the struct power_supply reference on each
 * read so the module never retains a stale pointer if the underlying device is
 * unbound or hot-unplugged.
 *
 * Return: 0 on success, -ENODEV if the battery device is missing, or negative
 *         errno from power_supply_get_property() if unsupported/unavailable.
 */
static int batteryguard_read_prop(enum power_supply_property psp,
				  union power_supply_propval *val)
{
	struct power_supply *psy;
	int ret;

	psy = power_supply_get_by_name(battery_name);
	if (!psy)
		return -ENODEV;

	ret = power_supply_get_property(psy, psp, val);
	power_supply_put(psy);

	return ret;
}

/*
 * batteryguard_emit_int_prop - Read an integer property and format into sysfs.
 * @buf: Sysfs page buffer provided by kernfs/sysfs core.
 * @psp: Integer power supply property to query.
 *
 * Preserves Linux Power Supply standard units (%, uV, uA, uW) and propagates
 * negative kernel error codes when the property is unsupported or missing.
 */
static ssize_t batteryguard_emit_int_prop(char *buf,
					  enum power_supply_property psp)
{
	union power_supply_propval val;
	int ret;

	ret = batteryguard_read_prop(psp, &val);
	if (ret < 0)
		return ret;

	return sysfs_emit(buf, "%d\n", val.intval);
}

/*
 * batteryguard_probe_properties - Log initial property availability once.
 * @psy: Validated power_supply reference for the configured battery.
 *
 * Called once during module initialization to record missing/unsupported
 * hardware capabilities in the kernel log without spamming dmesg on reads.
 */
static void batteryguard_probe_properties(struct power_supply *psy)
{
	static const struct {
		enum power_supply_property prop;
		const char *label;
	} monitored_props[] = {
		{ POWER_SUPPLY_PROP_CAPACITY, "capacity" },
		{ POWER_SUPPLY_PROP_STATUS, "status" },
		{ POWER_SUPPLY_PROP_VOLTAGE_NOW, "voltage_now" },
		{ POWER_SUPPLY_PROP_CURRENT_NOW, "current_now" },
		{ POWER_SUPPLY_PROP_POWER_NOW, "power_now" },
	};
	union power_supply_propval val;
	size_t i;
	int ret;

	for (i = 0; i < ARRAY_SIZE(monitored_props); i++) {
		ret = power_supply_get_property(psy, monitored_props[i].prop,
						&val);
		if (ret < 0) {
			pr_warn("Property '%s' unavailable on '%s' (err=%d)\n",
				monitored_props[i].label, battery_name, ret);
		}
	}
}

/* --- Sysfs Attribute Show Callbacks (/sys/kernel/batteryguard/) --- */

static ssize_t battery_name_show(struct kobject *kobj,
				 struct kobj_attribute *attr, char *buf)
{
	return sysfs_emit(buf, "%s\n", battery_name);
}

static ssize_t capacity_show(struct kobject *kobj,
			     struct kobj_attribute *attr, char *buf)
{
	return batteryguard_emit_int_prop(buf, POWER_SUPPLY_PROP_CAPACITY);
}

static ssize_t status_show(struct kobject *kobj,
			   struct kobj_attribute *attr, char *buf)
{
	union power_supply_propval val;
	int ret;

	ret = batteryguard_read_prop(POWER_SUPPLY_PROP_STATUS, &val);
	if (ret < 0)
		return ret;

	return sysfs_emit(buf, "%s\n", batteryguard_status_str(val.intval));
}

static ssize_t voltage_now_show(struct kobject *kobj,
				struct kobj_attribute *attr, char *buf)
{
	return batteryguard_emit_int_prop(buf, POWER_SUPPLY_PROP_VOLTAGE_NOW);
}

static ssize_t current_now_show(struct kobject *kobj,
				struct kobj_attribute *attr, char *buf)
{
	return batteryguard_emit_int_prop(buf, POWER_SUPPLY_PROP_CURRENT_NOW);
}

/*
 * power_now_show - Expose direct hardware POWER_SUPPLY_PROP_POWER_NOW in uW.
 *
 * Returns the kernel's negative error code when the hardware driver does not
 * provide POWER_SUPPLY_PROP_POWER_NOW directly, so user space never confuses a
 * derived estimate with a genuine hardware power measurement.
 */
static ssize_t power_now_show(struct kobject *kobj,
			      struct kobj_attribute *attr, char *buf)
{
	return batteryguard_emit_int_prop(buf, POWER_SUPPLY_PROP_POWER_NOW);
}

static struct kobj_attribute battery_name_attr = __KOBJ_ATTR_RO(battery_name);
static struct kobj_attribute capacity_attr = __KOBJ_ATTR_RO(capacity);
static struct kobj_attribute status_attr = __KOBJ_ATTR_RO(status);
static struct kobj_attribute voltage_now_attr = __KOBJ_ATTR_RO(voltage_now);
static struct kobj_attribute current_now_attr = __KOBJ_ATTR_RO(current_now);
static struct kobj_attribute power_now_attr = __KOBJ_ATTR_RO(power_now);

static struct attribute *batteryguard_attrs[] = {
	&battery_name_attr.attr,
	&capacity_attr.attr,
	&status_attr.attr,
	&voltage_now_attr.attr,
	&current_now_attr.attr,
	&power_now_attr.attr,
	NULL,
};

static const struct attribute_group batteryguard_attr_group = {
	.attrs = batteryguard_attrs,
};

/*
 * batteryguard_init - Module initialization entry point.
 *
 * Validates configuration, verifies that the target battery exists in the
 * Power Supply subsystem, logs initial property support, and creates the
 * /sys/kernel/batteryguard/ sysfs directory and read-only attributes.
 */
static int __init batteryguard_init(void)
{
	struct power_supply *psy;
	int ret;

	if (!battery_name || battery_name[0] == '\0') {
		pr_err("Invalid empty battery_name; initialisation failed\n");
		return -EINVAL;
	}

	psy = power_supply_get_by_name(battery_name);
	if (!psy) {
		pr_err("Battery device '%s' not found; initialisation failed\n",
		       battery_name);
		return -ENODEV;
	}

	pr_info("Battery device '%s' detected\n", battery_name);
	batteryguard_probe_properties(psy);
	power_supply_put(psy);

	batteryguard_kobj = kobject_create_and_add("batteryguard", kernel_kobj);
	if (!batteryguard_kobj) {
		pr_err("Failed to create sysfs directory; initialisation failed\n");
		return -ENOMEM;
	}

	ret = sysfs_create_group(batteryguard_kobj, &batteryguard_attr_group);
	if (ret) {
		pr_err("Failed to create sysfs group (err=%d); initialisation failed\n",
		       ret);
		kobject_put(batteryguard_kobj);
		batteryguard_kobj = NULL;
		return ret;
	}

	pr_info("Sysfs interface created at /sys/kernel/batteryguard\n");
	pr_info("BatteryGuard v%s initialised for '%s'\n",
		BATTERYGUARD_VERSION, battery_name);

	return 0;
}

/*
 * batteryguard_exit - Module cleanup entry point.
 *
 * Removes all sysfs attribute files, releases the kobject reference (removing
 * /sys/kernel/batteryguard/), and logs clean module unloading.
 */
static void __exit batteryguard_exit(void)
{
	if (batteryguard_kobj) {
		sysfs_remove_group(batteryguard_kobj, &batteryguard_attr_group);
		kobject_put(batteryguard_kobj);
		batteryguard_kobj = NULL;
	}

	pr_info("BatteryGuard unloaded\n");
}

module_init(batteryguard_init);
module_exit(batteryguard_exit);

MODULE_LICENSE("GPL");
MODULE_AUTHOR("BMSIT CSE Team 19");
MODULE_DESCRIPTION("BatteryGuard: Read-only sysfs battery monitor using Linux Power Supply API");
MODULE_VERSION(BATTERYGUARD_VERSION);
