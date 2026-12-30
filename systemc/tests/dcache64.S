# Five addresses compete for four ways of the 4 MiB D-cache. All are
# above the previous RAM ceiling. Test the last eight bytes of each line.
.globl _start
_start:
    li a0, 1
    li t0, 0x82000000
    li t1, 0x100000
    li t2, 0x1122334455667788
    sd t2, 56(t0)
    li t2, -2
    sb t2, 57(t0)
    sh t2, 58(t0)
    sw t2, 60(t0)
    lb t3, 57(t0)
    bne t3, t2, fail
    lh t3, 58(t0)
    bne t3, t2, fail
    lw t3, 60(t0)
    bne t3, t2, fail
    lbu t3, 57(t0)
    li t4, 254
    bne t3, t4, fail
    lhu t3, 58(t0)
    li t4, 65534
    bne t3, t4, fail
    lwu t3, 60(t0)
    li t4, 0xfffffffe
    bne t3, t4, fail
    mv t3, t0
    li t4, 4
fill:
    add t3, t3, t1
    sd t4, 56(t3)
    addi t4, t4, -1
    bnez t4, fill
    ld t5, 56(t0)
    li t6, 0xfffffffefffefe88
    bne t5, t6, fail
    add t0, t0, t1
    ld t5, 56(t0)
    li t6, 4
    bne t5, t6, fail
    li a0, 0
fail:
    ebreak
    nop
    nop
