ENTRY(_start)
MEMORY {
    FLASH (rx) : ORIGIN = 0,          LENGTH = 62K
    RAM (rwx)  : ORIGIN = 0x20000000, LENGTH = 20K
}
SECTIONS {
    .text : {
        KEEP(*(.start))
        *(.text .text.*)
        *(.rodata .rodata.* .srodata .srodata.*)
        . = ALIGN(4);
    } > FLASH
    .data : {
        _data = .;
        *(.data .data.* .sdata .sdata.*)
        . = ALIGN(4);
    } > RAM AT> FLASH
    _load = LOADADDR(.data);
    .bss (NOLOAD) : {
        _bss = .;
        *(.bss .bss.* .sbss .sbss.* COMMON)
        . = ALIGN(4);
        _end = .;
    } > RAM
    _stack = ORIGIN(RAM) + LENGTH(RAM);
    ASSERT(_end <= _stack - 4096, "reserve at least 4 KiB stack")
    ASSERT(reset == 16, "unexpected reset target")
}
