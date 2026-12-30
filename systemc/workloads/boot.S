.section .text.boot,"ax",@progbits
.globl _start
.option arch, +zicsr
_start:
    .option push
    .option norelax
    la sp, __stack
    la tp, __tls_base
    .option pop
    la t0, fault
    csrw mtvec, t0
    call run_workload
    ebreak
fault:
    csrr a0, mcause
    addi a0, a0, 128
    ebreak
    nop
    nop
