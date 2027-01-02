# Oldest-ready retirement, tag wrap, a shadowed writer and precise side effects.
.globl _start
_start:
    li a0, 1
    li t0, 13
    li t1, 29
    add t2, t0, t1
    add t3, t2, t2
    li t4, 84
    bne t3, t4, fail

    # Warm the whole loop first. On the next iterations cold data misses
    # hold the head while more than 16 independent writers try to enter.
    la s0, data
    li s1, 3
    .balign 16
fill:
    ld s2, 0(s0)
    .rept 36
    addi s3, t2, 1
    .endr
    addi s4, s3, 1
    addi s0, s0, 64
    addi s1, s1, -1
    bnez s1, fill
    li t5, 44
    bne s4, t5, fail

    # The later writer of s2 leaves EX and is evicted from the bypasses.
    # Retiring the older load must not expose it in place of the younger one.
    ld s2, 0(s0)
    addi s2, t2, 2
    addi t3, t2, 3
    addi t4, t2, 4
    addi t6, t2, 5
    addi s5, s2, 1
    li t0, 45
    bne s5, t0, fail
    sd s5, 8(s0)
    ld s6, 8(s0)
    bne s6, t0, fail

    # CSR read-modify-write, including a zero destination, then MMIO.
    li t1, 256
    csrw mtvec, t1
    li t2, 4
    csrrs t3, mtvec, t2
    bne t3, t1, fail
    csrr t3, mtvec
    addi t1, t1, 4
    bne t3, t1, fail
    li t4, 0x10000000
    li t5, 75
    sb t5, 0(t4)
    li a0, 0
fail:
    ebreak
    nop
.section .data
.balign 64
data:
    .zero 256
