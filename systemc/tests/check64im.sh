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
