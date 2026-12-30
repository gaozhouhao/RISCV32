#!/usr/bin/env bash
set -euo pipefail
: "${LIBERTY:?Set LIBERTY to an absolute path to NangateOpenCellLibrary_typical.lib}"
top=booth
script="-script ../../prefix.abc"
if [[ $1 == balance ]]; then
    name=bal-$2
    if [[ $2 == a* ]]; then top=adder; fi
    mkdir -p "build/$name"
    python3 balance/design.py "$2" > "build/$name/design.v"
else
    radix=$1
    shift
    name=r$radix
    flags=()
    if [[ ${PREFIX:-1} == 1 ]]; then
        name=k$radix
        flags+=(--prefix)
    else
        script=
    fi
    for cut in "$@"; do name+=-$cut; done
    mkdir -p "build/$name"
    python3 generate.py "${flags[@]}" "$radix" "$@" > "build/$name/design.v"
fi
cd "build/$name"
printf 'set_driving_cell BUF_X1\nset_load 5\n' > abc.constr
cat > map.ys <<END
read_verilog design.v
synth -top $top -flatten -noabc
dfflibmap -liberty $LIBERTY
abc -exe yosys-abc $script -liberty $LIBERTY -constr abc.constr -D 1000
clean
stat -liberty $LIBERTY
write_verilog -simple-lhs -noattr -noexpr -nodec mapped.v
END
yosys -Q -s map.ys > synth.log 2>&1 || { tail -20 synth.log; exit 1; }
grep -E 'Chip area|ABC: WireLoad|DFF_X1$' synth.log | tail -4
