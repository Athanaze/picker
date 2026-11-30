/*
 * Linker script for the CH32X035F7P6 FSR firmware.
 *
 * Flash is linked for 48 KiB, the smallest size WCH states for the F7P6 (naming rule, wchisp,
 * chprog; the datasheet table says 62 KiB and the chip reports its size in ESIG_FLACAP, shown in
 * INFO as flash_kb). Code runs from the flash alias at 0x00000000. RAM 20 KiB.
 *
 * SPDX-License-Identifier: MIT
 */
ENTRY(_start)

__stack_size = 4096; /* worst case measured with -fstack-usage: about 1.6 KiB (INFO reply + an interrupt) */

MEMORY
{
    FLASH (rx)  : ORIGIN = 0x00000000, LENGTH = 48K
    RAM   (xrw) : ORIGIN = 0x20000000, LENGTH = 20K
}

SECTIONS
{
    .init :
    {
        KEEP(*(SORT_NONE(.init)))
        . = ALIGN(4);
    } >FLASH

    .vector :
    {
        KEEP(*(.vector))
        . = ALIGN(4);
    } >FLASH

    .text :
    {
        . = ALIGN(4);
        *(.text.handle_reset)
        *(.text .text.*)
        *(.rodata .rodata.*)
        *(.srodata .srodata.*)
        . = ALIGN(4);
    } >FLASH

    .data :
    {
        . = ALIGN(4);
        _data_vma = .;
        *(.data .data.*)
        . = ALIGN(8);
        PROVIDE(__global_pointer$ = . + 0x800);
        *(.sdata .sdata.* .sdata2 .sdata2.*)
        . = ALIGN(4);
        _edata = .;
    } >RAM AT>FLASH
    _data_lma = LOADADDR(.data);
    _flash_end = LOADADDR(.data) + SIZEOF(.data);

    .bss (NOLOAD) :
    {
        . = ALIGN(4);
        _sbss = .;
        *(.sbss .sbss.* .bss .bss.* COMMON)
        . = ALIGN(4);
        _ebss = .;
    } >RAM

    /* not cleared at reset: the fault record survives the software reset (board.c) */
    .noinit (NOLOAD) :
    {
        . = ALIGN(4);
        *(.noinit .noinit.*)
        . = ALIGN(4);
        _end = .;
    } >RAM

    .stack ORIGIN(RAM) + LENGTH(RAM) - __stack_size (NOLOAD) :
    {
        _susrstack = .;
        . = . + __stack_size;
        _eusrstack = .;
    } >RAM

    /DISCARD/ : { *(.note.gnu.build-id) *(.comment) }
}

ASSERT(_end <= _susrstack, "RAM overflow: data + bss + noinit collide with the stack")
ASSERT(_flash_end <= ORIGIN(FLASH) + LENGTH(FLASH), "flash overflow (48 KiB)")
ASSERT(_vector_base == 4, "vector table must follow the reset jump at address 0")
