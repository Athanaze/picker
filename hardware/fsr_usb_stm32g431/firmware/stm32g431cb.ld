/* Linker script for STM32G431CBT6 (LQFP-48, picker Rev-B fsr_usb_stm32g431)
 * Verified against ST DS12589 Rev 6 & RM0440 Rev 9 Table 4:
 *   - FLASH: 128 KB @ 0x08000000 - 0x0801FFFF
 *   - SRAM:   32 KB @ 0x20000000 - 0x20007FFF
 *             (SRAM1 16 KB + SRAM2 6 KB + CCM-aliased 10 KB contiguous)
 */

ENTRY(Reset_Handler)

MEMORY
{
    FLASH (rx)  : ORIGIN = 0x08000000, LENGTH = 128K
    RAM   (rwx) : ORIGIN = 0x20000000, LENGTH = 32K
}

_estack = ORIGIN(RAM) + LENGTH(RAM);

SECTIONS
{
    .isr_vector :
    {
        . = ALIGN(4);
        KEEP(*(.isr_vector))
        . = ALIGN(4);
    } > FLASH

    .text :
    {
        . = ALIGN(4);
        *(.text)
        *(.text.*)
        *(.rodata)
        *(.rodata.*)
        . = ALIGN(4);
        _etext = .;
    } > FLASH

    _sidata = LOADADDR(.data);

    .data :
    {
        . = ALIGN(4);
        _sdata = .;
        *(.data)
        *(.data.*)
        . = ALIGN(4);
        _edata = .;
    } > RAM AT > FLASH

    .bss (NOLOAD) :
    {
        . = ALIGN(4);
        _sbss = .;
        __bss_start__ = _sbss;
        *(.bss)
        *(.bss.*)
        *(COMMON)
        . = ALIGN(4);
        _ebss = .;
        __bss_end__ = _ebss;
    } > RAM

    /* Preserved across soft NVIC_SystemReset() for clean ROM USB-DFU jump */
    .noinit (NOLOAD) :
    {
        . = ALIGN(4);
        _snoinit = .;
        *(.noinit)
        *(.noinit.*)
        . = ALIGN(4);
        _enoinit = .;
    } > RAM

    /* Ensure at least 4 KB remains for MSP stack */
    _min_stack_size = 4096;
    ._stack_check (NOLOAD) :
    {
        . = ALIGN(8);
        . = . + _min_stack_size;
        . = ALIGN(8);
    } > RAM

    /DISCARD/ :
    {
        *(.ARM.exidx*)
        *(.ARM.extab*)
        *(.eh_frame*)
    }
}
