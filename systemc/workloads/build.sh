#!/usr/bin/env bash
# Use the RV64IM/LP64 multilib only. Avoid host include paths leaking into libc.
set -euo pipefail
unset CPATH C_INCLUDE_PATH LIBRARY_PATH
out=$1
mib=$2
shift 2
prefix=$PWD/build/workloads/rv/usr
tools=$prefix/bin/riscv64-unknown-elf
pico=$prefix/lib/picolibc/riscv64-unknown-elf
(
    cd "$out"
    "$tools-objcopy" -I binary -O elf64-littleriscv -B riscv \
        --rename-section .data=.rodata,alloc,load,readonly,data,contents \
        --redefine-sym _binary_inp_in_start=input_start --redefine-sym _binary_inp_in_end=input_end inp.in input.o
)
"$tools-gcc" -march=rv64im -mabi=lp64 -mcmodel=medany -mstrict-align -mno-relax \
    -O2 -ffunction-sections -fdata-sections -static -nostdlib -std=gnu11 \
    -isystem "$pico/include" -L"$pico/lib/rv64im/lp64" \
    -Wl,--gc-sections,--build-id=none,--defsym=__ram_bytes=$((mib << 20)),-T,workloads/rv64.ld \
    workloads/boot.S workloads/runtime.c "$out/input.o" "$@" \
    -Wl,--start-group -lc -lm -lgcc -Wl,--end-group -o "$out/run.elf"
"$tools-objcopy" -O binary "$out/run.elf" "$out/run.bin"
