#!/usr/bin/env bash
set -euo pipefail
export SYSTEMC_DISABLE_COPYRIGHT_MESSAGE=1
suite=${ARCH_TEST_DIR:-../riscv-arch-test-am}/riscv-test-suite
shopt -s nullglob
sources=("$suite"/rv64i_m/I/src/*.S)
if (( ${#sources[@]} == 0 )); then
    echo "Missing rv64i_m/I test sources in $suite" >&2
    exit 1
fi
mkdir -p build/arch64
for src in "${sources[@]}"; do
    name=${src##*/}
    bash tests/compile64.sh "build/arch64/${name%.S}" -I"$suite/env" tests/start64.S "$src"
done

for mode in npc64 cache64; do
    log=build/$mode/regression.log
    : > "$log"
    for src in "${sources[@]}"; do
        name=${src##*/}
        echo "$mode $name" >> "$log"
        build/$mode/Vcpu "build/arch64/${name%.S}.bin" --max 1500000 >> "$log" || {
            tail "$log"; exit 1;
        }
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
