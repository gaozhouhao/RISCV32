#!/usr/bin/env bash
# Download only the public cross compiler, C library and optional upstream test.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build/workloads
cd build/workloads
get_package() {
    local path=$1 hash=$2 name
    name=$(basename "$path")
    if [[ ! -f $name ]]; then
        curl -fsSL --retry 2 "https://deb.debian.org/debian/pool/main/$path" -o "$name.part"
        echo "$hash  $name.part" | sha256sum -c -
        mv "$name.part" "$name"
    fi
    echo "$hash  $name" | sha256sum -c -
}
if [[ ! -f rv/.ready ]]; then
    get_package b/binutils-riscv64-unknown-elf/binutils-riscv64-unknown-elf_2.44-3+7+b1_amd64.deb \
        5e2d6b9fd803b475be267917ce543e79d3894026132aba91488736e6b17144a3
    get_package g/gcc-riscv64-unknown-elf/gcc-riscv64-unknown-elf_14.2.0+19_amd64.deb \
        c5637d336d9bb18dcba60c6cdee40a61a55eb45f7a5637bce00ecdc47b8295dc
    get_package p/picolibc/picolibc-riscv64-unknown-elf_1.8.10-2_all.deb \
        256055dfbb75f76a80e140b283f599ca7c71e63955df9636b04fd9742fb89f84
    for pkg in binutils-riscv64-unknown-elf_2.44-3+7+b1_amd64.deb gcc-riscv64-unknown-elf_14.2.0+19_amd64.deb picolibc-riscv64-unknown-elf_1.8.10-2_all.deb; do
        dpkg-deb -x "$pkg" rv
    done
    touch rv/.ready
fi
if [[ ${1:-} == bzip2 && ! -f bzip2-1.0.8/bzlib.c ]]; then
    get_package b/bzip2/bzip2_1.0.8.orig.tar.gz ab5a03176ee106d3f0fa90e381da478ddae405918153cca248e682cd0c4a2269
    tar -xzf bzip2_1.0.8.orig.tar.gz
fi
