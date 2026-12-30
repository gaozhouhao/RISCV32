#!/usr/bin/env bash
set -euo pipefail
cd "$1"
yosys -q -p 'read_verilog mapped.v; write_json parsed.json'
python3 ../../check.py "$2" > check.log
cat check.log
sta -no_init -exit ../../timing.tcl > sta.log 2>&1
if grep -E 'Error:|Warning:' sta.log; then exit 1; fi
grep 'slack' critical.rpt stage*.rpt
