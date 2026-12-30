# Six identical runs train the predictor. The shorter seventh run
# invalidates its old count. Repeat after the change, then force overflow.
.globl _start
_start:
    li a0, 1
    li s0, 0
    la s1, counts
    li s2, 0
outer:
    lwu t0, 0(s1)
    addi s1, s1, 4
    beqz t0, tight_start
inner:
    addi s2, s2, 1
    addi t0, t0, -1
    nop
branch:
    bnez t0, inner
    addi s0, s0, 1
    j outer
tight_start:
    li t0, 9
tight_outer:
    li t1, 8
tight:
    addi t1, t1, -1
tight_branch:
    bnez t1, tight
    addi t0, t0, -1
    bnez t0, tight_outer
    li t0, 4368
    bne s2, t0, fail
    li a0, 0
fail:
    ebreak
.balign 4
counts:
    .word 40,40,40,40,40,40,3,3,3,3,3,4098,3,3,3,3,3,0
