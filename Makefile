# Top-level Makefile for BatteryGuard

PYTHON ?= python3
PYTHONPATH_ENV = PYTHONPATH=$(CURDIR)/userspace

.PHONY: all module clean test check dashboard demo help

all: module test

module:
	$(MAKE) -C kernel

clean:
	$(MAKE) -C kernel clean

test:
	$(PYTHONPATH_ENV) $(PYTHON) -m unittest discover -s tests -v

check:
	bash scripts/check_system.sh

dashboard:
	$(PYTHONPATH_ENV) $(PYTHON) -m batteryguard.dashboard

demo:
	$(PYTHONPATH_ENV) $(PYTHON) -m batteryguard.dashboard --demo --once

help:
	@echo "BatteryGuard targets:"
	@echo "  make module     - Compile kernel/batteryguard.ko against running kernel headers"
	@echo "  make clean      - Clean kernel build artefacts"
	@echo "  make test       - Run Python unittest suite (with mock sysfs fixtures)"
	@echo "  make check      - Inspect OS, kernel headers, toolchain, and power_supply devices"
	@echo "  make dashboard  - Run live terminal dashboard (reads /sys/kernel/batteryguard/)"
	@echo "  make demo       - Run single-refresh dashboard in clearly labelled DEMO DATA mode"
