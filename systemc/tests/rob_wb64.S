# Keep the code and data hot. DIVU 7/7 takes 5 cycles, MUL takes 3.
# The fifth disjoint ALU instruction can issue as the full EX queue drains.
.globl _start
_start:
    li a0, 1
    li t0, 7
    li t1, 12
    la s0, data
    ld t2, 0(s0)
    .balign 16
loop:
    divu a1, t0, t0
    addi a2, t0, 2
    mul a3, t0, t0
    addi a4, t0, 4
    add a5, a3, a1
    # Drain X before the load burst via a real load-use dependency.
    ld s5, 0(s0)
    add s5, s5, t0
    # A burst of returning loads competes with the younger ALU results.
    ld s1, 0(s0)
    ld s2, 8(s0)
    ld s3, 16(s0)
    ld s4, 24(s0)
    add a6, a4, a5
    add a7, a2, a6
    add t3, s1, s2
    add t4, s3, s4
    add t5, t3, t4
    add t6, t5, a7
    addi t1, t1, -1
    bnez t1, loop
    li t0, 80
    bne t6, t0, fail
    li a0, 0
fail:
    ebreak
.section .data
.balign 64
data:
    .dword 1, 2, 3, 4
