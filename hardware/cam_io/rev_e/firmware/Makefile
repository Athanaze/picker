SHARED = ../../firmware
TUSB = build/deps/tinyusb/src
STACK = $(TUSB)/tusb.c $(TUSB)/common/tusb_fifo.c $(TUSB)/device/usbd.c \
        $(TUSB)/class/cdc/cdc_device.c
INC = -Isrc -I$(SHARED)/inc -isystem $(TUSB)
WARN = -Wall -Wextra -Werror
TARGET = --target=riscv32 -march=rv32imac_zicsr -mabi=ilp32 -msmall-data-limit=0 \
         -ffreestanding -fno-builtin -nostdlib -ffunction-sections -fdata-sections \
         -fuse-ld=lld -Wl,--no-relax,-T,ch32x035.ld,--gc-sections,-Map=build/cam_io_d.map
SRC = $(SHARED)/src/controller.c src/board.c src/usbfs.c src/main.c src/descriptors.c
DEPS = $(SRC) $(wildcard src/*.h $(SHARED)/inc/*.h) Makefile build/deps/.ready
.PHONY: all test check clean
all: build/cam_io_d.bin

build/deps/.ready: fetch.py
	python3 fetch.py
	touch $@

build/cam_io_d.elf: $(DEPS) ch32x035.ld src/start.S $(SHARED)/src/runtime.c $(wildcard $(SHARED)/inc/minic/*.h)
	clang -std=gnu11 -Os $(WARN) $(TARGET) $(INC) -I$(SHARED)/inc/minic \
	     src/start.S $(SRC) $(SHARED)/src/runtime.c $(STACK) -o $@
	llvm-size $@

build/cam_io_d.bin: build/cam_io_d.elf tests/image.py
	llvm-objcopy -O binary $< $@
	python3 tests/image.py $@
	cd build && sha256sum cam_io_d.bin > SHA256SUMS

test: $(DEPS) tests/test.c
	cc -std=c11 -O2 $(WARN) -I$(SHARED)/inc $(SHARED)/src/controller.c $(SHARED)/tests/test.c -o build/controller_test
	./build/controller_test
	clang -std=gnu11 -O1 -g -fsanitize=undefined,address $(WARN) $(INC) -DHOST_TEST \
	     $(SRC) tests/test.c $(STACK) -o build/device_test
	./build/device_test

check: all test
	python3 tests/image.py build/cam_io_d.bin

clean:
	rm -rf build

.PHONY: check-pins
check-pins:
	mkdir -p build
	kicad-cli sch export netlist --format kicadxml -o build/firmware.xml ../design/cam_io.kicad_sch
	python3 tests/netlist.py build/firmware.xml
