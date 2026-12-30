# Adjacent CSR operations, a warm stream of multiplies, and code patched
# through the data port. No library or OS support required.
.globl _start
_start:
    li t0, 123
    csrw mcycle, t0
    csrr t1, mcycle
    li a0, 1

    li t0, 16
    li t1, 7
    .balign 16
loop:
    mul a1, t0, t1
    mul a2, t0, t1
    mul a3, t0, t1
    mul a4, t0, t1
    mul a5, t0, t1
    mul a6, t0, t1
    addi t0, t0, -1
    bnez t0, loop
    bne a1, t1, fail
    bne a6, t1, fail

    jal ra, patch
    li t2, 3
    bne s1, t2, fail
    la t0, patch
    li t1, 0x00900493       # addi s1,zero,9
    sw t1, 0(t0)
    .balign 16
    nop
    nop
    nop
    fence.i                 # next line may still be refilling
    jal ra, patch
    li t2, 9
    bne s1, t2, fail
    li a0, 0
fail:
    ebreak
    nop
    nop
.balign 16
patch:
    li s1, 3
    ret
    nop
    nop
