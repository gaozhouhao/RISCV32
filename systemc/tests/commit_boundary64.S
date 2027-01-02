# The branch immediately after the ROI end marker can resolve before W
# retires the marker. Neither retirement path should count it in the ROI.
.globl _start
_start:
    slti zero, zero, 0x6a1
    li a0, 0
    nop
    nop
    slti zero, zero, 0x6a2
    bnez a0, fail
    ebreak
fail:
    nop
