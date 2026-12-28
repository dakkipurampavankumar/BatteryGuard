# Kbuild Makefile for the BatteryGuard Linux Kernel Module
#
# Builds batteryguard.ko out-of-tree against the running kernel's build tree.
# Override KDIR on the command line to target another kernel header directory:
#   make KDIR=/lib/modules/<version>/build

obj-m += batteryguard.o

KDIR ?= /lib/modules/$(shell uname -r)/build
PWD := $(CURDIR)

ccflags-y := -Wall

.PHONY: all clean

all:
	$(MAKE) -C $(KDIR) M=$(PWD) modules

clean:
	$(MAKE) -C $(KDIR) M=$(PWD) clean
