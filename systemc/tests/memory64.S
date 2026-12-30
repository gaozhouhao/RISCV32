# Two aligned addresses in bank 1, different rows. Code stays in bank 0.
.globl _start
_start:
    li a0, 1
    li t0, 0x80002800
    li t1, 0x80004800
    li t2, -7
    sd t2, 0(t0)
    ld t3, 0(t0)
    bne t3, t2, fail
    sw t2, 0(t1)
    lw t4, 0(t1)
    bne t4, t2, fail
    lw t5, 4(t0)
    li t6, -1
    bne t5, t6, fail

    # CLINT and UART are local peripherals, outside the memory schedule.
    li t0, 0x02000048
    lw t1, 0(t0)
    beqz t1, fail
    li t0, 0x10000000
    li t1, 46
    sb t1, 0(t0)
    li a0, 0
fail:
    ebreak
    nop
    nop
