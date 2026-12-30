#!/usr/bin/env bash
set -euo pipefail
: "${LIBERTY:?set the Nangate45 liberty path}"
printf 'set_driving_cell BUF_X1\nset_load 5\n' > abc.constr
cat > map.ys <<END
read_verilog -DSYNTHESIS ${FLAGS:--DPREDECODE} rams.v hit.v
synth -top l1hit -flatten -noabc
dfflibmap -liberty $LIBERTY
abc -exe yosys-abc ${ABC_FLAGS:-} -liberty $LIBERTY -constr abc.constr -D 1000
clean
stat -liberty $LIBERTY
write_verilog -noattr -noexpr -nodec -simple-lhs mapped.v
write_json mapped.json
END
yosys -Q -s map.ys > synth.log 2>&1 || { tail -20 synth.log; exit 1; }
