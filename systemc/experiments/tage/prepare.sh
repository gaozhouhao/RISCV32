#!/usr/bin/env bash
set -euo pipefail
# Share the existing L1D cache, without pulling in CACTI.
rev=e6d1da77a540ea5a06ab35155dd2dccda34c57bf
base=https://raw.githubusercontent.com/The-OpenROAD-Project/OpenROAD-flow-scripts/$rev/flow/platforms/nangate45/lib
mkdir -p ../l1d/build/vendor/ram
cd ../l1d/build/vendor
{
    grep -E '  (orfs.lib|ram/fakeram45_(32x32|128x32|256x32|512x64).lib)$' ../../vendor.sha256
    echo '8d1b523a1deb90f7790aac4aae3b62a75bd0f3f2fcb3a1ef1fcf70830f76a4a2  ram/fakeram45_64x64.lib'
} | while read -r hash file; do
    name=${file#ram/}
    if [[ $name == orfs.lib ]]; then name=NangateOpenCellLibrary_typical.lib; fi
    if [[ ! -f $file ]]; then
        curl --retry 3 -fsSL "$base/$name" -o "$file.part"
        printf '%s  %s\n' "$hash" "$file.part" | sha256sum -c -
        mv "$file.part" "$file"
    fi
    printf '%s  %s\n' "$hash" "$file" | sha256sum -c -
done
