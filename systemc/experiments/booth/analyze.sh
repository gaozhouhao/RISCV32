#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")" && pwd)
cd "$1"
yosys -q -p 'read_verilog mapped.v; write_json parsed.json'
python3 "$root/check.py" "$2" > check.log
cat check.log
if grep -q '^module adder(' mapped.v; then export ADDER_ONLY=1; else unset ADDER_ONLY; fi
sta -no_init -exit "$root/timing.tcl" > sta.log 2>&1
if grep -E 'Error:|Warning:' sta.log; then exit 1; fi
grep 'slack' critical.rpt stage*.rpt
