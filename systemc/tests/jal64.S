# Train the same call and backward jump, then change the call target.
.globl _start
_start:
    li a0, 1
    li s0, 8
    li s1, 0
    li s2, 0
callsite:
    jal ra, first
resume:
    addi s0, s0, -1
    beqz s0, finished
back:
    j callsite
    ebreak
first:
    addi s1, s1, 1
    ret
    nop
finished:
    la t0, resume
    bne ra, t0, fail
    bnez s2, verify
    li s2, 1
    li s0, 2
    la t0, callsite
    li t1, 0x100000ef       # jal ra, callsite+256
    sw t1, 0(t0)
    fence.i
    j callsite
verify:
    li t1, 18
    bne s1, t1, fail
    # A cold JAL to fall-through still writes its link register.
    jal s3, sequential
sequential:
    la t0, sequential
    bne s3, t0, fail
    # A non-return JALR remains unpredicted, even on a repeated target.
    la t2, landing
    li t0, 3
indirect:
    jalr zero, 0(t2)
    ebreak
landing:
    addi t0, t0, -1
    bnez t0, indirect
    li a0, 0
fail:
    ebreak
    nop
    nop
    .org 0x110
second:
    addi s1, s1, 5
    ret
    nop
