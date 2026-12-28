#!/usr/bin/env bash
# Non-privileged build and verification script for BatteryGuard.
# Compiles the kernel module (when headers exist) and runs Python unit tests.

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KDIR="/lib/modules/$(uname -r)/build"

echo "=== BatteryGuard Build & Verification ==="
echo "Project root: ${ROOT_DIR}"
echo

if [[ -d "${KDIR}" ]]; then
    echo "[1/3] Compiling kernel/batteryguard.ko..."
    make -C "${ROOT_DIR}/kernel"
    echo
    echo "[2/3] Inspecting compiled kernel module metadata (modinfo)..."
    modinfo "${ROOT_DIR}/kernel/batteryguard.ko"
    echo
else
    echo "[1/3] SKIPPED kernel build: headers not found at ${KDIR}"
    echo "[2/3] SKIPPED modinfo inspection"
    echo
fi

echo "[3/3] Running Python unit tests..."
PYTHONPATH="${ROOT_DIR}/userspace" python3 -m unittest discover -s "${ROOT_DIR}/tests" -v
echo
echo "Build and unit tests completed."
echo "Note: Loading the kernel module requires manual privileged execution:"
echo "  sudo insmod ${ROOT_DIR}/kernel/batteryguard.ko battery_name=BAT0"
