#!/usr/bin/env bash
set -euo pipefail
python3 ../../buffer.py "$@"
yosys -Q -p "read_json physical.json; stat -liberty $LIBERTY; write_verilog -noattr -noexpr -nodec -simple-lhs gates.v; design -reset; read_json launch.json; write_verilog -noattr -noexpr -nodec -simple-lhs timed.v" > area.log 2>&1 || { tail area.log; exit 1; }
sta -no_init -exit ../../timing.tcl >sta.log 2>&1
grep -E 'Error:' sta.log && exit 1
grep 'Chip area' area.log
grep -H 'slack (' {s1,s2,hold,from_tag,from_data,inputs}.rpt
