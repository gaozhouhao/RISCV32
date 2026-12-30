.globl _start
_start:
    li a0, 1
    li t0, -1
    li t1, 2
    li t2, 7

# A multiply and an ALU consumer finish behind an older division.
older:
    divu s1, t0, t1
overlap:
    mul s2, t1, t2
forward:
    add s3, s2, t1
    addi s4, t2, 4
blocked:
    add s5, s3, s4
    li a1, 27
    bne s5, a1, fail

# The dependent request waits, so the following independent MUL is
# already buffered by IF when the divider completes.
producer:
    divu s1, t0, t1
first_mul:
    mul s6, s1, t1
second_mul:
    mul s7, t2, t1
    li a1, -2
    bne s6, a1, fail
    li a1, 14
    bne s7, a1, fail

# Only one divider. A second independent divide must wait for it.
divide_a:
    divu s1, t0, t1
divide_b:
    remu s8, t0, t1
    li a1, 1
    bne s8, a1, fail

# Youngest pending producer wins even before the older division retires.
    divu s1, t0, t1
    mul s1, t1, t2
    add s9, s1, t1
    li a1, 16
    bne s9, a1, fail

    divu s1, t0, t1
raw_mul:
    mul s5, s1, t1
raw_add:
    add s10, s5, t1
    bnez s10, fail

# Only the speculative fall-through is killed, not the outstanding DIVU.
    divu s1, t0, t1
    beq zero, zero, target
wrong_path:
    mul s1, t1, t2
target:
    srli a1, t0, 1
    bne s1, a1, fail
    la t3, scratch
    mul s2, t1, t2
    sd s2, 0(t3)
slow_load:
    ld s3, 0(t3)
behind_load:
    mul s6, t1, t2
    add s7, s6, t1
    mul s4, s3, t2
    li a1, 16
    bne s7, a1, fail
    li a1, 98
    bne s4, a1, fail

# With direct fetch, an eight-cycle DIVU and a three-cycle MUL finish together.
    li a1, 512
dual_div:
    divu s5, a1, t2
dual_mul:
    mul s6, t1, t2
    add s7, s5, s6
    li a1, 87
    bne s7, a1, fail

    divu zero, t0, t1
    mul zero, t1, t2

# Reserved OP-32 encodings and a faulting load must take precise traps.
    la t4, handler
    csrw mtvec, t4
    li s11, 0
    li a1, 2
    divu s1, t0, t1
    .word 0x0200103b
    .word 0x0200203b
    .word 0x0200303b
    li a1, 4
    divu s1, t0, t1
    ld s2, 1(t3)
    li a1, 4
    bne s11, a1, fail
    li a1, 14
    bne s2, a1, fail
    li a0, 0
fail:
    ebreak
    nop
    nop
handler:
    csrr t5, mcause
    bne t5, a1, fail
    addi s11, s11, 1
    csrr t5, mepc
    addi t5, t5, 4
    csrw mepc, t5
    mret
    nop
    nop
.section .data
.balign 8
scratch:
    .dword 0
