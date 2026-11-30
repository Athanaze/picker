/*
 * Start-up code of the emulator self-test (bare metal, no SDK).
 * Machine mode throughout; HPE (hardware stacking) and nesting enabled (INTSYSCR = 3) so the
 * HPE path of the emulator is exercised; mtvec mode 3 = table of absolute handler addresses.
 *
 * SPDX-License-Identifier: MIT
 */
    .section .init, "ax", @progbits
    .globl  _start
    .option push
    .option norvc
_start:
    j       reset
    .option pop

    .section .text.reset, "ax", @progbits
reset:
    la      sp, _estack
    la      a0, _sidata
    la      a1, _sdata
    la      a2, _edata
1:  bgeu    a1, a2, 2f
    lw      t0, 0(a0)
    sw      t0, 0(a1)
    addi    a0, a0, 4
    addi    a1, a1, 4
    j       1b
2:  la      a0, _sbss
    la      a1, _ebss
3:  bgeu    a0, a1, 4f
    sw      zero, 0(a0)
    addi    a0, a0, 4
    j       3b
4:  li      t0, 0x1f
    csrw    0xbc0, t0           /* CORECFGR */
    li      t0, 3
    csrw    0x804, t0           /* INTSYSCR: HWSTKEN + INESTEN */
    la      t0, vectors
    ori     t0, t0, 3
    csrw    mtvec, t0
    li      t0, 0x1800          /* MPP = M, MIE = 0 */
    csrw    mstatus, t0
    call    main
5:  j       5b

/* IRQ 49 handler WITHOUT any register saving: it clobbers every caller-saved register and
 * returns with mret.  Correct only because HPE restores them (RM 7.1.1, INTSYSCR.HWSTKEN). */
    .section .text.hpe_isr, "ax", @progbits
    .globl  hpe_isr
hpe_isr:
    li      ra, 0x11
    li      t0, 0x22
    li      t1, 0x33
    li      t2, 0x44
    li      a0, 0x55
    li      a1, 0x66
    li      a2, 0x77
    li      a3, 0x88
    li      a4, 0x99
    li      a5, 0xaa
    li      a6, 0xbb
    li      a7, 0xcc
    li      t3, 0xdd
    li      t4, 0xee
    li      t5, 0xff
    la      t6, hpe_hits
    lw      t0, 0(t6)
    addi    t0, t0, 1
    sw      t0, 0(t6)
    li      t6, 0x1234
    mret

/* Load known values into the caller-saved registers, raise IRQ 49 through PFIC_IPSR2, keep
 * going a few instructions, then check that every register still holds its value.
 * Returns a0 = 1 if all registers survived. */
    .globl  hpe_probe
hpe_probe:
    addi    sp, sp, -16
    sw      ra, 12(sp)
    sw      s0, 8(sp)
    li      s0, 0xE000E204      /* PFIC_IPSR2: bit 17 = IRQ 49 */
    li      t0, 0x101
    li      t1, 0x202
    li      t2, 0x303
    li      a1, 0x404
    li      a2, 0x505
    li      a3, 0x606
    li      a4, 0x707
    li      a5, 0x808
    li      a6, 0x909
    li      a7, 0xa0a
    li      t3, 0xb0b
    li      t4, 0xc0c
    li      t5, 0xd0d
    li      t6, 0xe0e
    li      a0, 0x20000         /* bit 17 */
    li      ra, 0xf0f
    sw      a0, 0(s0)           /* interrupt becomes pending here */
    nop
    nop
    nop
    li      a0, 0
    li      s0, 0x101
    bne     t0, s0, 9f
    li      s0, 0x202
    bne     t1, s0, 9f
    li      s0, 0x303
    bne     t2, s0, 9f
    li      s0, 0x404
    bne     a1, s0, 9f
    li      s0, 0x505
    bne     a2, s0, 9f
    li      s0, 0x606
    bne     a3, s0, 9f
    li      s0, 0x707
    bne     a4, s0, 9f
    li      s0, 0x808
    bne     a5, s0, 9f
    li      s0, 0x909
    bne     a6, s0, 9f
    li      s0, 0xa0a
    bne     a7, s0, 9f
    li      s0, 0xb0b
    bne     t3, s0, 9f
    li      s0, 0xc0c
    bne     t4, s0, 9f
    li      s0, 0xd0d
    bne     t5, s0, 9f
    li      s0, 0xe0e
    bne     t6, s0, 9f
    li      s0, 0xf0f
    bne     ra, s0, 9f
    li      a0, 1
9:  lw      ra, 12(sp)
    lw      s0, 8(sp)
    addi    sp, sp, 16
    ret

/* Interrupt latency after re-enabling interrupts (self-test stage 9).  SysTick is pending while
 * mstatus.MIE = 0.  a0 = 0: enable with `csrsi mstatus, 8`; a0 = 1: with `csrs mstatus, t0` (a
 * register, as an irq_restore() does).  The loop counts in lat_count; the SysTick handler copies
 * it and sets lat_done.  The interrupt is taken right after the enabling instruction, so the
 * handler must see 0. */
    .globl  irqlat_probe
irqlat_probe:
    la      t1, lat_count
    sw      zero, 0(t1)
    la      t2, lat_done
    sw      zero, 0(t2)
    li      t0, 8
    bnez    a0, 1f
    csrsi   mstatus, 8
    j       2f
1:  csrs    mstatus, t0
2:  lw      t3, 0(t1)
    addi    t3, t3, 1
    sw      t3, 0(t1)
    lw      t4, 0(t2)
    beqz    t4, 2b
    csrci   mstatus, 8
    ret
