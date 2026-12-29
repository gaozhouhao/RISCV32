#!/usr/bin/env bash
set -euo pipefail
export SYSTEMC_DISABLE_COPYRIGHT_MESSAGE=1
dir=build/tests64
mkdir -p "$dir"
for name in wide64 fault64 fence counter pipeline; do
    bash tests/compile64.sh "$dir/$name" "tests/$name.S"
done
bash tests/compile64.sh "$dir/pipeline-cache" -DCACHE tests/pipeline.S
bash tests/compile64.sh "$dir/loop64" -O2 tests/start64.S tests/loop64.c

for name in wide64 fault64 fence counter pipeline loop64; do
    echo "Testing $name"
    image="$dir/$name.bin"
    build/rv64sc "$image" --max 20000
    build/npc64/Vcpu "$image" --max 20000
    if [[ $name == pipeline ]]; then image="$dir/pipeline-cache.bin"; fi
    build/cache64/Vcpu "$image" --max 20000
    trace=()
    if [[ $name == wide64 ]]; then trace=(--trace "$dir/wide64.csv"); fi
    build/cache64/Vcpu "$image" --latency 8 --split-store --max 20000 "${trace[@]}"
done
python3 tests/transactions64.py "$dir/wide64.csv"
