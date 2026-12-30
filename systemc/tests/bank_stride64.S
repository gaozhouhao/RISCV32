# 32 conditional branches at an eight-byte stride. Three taken passes
# follow each fall-through pass, keeping the base counters changing.
.globl _start
_start:
    li a0, 1
    li t0, 64
    li t2, 0
loop:
    andi t1, t0, 3
    .rept 32
    bnez t1, 1f
    addi t2, t2, 1
1:
    .endr
    addi t0, t0, -1
    bnez t0, loop
    li t3, 512
    bne t2, t3, fail
    li a0, 0
fail:
    ebreak
