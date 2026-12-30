# Long streams of correctly predicted back edges keep a single bank busy
# even when the queue contains only one dirty index.
.globl _start
_start:
    li a0, 1
    li t1, 8
    li t2, 0
outer:
    li t0, 24
inner:
    addi t0, t0, -1
    bnez t0, inner
    addi t2, t2, 1
    # Fill more distinct updates than the largest FIFO can hold.
    .rept 12
    beq zero, zero, 1f
1:
    .endr
    addi t1, t1, -1
    bnez t1, outer
    fence.i
    li t3, 8
    bne t2, t3, fail
    li a0, 0
fail:
    ebreak
