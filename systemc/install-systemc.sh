#!/usr/bin/env bash
# Optional user-local installation for Debian 13 amd64. No root or global changes.
set -euo pipefail
cd "$(dirname "$0")"
[[ $(dpkg --print-architecture) == amd64 ]] || { echo "Requires amd64" >&2; exit 1; }
mkdir -p build/deps
cd build/deps
# Checksums from Debian's signed trixie/main Packages index.
while read -r sha name; do
    file="${name}_3.0.1-1_amd64.deb"
    if ! echo "$sha  $file" | sha256sum --status -c - 2>/dev/null; then
        curl --fail --silent --show-error --retry 2 --max-time 60 \
            "https://deb.debian.org/debian/pool/main/s/systemc/$file" -o "$file"
    fi
    echo "$sha  $file" | sha256sum -c -
    dpkg-deb -x "$file" .
done <<'PACKAGES'
dab2579a6c19da16b92c6894c8207774a1acca7e56b36e17bbbd1f0ebdf0ec79 libsystemc
d58571cd133b9cdfbbedd7b323e7898a28fddea7169789c7a1665d0757679c0f libsystemc-dev
PACKAGES
