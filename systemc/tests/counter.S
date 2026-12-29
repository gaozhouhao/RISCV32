# A write of zero must be visible if mcycle is writable.
.globl _start
_start:
    li a0, 0
    csrr t0, mcycle
    csrw mcycle, zero
    csrr t1, mcycle
    bltu t1, t0, done
    li a0, 1
done:
    ebreak
    nop
