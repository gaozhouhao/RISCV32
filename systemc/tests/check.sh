#!/usr/bin/env bash
set -euo pipefail
export SYSTEMC_DISABLE_COPYRIGHT_MESSAGE=1
cc=${CROSS_COMPILE:-riscv64-linux-gnu-}gcc
objcopy=${CROSS_COMPILE:-riscv64-linux-gnu-}objcopy
# Build small self-contained programs so make check needs no AM checkout.
for mode in npc cache; do
    flags=()
    if [[ $mode == cache ]]; then flags+=(-DCACHE); fi
    for name in pipeline fence counter store throughput; do
        file="build/$mode/$name"
        "$cc" -march=rv32e_zicsr_zifencei -mabi=ilp32e -nostdlib -static -fno-pic \
            -Wl,--build-id=none,-Ttext=0x80000000 "${flags[@]}" tests/$name.S -o "$file.elf"
        "$objcopy" -O binary "$file.elf" "$file.bin"
    done
done

build/rv32sc build/npc/pipeline.bin --max 10000
build/rv32sc build/cache/pipeline.bin --cache --bp 0 --lines 8 --max 10000
build/npc/Vcpu build/npc/pipeline.bin --max 10000
for mode in npc cache; do
    build/$mode/Vcpu build/$mode/throughput.bin --trace build/$mode/throughput.csv --max 5000
done
build/cache/Vcpu build/cache/pipeline.bin --max 10000
build/cache/Vcpu build/cache/pipeline.bin --latency 8 --max 10000
build/cache/Vcpu build/cache/fence.bin --max 256
build/cache/Vcpu build/cache/store.bin --max 256 --trace build/store.csv

# A lockstep mismatch (exit 3) or simulator error must never count as
# reproducing an RTL issue. Check the failing condition in the trace too.
reproduce() {
    local expected=$1 name=$2 rc=0
    shift 2
    "$@" --max 256 --trace "build/$name.csv" > "build/$name.log" || rc=$?
    cat "build/$name.log"
    [[ $rc == "$expected" ]]
}
reproduce 2 fence-npc build/npc/Vcpu build/npc/fence.bin
reproduce 2 split build/cache/Vcpu build/cache/store.bin --split-store
reproduce 1 counter build/cache/Vcpu build/cache/counter.bin
python3 tests/diagnose.py
