# Picker Rev-B (fsr_usb_stm32g431 / STM32G431CBT6) Bare-Metal Firmware Makefile
#
# Usage:
#   make                   # Cross-compile build/picker_revb.elf & .bin (clang + ld.lld)
#   make TOOLCHAIN=gcc     # Cross-compile with arm-none-eabi-gcc
#   make test              # Build & run host C11 unit tests (gcc)
#   make check-elf         # Inspect vector table, stack pointer, and memory bounds
#   make flash             # Flash build/picker_revb.bin over USB-DFU (dfu-util 0483:df11)
#   make clean

TOOLCHAIN ?= clang
BUILD_DIR := build
TARGET    := $(BUILD_DIR)/picker_revb

SRCS := \
	src/startup_stm32g431.c \
	src/runtime_eabi.c \
	src/clocks.c \
	src/adc_fsr.c \
	src/imu_lsm6dsv.c \
	src/mic_audio.c \
	src/i2c_qwiic.c \
	src/usb_cdc.c \
	src/post.c \
	src/protocol.c \
	src/main.c

OBJS := $(patsubst src/%.c,$(BUILD_DIR)/%.o,$(SRCS))

COMMON_FLAGS := \
	-std=c11 -Os -g \
	-mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard \
	-ffreestanding -nostdlib \
	-ffunction-sections -fdata-sections \
	-Wall -Wextra -Werror \
	-I. -Iinc

ifeq ($(TOOLCHAIN),clang)
	CC      := clang
	LD      := ld.lld
	OBJCOPY := llvm-objcopy
	OBJDUMP := llvm-objdump
	SIZE    := llvm-size
	CFLAGS  := --target=thumbv7em-none-eabihf $(COMMON_FLAGS)
	LDFLAGS := -T stm32g431cb.ld --gc-sections -Map=$(TARGET).map
else ifeq ($(TOOLCHAIN),gcc)
	CC      := arm-none-eabi-gcc
	LD      := arm-none-eabi-gcc
	OBJCOPY := arm-none-eabi-objcopy
	OBJDUMP := arm-none-eabi-objdump
	SIZE    := arm-none-eabi-size
	CFLAGS  := $(COMMON_FLAGS)
	LDFLAGS := -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard \
	           -nostdlib -T stm32g431cb.ld -Wl,--gc-sections -Wl,-Map=$(TARGET).map
else
	$(error Unsupported TOOLCHAIN=$(TOOLCHAIN); use clang or gcc)
endif

HOST_CC     := gcc
HOST_CFLAGS := -std=c11 -O2 -g -Wall -Wextra -Werror -DHOST_TEST -I. -Iinc
TEST_SRCS   := \
	tests/test_firmware.c \
	src/clocks.c \
	src/adc_fsr.c \
	src/imu_lsm6dsv.c \
	src/mic_audio.c \
	src/i2c_qwiic.c \
	src/usb_cdc.c \
	src/post.c \
	src/protocol.c
TEST_BIN    := $(BUILD_DIR)/test_firmware

.PHONY: all clean test check-elf flash

all: $(TARGET).bin

$(BUILD_DIR):
	@mkdir -p $(BUILD_DIR)

$(BUILD_DIR)/%.o: src/%.c inc/stm32g431_regs.h board_pins.h | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(TARGET).elf: $(OBJS) stm32g431cb.ld
	$(LD) $(LDFLAGS) $(OBJS) -o $@
	$(SIZE) $@

$(TARGET).bin: $(TARGET).elf
	$(OBJCOPY) -O binary $< $@
	@ls -lh $@

check-elf: $(TARGET).bin
	@python3 -c 'import struct; b=open("$(TARGET).bin","rb").read(); sp,rst,nmi,hf=struct.unpack_from("<4I",b,0); exti0,exti1=struct.unpack_from("<2I",b,(16+6)*4); dma4,=struct.unpack_from("<I",b,(16+14)*4); usblp,=struct.unpack_from("<I",b,(16+20)*4); print(f"BIN={len(b)} B | SP=0x{sp:08X} | Reset=0x{rst:08X} | HardFault=0x{hf:08X} | EXTI0=0x{exti0:08X} | EXTI1=0x{exti1:08X} | DMA1_CH4=0x{dma4:08X} | USB_LP=0x{usblp:08X}"); assert sp==0x20008000, f"bad SP 0x{sp:X}"; assert 0x08000000<=rst<0x08020000 and (rst&1)==1, f"bad Reset 0x{rst:X}"; assert all(0x08000000<=v<0x08020000 and (v&1)==1 for v in (hf,exti0,exti1,dma4,usblp)); assert len(b)<=131072; print("ELF/BIN vector table check: PASS")'

$(TEST_BIN): $(TEST_SRCS) inc/stm32g431_regs.h board_pins.h | $(BUILD_DIR)
	$(HOST_CC) $(HOST_CFLAGS) $(TEST_SRCS) -lm -o $@

test: $(TEST_BIN)
	./$(TEST_BIN)

flash: $(TARGET).bin
	dfu-util -d 0483:df11 -a 0 -s 0x08000000:leave -D $(TARGET).bin

clean:
	rm -rf $(BUILD_DIR)
