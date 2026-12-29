.globl _start
_start:
    lui t0, 0x80001
    sw zero, 0(t0)
    lw a0, 0(t0)
    ebreak
    nop
    nop
