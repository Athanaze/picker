/* Emulator self-test: 62 KB flash at 0 (aliased 0x08000000), 20 KB SRAM.  SPDX-License-Identifier: MIT */
MEMORY
{
  FLASH (rx) : ORIGIN = 0x00000000, LENGTH = 62K
  RAM (xrw)  : ORIGIN = 0x20000000, LENGTH = 20K
}
ENTRY(_start)
SECTIONS
{
  .init : { KEEP(*(.init)) } > FLASH
  .vectors : ALIGN(64) { KEEP(*(.vectors)) } > FLASH
  .text : { *(.text .text.*) *(.rodata .rodata.* .srodata .srodata.*) . = ALIGN(4); } > FLASH
  _sidata = LOADADDR(.data);
  .data : { _sdata = .; *(.data .data.* .sdata .sdata.*) . = ALIGN(4); _edata = .; } > RAM AT > FLASH
  .bss (NOLOAD) : { _sbss = .; *(.bss .bss.* .sbss .sbss.* COMMON) . = ALIGN(4); _ebss = .; } > RAM
  _estack = ORIGIN(RAM) + LENGTH(RAM);
}
