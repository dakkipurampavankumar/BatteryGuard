#!/usr/bin/env bash
# Read-only environment inspection helper for BatteryGuard.
# Safe to run without root privileges; never modifies system files or loads modules.

set -u

echo "=== BatteryGuard System Check ==="
echo "Date: $(date)"
echo

echo "[1] OS and Kernel"
if [[ -r /etc/os-release ]]; then
    grep -E '^(PRETTY_NAME|NAME|ID)=' /etc/os-release || true
fi
uname -a
echo

echo "[2] Kernel Build Headers"
KVER="$(uname -r)"
KDIR="/lib/modules/${KVER}/build"
if [[ -d "${KDIR}" ]]; then
    echo "OK: Found kernel headers at ${KDIR}"
    if [[ -f "${KDIR}/include/linux/power_supply.h" ]]; then
        echo "OK: Found power_supply.h"
    else
        echo "WARN: power_supply.h missing under ${KDIR}"
    fi
else
    echo "MISSING: Kernel build headers not found at ${KDIR}"
    echo "Install headers for your distribution, e.g.:"
    echo "  Arch Linux:    sudo pacman -S linux-headers"
    echo "  Ubuntu/Debian: sudo apt install linux-headers-\$(uname -r)"
    echo "  Fedora:        sudo dnf install kernel-devel"
fi
echo

echo "[3] Build & User-Space Toolchain"
for cmd in gcc make python3 modinfo; do
    if command -v "${cmd}" >/dev/null 2>&1; then
        echo "OK: ${cmd} -> $(command -v "${cmd}")"
    else
        echo "MISSING: ${cmd}"
    fi
done

if python3 -c "import rich" >/dev/null 2>&1; then
    echo "OK: Python 'rich' package is installed"
else
    echo "WARN: Python 'rich' not installed (dashboard will use plain-text fallback)"
fi
echo

echo "[4] Existing Linux Power Supply Devices (/sys/class/power_supply/)"
if [[ -d /sys/class/power_supply ]]; then
    for dev in /sys/class/power_supply/*; do
        [[ -e "${dev}" ]] || continue
        name="$(basename "${dev}")"
        type="$(cat "${dev}/type" 2>/dev/null || echo "unknown")"
        echo "  - ${name} (type=${type})"
        if [[ "${type}" == "Battery" ]]; then
            for prop in capacity status voltage_now current_now power_now energy_now energy_full energy_full_design; do
                if [[ -r "${dev}/${prop}" ]]; then
                    val="$(cat "${dev}/${prop}" 2>/dev/null || echo "<unreadable>")"
                    echo "      ${prop}: ${val}"
                else
                    echo "      ${prop}: <not exposed by hardware driver>"
                fi
            done
        fi
    done
else
    echo "WARN: /sys/class/power_supply not found"
fi
echo

echo "[5] BatteryGuard Module & Custom Sysfs Status"
if lsmod 2>/dev/null | grep -q '^batteryguard\b'; then
    echo "LOADED: batteryguard kernel module is currently loaded"
else
    echo "NOT LOADED: batteryguard kernel module is not currently loaded"
fi

if [[ -d /sys/kernel/batteryguard ]]; then
    echo "OK: /sys/kernel/batteryguard exists:"
    ls -l /sys/kernel/batteryguard
else
    echo "INFO: /sys/kernel/batteryguard does not exist yet (created on insmod)"
fi
