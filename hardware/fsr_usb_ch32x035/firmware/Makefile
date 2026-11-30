# FSR Hand Sensor firmware for the CH32X035F7P6 board.
#
# Normally driven by ./build.sh, which fetches the pinned toolchain and sources and passes
# TOOLCHAIN, TINYUSB and WCH_SDK. Targets:
#
#   make fw      cross-build build/fw/fsr_usb_ch32x035.elf/.bin/.hex/.map
#   make host    build/host/fsr_host (protocol core on a pty with a fake ADC, for tests)
#   make unit    build and run the C unit tests of the core (host gcc)
#   make check   unit + static checks of the firmware ELF (size, forbidden attributes)
#
# SPDX-License-Identifier: MIT

FW_VERSION ?= 2.0.0
FW_NAME    := fsr_usb_ch32x035

TOOLCHAIN ?=
TINYUSB   ?=
WCH_SDK   ?=
CROSS     ?= $(if $(TOOLCHAIN),$(TOOLCHAIN)/bin/)riscv-none-elf-
HOSTCC    ?= cc

BUILD := build
HERE  := $(abspath .)
V ?= 0
Q := $(if $(filter 1,$(V)),,@)

# bcdDevice = 0xMMmm from the version
FW_MAJOR := $(word 1,$(subst ., ,$(FW_VERSION)))
FW_MINOR := $(word 2,$(subst ., ,$(FW_VERSION)))
FW_BCD   := $(shell printf '0x%02X%02X' $(FW_MAJOR) $(FW_MINOR))

CORE_SRC := src/core/fsr_proto.c src/core/fsr_sampler.c src/core/fsr_plan.c src/core/fsr_crc.c src/core/fsr_fmt.c

WARN := -Wall -Wextra -Wno-unused-parameter -Wshadow -Wpointer-arith -Wstrict-prototypes -Wmissing-prototypes

# ---------------------------------------------------------------------------------------------
# host build + unit tests

HOST_CFLAGS := -std=gnu11 -O2 -g $(WARN) -Werror -DFSR_FW_VERSION=\"$(FW_VERSION)\" -Isrc/core -Isrc/port_host
# AddressSanitizer + UBSan for the unit tests when the host compiler can link them (libasan is not
# installed everywhere); `make unit UNIT_SAN=` turns them off by hand.
UNIT_SAN ?= $(shell printf 'int main(void){return 0;}\n' | $(HOSTCC) -x c -fsanitize=address,undefined \
              -o /dev/null - >/dev/null 2>&1 && echo -fsanitize=address,undefined)

$(BUILD)/host/fsr_host: $(CORE_SRC) src/port_host/host_main.c $(wildcard src/core/*.h src/port_*/fsr_board.h)
	@mkdir -p $(@D)
	@echo "  HOSTCC  $@"
	$(Q)$(HOSTCC) $(HOST_CFLAGS) -o $@ $(CORE_SRC) src/port_host/host_main.c

$(BUILD)/host/unit_core: $(CORE_SRC) test/unit_core.c $(wildcard src/core/*.h src/port_*/fsr_board.h)
	@mkdir -p $(@D)
	@echo "  HOSTCC  $@"
	$(if $(UNIT_SAN),,@echo "  note    $(HOSTCC) cannot link -fsanitize=address,undefined: unit tests without sanitizers")
	$(Q)$(HOSTCC) $(HOST_CFLAGS) -Wno-missing-prototypes $(UNIT_SAN) -o $@ $(CORE_SRC) test/unit_core.c

host: $(BUILD)/host/fsr_host
unit: $(BUILD)/host/unit_core
	$(BUILD)/host/unit_core

# ---------------------------------------------------------------------------------------------
# firmware

# Register definitions: REGS=own (default) uses src/port_ch32x035/regs/ch32x035.h, written from the
# reference manual. REGS=wch builds against WCH's EVT ch32x035.h/core_riscv.h instead (needs WCH_SDK);
# `make regcheck` does that and requires a byte-identical image.
REGS ?= own
ifeq ($(REGS),wch)
FW_DIR  := $(BUILD)/fw-wch
REG_INC := -Isrc/port_ch32x035/wch_compat -isystem $(WCH_SDK)/EVT/EXAM/SRC/Core \
           -isystem $(WCH_SDK)/EVT/EXAM/SRC/Peripheral/inc
else
FW_DIR  := $(BUILD)/fw
REG_INC := -Isrc/port_ch32x035/regs
endif
ELF    := $(FW_DIR)/$(FW_NAME).elf

ARCH := -march=rv32imac_zicsr_zifencei -mabi=ilp32 -msmall-data-limit=8 -mno-save-restore
FW_CFLAGS := $(ARCH) -std=gnu11 -Os -g3 $(WARN) -Wno-missing-prototypes $(EXTRA_CFLAGS) \
  -ffunction-sections -fdata-sections -fno-common -ffreestanding -fno-builtin-printf \
  -fno-strict-aliasing \
  -DFSR_FW_VERSION=\"$(FW_VERSION)\" -DFSR_USB_BCD_DEVICE=$(FW_BCD) \
  -DCFG_TUSB_MCU=OPT_MCU_CH32X035 \
  -Isrc/core -Isrc/port_ch32x035 $(REG_INC) \
  -isystem $(TINYUSB)/src \
  -ffile-prefix-map=$(HERE)=. \
  $(if $(TINYUSB),-ffile-prefix-map=$(TINYUSB)=tinyusb) \
  $(if $(WCH_SDK),-ffile-prefix-map=$(WCH_SDK)=ch32x035-sdk) \
  $(if $(TOOLCHAIN),-ffile-prefix-map=$(abspath $(TOOLCHAIN))=riscv-none-elf-gcc)
# -fno-strict-aliasing: TinyUSB needs it (its own build system sets it; without it GCC -Os folds the
# tu_fifo copy of dcd_event_t in tud_task_ext and hits TU_BREAKPOINT on the first USB event - found
# by the CH32X035 emulator, test/emu).
# third-party sources: same flags, minus the strict warnings that are not ours to fix
THIRD_CFLAGS := $(filter-out -Wshadow -Wstrict-prototypes -Wmissing-prototypes,$(FW_CFLAGS)) -Wno-unused-function
LDSCRIPT := src/port_ch32x035/ch32x035f7p6.ld
FW_LDFLAGS := $(ARCH) -nostartfiles -Wl,--gc-sections -Wl,-T,$(LDSCRIPT) -Wl,-Map,$(FW_DIR)/$(FW_NAME).map \
  -Wl,--print-memory-usage -Wl,--no-warn-rwx-segments -Wl,--build-id=none \
  --specs=nano.specs --specs=nosys.specs

PORT_SRC := src/port_ch32x035/startup.S src/port_ch32x035/main.c src/port_ch32x035/board.c \
  src/port_ch32x035/sampler_hw.c src/port_ch32x035/usb_descriptors.c
TUSB_SRC := $(TINYUSB)/src/tusb.c $(TINYUSB)/src/common/tusb_fifo.c $(TINYUSB)/src/device/usbd.c \
  $(TINYUSB)/src/class/cdc/cdc_device.c \
  $(TINYUSB)/src/portable/wch/usbfs/dcd_wch_usbfs.c

OWN_OBJ  := $(patsubst %,$(FW_DIR)/obj/%.o,$(CORE_SRC) $(PORT_SRC))
TUSB_OBJ := $(patsubst $(TINYUSB)/%,$(FW_DIR)/tusb/%.o,$(TUSB_SRC))

$(FW_DIR)/obj/%.c.o: %.c $(wildcard src/core/*.h src/port_ch32x035/*.h src/port_ch32x035/*/*.h)
	@mkdir -p $(@D)
	@echo "  CC      $<"
	$(Q)$(CROSS)gcc $(FW_CFLAGS) -Werror -c -o $@ $<

$(FW_DIR)/obj/%.S.o: %.S
	@mkdir -p $(@D)
	@echo "  AS      $<"
	$(Q)$(CROSS)gcc $(FW_CFLAGS) -c -o $@ $<

$(FW_DIR)/tusb/%.c.o: $(TINYUSB)/%.c src/port_ch32x035/tusb_config.h $(wildcard src/port_ch32x035/*/*.h)
	@mkdir -p $(@D)
	@echo "  CC      tinyusb/$*.c"
	$(Q)$(CROSS)gcc $(THIRD_CFLAGS) -c -o $@ $<

$(ELF): $(OWN_OBJ) $(TUSB_OBJ) $(LDSCRIPT)
	@echo "  LD      $@"
	$(Q)$(CROSS)gcc $(FW_LDFLAGS) -o $@ $(OWN_OBJ) $(TUSB_OBJ)
	$(Q)$(CROSS)size $@

$(FW_DIR)/$(FW_NAME).bin: $(ELF)
	$(Q)$(CROSS)objcopy -O binary $< $@

$(FW_DIR)/$(FW_NAME).hex: $(ELF)
	$(Q)$(CROSS)objcopy -O ihex $< $@

$(FW_DIR)/$(FW_NAME).lst: $(ELF)
	$(Q)$(CROSS)objdump -d -S $< > $@

fw: $(ELF) $(FW_DIR)/$(FW_NAME).bin $(FW_DIR)/$(FW_NAME).hex $(FW_DIR)/$(FW_NAME).lst

# static checks of the firmware image (see tools/check_fw.sh)
fwcheck: fw
	CROSS=$(CROSS) tools/check_fw.sh $(ELF) $(FW_DIR)/$(FW_NAME).map

# the image built with our register header must equal the one built with WCH's header
regcheck: fw
	$(Q)$(MAKE) --no-print-directory REGS=wch fw >/dev/null
	$(Q)if cmp -s $(BUILD)/fw/$(FW_NAME).bin $(BUILD)/fw-wch/$(FW_NAME).bin; then \
	  echo "  ok    regs/ch32x035.h == WCH ch32x035.h for this firmware (identical $(FW_NAME).bin)"; \
	else echo "  FAIL  image differs when built with WCH's ch32x035.h"; exit 1; fi

check: unit fwcheck regcheck

clean:
	rm -rf $(BUILD)

.PHONY: host unit fw fwcheck regcheck check clean
