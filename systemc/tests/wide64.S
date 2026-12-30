.globl _start
_start:
    li a0, 1
    la x16, scratch
    li x31, 0x81234567fedcba98
    sd x31, 0(x16)
    ld x30, 0(x16)
    bne x30, x31, fail
    lw x29, 0(x16)
    li x28, -0x1234568
    bne x29, x28, fail
    lwu x27, 4(x16)
    li x26, 0x81234567
    bne x27, x26, fail
    srai x25, x31, 63
    li x24, -1
    bne x25, x24, fail
    srli x23, x31, 32
    bne x23, x26, fail
    li x22, 63
    srlw x21, x31, x22
    bne x21, a0, fail
    sraw x20, x27, x22
    bne x20, x24, fail
    addiw x19, x31, 0
    bne x19, x28, fail
    slliw x18, a0, 31
    subw x17, zero, x18
    bne x17, x18, fail
    bgez x17, fail

    # Verify that writing mcycle preserves its upper half across rollover.
    li t0, 0x12345678fffffffe
    csrw mcycle, t0
    # Allow two increments even with consecutive single-cycle commits.
    nop
    nop
    csrr t1, mcycle
    srli t1, t1, 32
    li t2, 0x12345679
    bne t1, t2, fail
    li a0, 0
fail:
    ebreak
    nop
    nop
.section .data
.balign 8
scratch:
    .dword 0
