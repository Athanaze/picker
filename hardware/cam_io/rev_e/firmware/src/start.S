.section .start,"ax"
.global _start, reset
.option norvc
_start:
    j reset
    .ascii "CAMD-X035G8R"
reset:
    csrci mstatus, 8
    la t0, trap
    csrw mtvec, t0
    la sp, _stack
    la a0, _load
    la a1, _data
    la a2, _bss
    la a3, _end
1:
    bgeu a1, a2, 2f
    lw t0, 0(a0)
    sw t0, 0(a1)
    addi a0, a0, 4
    addi a1, a1, 4
    j 1b
2:
    bgeu a1, a3, 3f
    sw zero, 0(a1)
    addi a1, a1, 4
    j 2b
3:
    call main
.balign 4
trap:
    // Request full reset even for faults before watchdog initialization.
    li t0, 0xe000ed10
    li t1, 0x80000000
    sw t1, 0(t0)
    j trap
