#!/bin/bash

set -euo pipefail
set -f
cd -- "$(dirname -- "$0")"

if [[ $# == 1 && $1 == --advanced ]]; then
    OFFSET_WIDTH=2
    INDEX_WIDTH=5   # 32 BTB entries, direct mapped
    IMAGE=$(mktemp ./.branchsim-advanced.XXXXXXXX)
    trap 'rm -f -- "$IMAGE"' EXIT
    gcc branchsim.cpp -O2 -std=c++11 -DOFFSET_WIDTH=$OFFSET_WIDTH \
        -DINDEX_WIDTH=$INDEX_WIDTH -DSET_WIDTH=$INDEX_WIDTH -o "$IMAGE"
    "$IMAGE" --advanced
    exit 0
elif (( $# != 0 )); then
    echo "Usage: bash run_cache_sweep.sh [--advanced]" >&2
    exit 1
fi

mkdir -p logs bin results

# Each width can be a space-separated list. Keep the original BTB sweep by default.
OFFSET_WIDTH=${OFFSET_WIDTH:-2}
INDEX_WIDTH=${INDEX_WIDTH:-0 1 2 3 4 5 6 7 8}
WAY_WIDTH=${WAY_WIDTH:-0 1 2}
PHT_INDEX_WIDTH=${PHT_INDEX_WIDTH:-7}
GHR_WIDTH=${GHR_WIDTH:-4}
LHT_INDEX_WIDTH=${LHT_INDEX_WIDTH:-5}
LHR_WIDTH=${LHR_WIDTH:-2}

for WIDTH in $OFFSET_WIDTH $INDEX_WIDTH $WAY_WIDTH $PHT_INDEX_WIDTH $GHR_WIDTH $LHT_INDEX_WIDTH $LHR_WIDTH; do
    if [[ ! $WIDTH =~ ^(0|[1-9][0-9]?)$ ]]; then
        echo "Invalid width: $WIDTH" >&2
        exit 1
    fi
done

predictor_tasks() {
    for PHT in $PHT_INDEX_WIDTH; do
        for GHR in $GHR_WIDTH; do
            for LHT in $LHT_INDEX_WIDTH; do
                for LHR in $LHR_WIDTH; do
                    if (( GHR > PHT || LHR > PHT )); then continue; fi
                    NAME="o${OFFSET}_i${INDEX}_s${SET}"
                    if [[ "$PHT $GHR $LHT $LHR" != "7 4 5 2" ]]; then
                        NAME+="_p${PHT}_g${GHR}_l${LHT}_h${LHR}"
                    fi
                    echo "$OFFSET $INDEX $SET $PHT $GHR $LHT $LHR $NAME"
                done
            done
        done
    done
}

for OFFSET in $OFFSET_WIDTH; do
    for INDEX in $INDEX_WIDTH; do
        for WAY in $WAY_WIDTH; do
            if [ "$WAY" -le "$INDEX" ]; then
                SET=$((INDEX - WAY))
                predictor_tasks
            fi
        done
    done
done | sort -u > tasks.txt

if [ ! -s tasks.txt ]; then
    echo "No valid width combinations" >&2
    exit 1
fi

xargs -P "$(nproc)" -n 8 bash -c '
    NAME=$8
    make \
        OFFSET_WIDTH=$1 INDEX_WIDTH=$2 SET_WIDTH=$3 \
        PHT_INDEX_WIDTH=$4 GHR_WIDTH=$5 LHT_INDEX_WIDTH=$6 LHR_WIDTH=$7 \
        BATCH_MODE=1 \
        IMAGE=bin/branchsim_${NAME} \
        run > logs/${NAME}.log 2>&1 || {
            echo "Failed: see logs/${NAME}.log" >&2
            exit 1
        }
' _ < tasks.txt

echo
echo "================ ALL RESULTS ================"
PREDICTORS="always_nt always_t btfnt one_bit two_bit two_bit_same_pht gshare gselect local_history"
printf 'offset,index,set,branch_count,btb_hit_rate'
printf ',%s' $PREDICTORS
printf ',pht_index_width,ghr_width,lht_index_width,lhr_width,btb_bits'
for PREDICTOR in $PREDICTORS; do
    printf ',%s_mispredict,%s_bits' "$PREDICTOR" "$PREDICTOR"
done
echo
while read -r OFFSET INDEX SET PHT GHR LHT LHR NAME; do
    cat "results/${NAME}.csv"
done < tasks.txt
