# No libc or linker script. Use only x0..x15.
.option norvc
.section .text
.globl _start
_start:
    la t0, handler
    csrw mtvec, t0
    ecall
    li a1, 11
    bne a2, a1, fail
    csrr a3, mstatus
    li a1, 0x1880
    bne a3, a1, fail
    la s0, scratch
    li s1, 12
loop:
    sw s1, 0(s0)
    lw t0, 0(s0)
    addi t0, t0, -1
    addi s1, s1, -1
    bne s1, t0, fail
    bnez s1, loop
    li t1, -1
    sb t1, 3(s0)
    lb t2, 3(s0)
    bne t2, t1, fail
    sh t1, 0(s0)
    lhu t2, 0(s0)
    li a1, 65535
    bne t2, a1, fail
    csrr t1, mcycle
#ifdef CACHE
    li a1, 0x02000000
#else
    li a1, 0xa0000000
#endif
    lw t0, 0x48(a1)
    lw t2, 0x4c(a1)
    bnez t2, fail
    beqz t0, fail
    csrr t2, mcycle
    bgeu t1, t2, fail
    li a0, 0
    ebreak
    nop
fail:
    li a0, 1
    ebreak
    nop
handler:
    csrr a2, mcause
    csrr t1, mepc
    addi t1, t1, 4
    csrw mepc, t1
    mret
    nop
.balign 16
scratch:
    .word 0
