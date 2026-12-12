# STM32F072C8T6. No application bootloader or resident flash offset.
TUSB = build/deps/tinyusb/src
DCD = $(TUSB)/portable/st/stm32_fsdev
STACK = $(TUSB)/tusb.c $(TUSB)/common/tusb_fifo.c $(TUSB)/device/usbd.c \
        $(TUSB)/class/cdc/cdc_device.c $(DCD)/dcd_stm32_fsdev.c $(DCD)/fsdev_common.c
CFLAGS = -std=gnu11 -Oz --target=arm-none-eabi -mcpu=cortex-m0 -mthumb \
         -ffreestanding -fno-builtin -nostdlib -ffunction-sections -fdata-sections \
         -Wall -Wextra -Werror -DSTM32F072xB -Iinc -Iinc/minic -isystem build/deps/device/Include \
         -isystem build/deps/cmsis/CMSIS/Core/Include -isystem $(TUSB)
HOSTFLAGS = -std=c11 -O2 -Wall -Wextra -Werror -Iinc
SRC = src/controller.c src/main.c src/startup.c src/usb.c src/runtime.c
.PHONY: all test check release
all: build/cam_io.bin

build/deps/.ready: fetch.py
	python3 fetch.py
	touch $@

build/cam_io.elf: $(SRC) $(wildcard inc/*.h inc/minic/*.h) stm32f072c8.ld Makefile build/deps/.ready
	clang $(CFLAGS) $(SRC) $(STACK) -fuse-ld=lld -Wl,-T,stm32f072c8.ld,--gc-sections,-Map=build/cam_io.map -o $@
	llvm-size $@

build/cam_io.bin: build/cam_io.elf
	llvm-objcopy -O binary $< $@
	python3 tests/check_image.py $@

test:
	mkdir -p build
	cc $(HOSTFLAGS) src/controller.c tests/test.c -o build/test
	./build/test
	cc $(HOSTFLAGS) -fPIC -shared src/controller.c tests/sim.c -o build/sim.so
	python3 tests/host_test.py
	python3 tests/test_update.py
	bash tests/remote_test.sh

check: all test
	python3 tests/check_image.py build/cam_io.bin

release: check
	mkdir -p release
	cp build/cam_io.bin release/
	cd release && sha256sum cam_io.bin > SHA256SUMS
