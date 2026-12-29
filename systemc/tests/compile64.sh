#!/usr/bin/env bash
# Usage: bash tests/compile64.sh OUTPUT_PREFIX SOURCES_AND_FLAGS...
set -euo pipefail
out=$1
shift
prefix=${CROSS_COMPILE:-riscv64-linux-gnu-}
"${prefix}gcc" -march=rv64i_zicsr_zifencei -mabi=lp64 -mcmodel=medany \
    -nostdlib -ffreestanding -static -fno-pic -fno-stack-protector -mno-relax \
    -Wl,--build-id=none,-Ttext=0x80000000 "$@" -o "$out.elf"
"${prefix}objcopy" -O binary "$out.elf" "$out.bin"
