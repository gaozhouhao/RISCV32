# Two identical passes with overlapping conditional branches and a held load.
.globl _start
_start:
    li a0, 1
    li s1, 0
    li s2, 2
    la s3, _start
again:
    li s0, 48
loop:
    andi t1, s0, 1
    bnez t1, odd
    addi s1, s1, 1
odd:
    bnez t1, skip
    addi s1, s1, 2
skip:
    lw t2, 0(s3)
    bnez t2, loaded
    j fail
loaded:
    # Taken even when the next PC matches the fall-through prediction.
    beq zero, zero, adjacent
adjacent:
    beq zero, zero, next
next:
    andi t3, s0, 7
    bnez t3, resume
    jal ra, sub
resume:
    addi s0, s0, -1
    bnez s0, loop
    addi s2, s2, -1
    beqz s2, verify
    fence.i
    j again
sub:
    addi s1, s1, 4
    ret
verify:
    li t0, 192
    bne s1, t0, fail
    li a0, 0
fail:
    ebreak
