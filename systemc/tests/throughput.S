# 8 instructions fit in two lines. Branch prediction is warm after one lap.
.globl _start
_start:
    li a0, 0
    li t0, 64
    nop
    nop
loop:
    addi a1, a1, 1
    addi a2, a2, 1
    addi a3, a3, 1
    addi a4, a4, 1
    addi a5, a5, 1
    addi t1, t1, 1
    addi t0, t0, -1
    bnez t0, loop
    addi a0, a1, -64
    ebreak
    nop
    nop
