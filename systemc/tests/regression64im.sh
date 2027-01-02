#!/usr/bin/env bash
set -euo pipefail
export SYSTEMC_DISABLE_COPYRIGHT_MESSAGE=1
suite=${ARCH_TEST_DIR:-../riscv-arch-test-am}/riscv-test-suite
dir=build/arch64im
mkdir -p "$dir"
for op in mul mulh mulhsu mulhu mulw div divu rem remu divw divuw remw remuw; do
    src="$suite/rv64i_m/M/src/$op-01.S"
    bash tests/compile64.sh "$dir/$op" -march=rv64im_zicsr_zifencei -I"$suite/env" tests/start64.S "$src"
    expected=$(grep -c "^TEST_RR_OP($op," "$src")
    for mode in direct cache ysyx-dram dcache l1d gshare tage tournament loop banks rob wb1 wb2 wb3 commit; do
        flags=()
        if [[ $mode == cache ]]; then flags=(--cache --latency 8 --split-store); fi
        if [[ $mode == ysyx-dram ]]; then flags=(--ysyx-icache --memory dram --split-store); fi
        if [[ $mode == dcache ]]; then flags=(--cache --lines 2048 --dcache --memory dram); fi
        if [[ $mode == l1d ]]; then flags=(--cache --lines 2048 --l1d --memory dram); fi
        if [[ $mode == gshare ]]; then flags=(--cache --lines 2048 --l1d --memory dram --gshare); fi
        if [[ $mode == tage || $mode == tournament ]]; then
            flags=(--cache --lines 2048 --l1d --memory dram "--$mode" 4 --bp-late)
        fi
        if [[ $mode == loop ]]; then
            flags=(--cache --lines 2048 --l1d --memory dram --tage 4 --bp-late --loop 64 --bp-1rw)
        fi
        if [[ $mode == banks ]]; then
            flags=(--cache --lines 2048 --l1d --memory dram --tage 4 --bp-late --bp-banks 2 --bp-wbuf 2)
        fi
        if [[ $mode == rob || $mode == wb* || $mode == commit ]]; then
            flags=(--cache --lines 2048 --l1d --memory dram --tage 4 --bp-late
                   --bp-banks 2 --bp-wbuf 2 --bp-xor-banks)
            if [[ $mode == rob ]]; then
                flags+=(--shadow-rob)
            elif [[ $mode == commit ]]; then
                flags+=(--rob-commit)
            else
                flags+=(--rob-wb "${mode#wb}")
            fi
        fi
        log="$dir/$op-$mode.log"
        build/rv64imsc "$dir/$op.bin" --max 1500000 "${flags[@]}" > "$log" || {
            cat "$log"; exit 1;
        }
        # A test compiled with its cases disabled could still reach good_trap.
        awk -v n="$expected" -v op="$op" -v mode="$mode" '
            /^PASS / {
                for (i=2; i<=NF; i++) {
                    split($i, kv, "=")
                    fields[kv[1]]=kv[2]
                }
                seen=fields["mul"]+fields["div_rem"]
            }
            END {
                if (!n || seen != n) exit 1
                print "PASS",mode,op,seen
            }' "$log"
    done
done
