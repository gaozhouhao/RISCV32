# Start at the first byte of the flat image. The arch suite supplies main
# and calls halt with a0=0 for success, a0=1 on an assertion failure.
.section .text.startup,"ax",@progbits
.globl _start, halt
_start:
    li sp, 0x81000000
    call main
halt:
    ebreak
    nop
    nop
