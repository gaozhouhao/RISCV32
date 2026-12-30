#!/usr/bin/env bash
set -euo pipefail
export SYSTEMC_DISABLE_COPYRIGHT_MESSAGE=1
dir=build/im
mkdir -p "$dir"
bash tests/compile64.sh "$dir/pipeline" -march=rv64im_zicsr_zifencei tests/m_pipeline.S
"${CROSS_COMPILE:-riscv64-linux-gnu-}nm" -n "$dir/pipeline.elf" > "$dir/pipeline.sym"
build/rv64imsc "$dir/pipeline.bin" --max 5000 --trace "$dir/direct.csv"
build/rv64imsc "$dir/pipeline.bin" --cache --latency 8 --split-store --max 5000 --trace "$dir/cache.csv"
python3 tests/check_muldiv.py "$dir"

for name in throughput flow64 wide64 fault64; do
    bash tests/compile64.sh "$dir/$name" -march=rv64im_zicsr_zifencei "tests/$name.S"
done
run_trace() {
    local image=$1 trace=$2
    shift 2
    build/rv64imsc "$dir/$image.bin" --max 12000 --trace "$dir/$trace.csv" "$@"
}
run_trace throughput warm --cache
run_trace throughput uncached
run_trace flow64 patch --cache --latency 8 --split-store --lines 16
run_trace flow64 patch-direct
run_trace wide64 wide --cache --latency 8 --split-store
run_trace fault64 fault --cache --latency 4 --lines 1
python3 tests/transactions64.py "$dir/wide.csv"
python3 tests/check_flow.py "$dir"
