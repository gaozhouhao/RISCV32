# Two taken branches 1024 bytes apart alias through 256 entries.
# After the first lap each should retain its own counter at 512.
.globl _start
_start:
    li a0, 1
    li t0, 13
    slti zero, zero, 0x6a1
    nop
first:
    beq zero, zero, body
    ebreak
    .org 0x40c
body:
    addi t0, t0, -1
second:
    bnez t0, first
    slti zero, zero, 0x6a2
    # Taken, then twice not-taken. A tag hit must still count
    # when the weakened counter predicts fall-through.
    li t1, 0
    jal ra, probe
    li t1, 1
    jal ra, probe
    jal ra, probe
    fence.i
    li t1, 0
    jal ra, probe
    li a0, 0
    ebreak
    nop
    nop
probe:
    beqz t1, done
    nop
done:
    ret
    nop
    nop
