# A bad address must trap without truncating to the low 32 bits, touching
# scratch, or writing the destination register. Resume via MRET.
.globl _start
_start:
    li a0, 1
    la t0, handler
    csrw mtvec, t0
    la s0, scratch
    li s1, 1
    slli s1, s1, 32
    add s2, s0, s1
    li s3, 42
    li s4, 0

    li a1, 5
    ld s3, 0(s2)
    li a1, 7
    sd s3, 0(s2)
    li a1, 4
    ld s3, 4(s0)
    li a1, 6
    sd s3, 4(s0)
    li a1, 2
    .word 0x0200191b  # reserved SLLIW encoding with imm[5] set

    li a1, 1
    la s5, resume
    add s6, s5, s1
    jr s6
    nop
resume:
    li t1, 6
    bne s4, t1, fail
    li t1, 42
    bne s3, t1, fail
    ld t2, 0(s0)
    bnez t2, fail
    ld t2, 8(s0)
    bnez t2, fail
    li a0, 0
fail:
    ebreak
    nop
    nop
.balign 4
handler:
    csrr t0, mcause
    bne t0, a1, fail
    addi s4, s4, 1
    csrr t1, mepc
    li t2, 1
    beq t0, t2, fetch
    addi t1, t1, 4
    csrw mepc, t1
    mret
    nop
fetch:
    bne t1, s6, fail
    csrw mepc, s5
    mret
    nop
.section .data
.balign 8
scratch:
    .dword 0, 0
