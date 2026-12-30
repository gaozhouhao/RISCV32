#!/usr/bin/env bash
set -euo pipefail
: "${LIBERTY:?Set LIBERTY to the absolute path of NangateOpenCellLibrary_typical.lib}"
mkdir -p "build/$1"
python3 emit_divider.py "$1" > "build/$1/design.v"
cd "build/$1"
printf 'set_driving_cell BUF_X1\nset_load 5\n' > abc.constr
cat > map.ys <<END
read_verilog design.v
synth -top divider -flatten -noabc
dfflibmap -liberty $LIBERTY
abc -exe yosys-abc -script ../../../booth/prefix.abc -liberty $LIBERTY -constr abc.constr -D 1000
clean
stat -liberty $LIBERTY
write_verilog -simple-lhs -noattr -noexpr -nodec mapped.v
END
yosys -Q -s map.ys > synth.log 2>&1 || { tail -20 synth.log; exit 1; }
sta -no_init -exit ../../timing.tcl >sta.log 2>&1
if grep -E 'Error:|Warning:' sta.log; then exit 1; fi
grep -E 'Chip area' synth.log
grep 'slack' critical.rpt hold.rpt
