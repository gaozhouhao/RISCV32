#!/usr/bin/env bash
set -euo pipefail
orfs=e6d1da77a540ea5a06ab35155dd2dccda34c57bf
cacti=1ffd8dfb10303d306ecd8d215320aea07651e878
base=https://raw.githubusercontent.com/The-OpenROAD-Project/OpenROAD-flow-scripts/$orfs/flow/platforms/nangate45/lib
mkdir -p build/vendor/ram
cd build/vendor
while read -r hash file; do
    case "$file" in
        orfs.lib) url=$base/NangateOpenCellLibrary_typical.lib ;;
        ram/*) url=$base/${file#ram/} ;;
        pinned.tar.gz) url=https://codeload.github.com/HewlettPackard/cacti/tar.gz/$cacti ;;
        *) exit 1 ;;
    esac
    if [[ ! -f "$file" ]] || ! printf '%s  %s\n' "$hash" "$file" | sha256sum -c --status; then
        curl --retry 3 -fsSL "$url" -o "$file.part"
        printf '%s  %s\n' "$hash" "$file.part" | sha256sum -c -
        mv "$file.part" "$file"
    fi
done < ../../vendor.sha256
sha256sum -c ../../vendor.sha256
if [[ ! -f "cacti-$cacti/makefile" ]]; then
    tar -xzf pinned.tar.gz
fi
