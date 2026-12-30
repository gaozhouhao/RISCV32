# Mark a region containing a cold line, store/load hits, a dependent M
# chain and a loop. Initialization and the final result check stay outside.
.globl _start
_start:
    li a0, 1
    li s0, 0x80004000
    li t0, 5
    li t1, 21
    li t2, 7
    slti zero, zero, 0x6a1
    .balign 16
loop:
    sd t1, 0(s0)
    ld t3, 0(s0)
    mul t4, t3, t2
    div t5, t4, t2
    addi t1, t5, 1
    addi t0, t0, -1
    bnez t0, loop
    slti zero, zero, 0x6a2
    addi a0, t1, -26
    ebreak
    nop
    nop
