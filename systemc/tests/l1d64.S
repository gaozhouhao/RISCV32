# Warm both ports, then sustain a mixed stream on one word. Alternate
# store payloads so a stale value is visible in the retirement trace.
.globl _start
_start:
    li a0, 1
    li s0, 0x81000000
    li s1, 0x1122334455667788
    li s2, -7
    li s3, 4
    .balign 16
stream:
    .rept 16
    sd s1, 0(s0)
    ld t1, 0(s0)
    sb s2, 7(s0)
    ld t2, 0(s0)
    .endr
    addi s3, s3, -1
    bnez s3, stream
    bne t1, s1, fail
    li t4, 0xf922334455667788
    bne t2, t4, fail

    # Back-to-back misses, a store behind an older miss and a recent
    # destination shadowing a previous load during the stall.
    .balign 16
    ld t1, 64(s0)
    sd s2, 0(s0)
    ld t1, 128(s0)
    li t1, 123
    addi t2, t1, 1
    li t4, 124
    bne t2, t4, fail
    ld t1, 0(s0)
    bne t1, s2, fail

    # Stride 1 MiB aliases both levels. Displace dirty lines whose old
    # copies may no longer be in L2, then reload through DRAM.
    li s3, 18
    li s4, 0x100000
    mv s5, s0
fill:
    sd s3, 56(s5)
    add s5, s5, s4
    addi s3, s3, -1
    bnez s3, fill
    li s3, 18
    mv s5, s0
verify:
    ld t1, 56(s5)
    bne t1, s3, fail
    add s5, s5, s4
    addi s3, s3, -1
    bnez s3, verify
    ld t1, 0(s0)
    bne t1, s2, fail

    # Nine lines in a different L1 set, each with its own L2 set.
    # The tenth access must miss in L1 and hit in L2.
    li s3, 9
    li s4, 4096
    addi s5, s0, 192
other:
    sd s3, 0(s5)
    add s5, s5, s4
    addi s3, s3, -1
    bnez s3, other
    ld t1, 192(s0)
    li t2, 9
    bne t1, t2, fail
    li a0, 0
fail:
    ebreak
    nop
    nop
