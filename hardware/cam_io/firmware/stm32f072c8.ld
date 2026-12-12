ENTRY(Reset_Handler)
MEMORY {
  FLASH (rx) : ORIGIN = 0x08000000, LENGTH = 64K
  RAM (rwx)  : ORIGIN = 0x20000000, LENGTH = 16K
}
_stack = ORIGIN(RAM) + LENGTH(RAM);
SECTIONS {
  .vectors : { KEEP(*(.vectors)) } > FLASH
  .text : { *(.text*) *(.rodata*) . = ALIGN(4); } > FLASH
  .ARM.exidx : { *(.ARM.exidx*) } > FLASH
  .data : { . = ALIGN(4); _data_start = .; *(.data*) . = ALIGN(4); _data_end = .; } > RAM AT > FLASH
  _data_src = LOADADDR(.data);
  .bss (NOLOAD) : { . = ALIGN(4); _bss_start = .; *(.bss*) *(COMMON) . = ALIGN(4); _bss_end = .; } > RAM
  .noinit (NOLOAD) : { . = ALIGN(4); KEEP(*(.noinit)) } > RAM
  ASSERT(SIZEOF(.vectors) == 192, "Wrong vector table")
  ASSERT(_stack - (ADDR(.noinit) + SIZEOF(.noinit)) >= 4096, "Too little stack space")
}
