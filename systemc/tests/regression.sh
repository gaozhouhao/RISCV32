#!/usr/bin/env bash
set -euo pipefail
export SYSTEMC_DISABLE_COPYRIGHT_MESSAGE=1
dir=${ARCH_TEST_DIR:-../riscv-arch-test-am}
shopt -s nullglob
sources=("$dir"/riscv-test-suite/rv32e_m/E/src/*.S)
if (( ${#sources[@]} == 0 )); then
    echo "Missing rv32e_m/E test sources in $dir" >&2
    exit 1
fi
for mode in npc cache; do
    log=build/$mode/regression.log
    : > "$log"
    for src in "${sources[@]}"; do
        name=${src##*/}
        image="$dir/build/${name%.S}-riscv32e-npc.bin"
        [[ -s $image ]] || { echo "Missing $image (run rv32 check first)" >&2; exit 1; }
        echo "$mode $name" >> "$log"
        build/$mode/Vcpu "$image" --max 1500000 >> "$log" || { tail "$log"; exit 1; }
    done
    awk -v mode="$mode" -v expected="${#sources[@]}" '
        /^LOCKSTEP PASS / {
            split($3, c, "="); split($4, r, "=")
            cycles += c[2]; retired += r[2]; n++
        }
        END {
            printf "%s: %d/%d PASS, %d cycles, %d retired\n", mode,n,expected,cycles,retired
            if (n != expected) exit 1
        }' "$log"
done
