"""Run the same per-cycle test on RTL and on the mapped standard cells."""
import os
from pathlib import Path

from vectors import vectors


def verify(dest, args, run):
    root = Path(__file__).resolve().parent
    if not dest.name.startswith("rtl-"):
        options = "-seq 2 -prove-skip 1" if dest.name == "split-2" else ""
        run(dest, "equivalence", "yosys", "-Q", "-p",
            f"read_verilog -sv {' '.join(args)} {root}/equivalence.sv; "
            f"prep -top equivalence -flatten; sat -verify {options} -prove mismatch 0")
    checks = vectors(dest, int(dest.name[-1]))
    options = ["-B", os.environ["IVL_DIR"]] if os.environ.get("IVL_DIR") else []
    run(dest, "rtl-compile", "iverilog", *options, "-g2012", "-s", "tb",
        "-o", "rtl.vvp", *args, root / "tb.sv")
    run(dest, "rtl", "vvp", "rtl.vvp")
    run(dest, "gate-compile", "verilator", "--binary", "--timing", "-j", "1",
        "-MAKEFLAGS", "OPT_FAST=-O0 OPT_SLOW=-O0", "--top-module", "tb",
        "../cells.v", "gates.v", root / "tb.sv")
    run(dest, "gate", "obj_dir/Vtb")
    for name in ("rtl", "gate"):
        if f"PASS {checks} checks" not in (dest / (name + ".log")).read_text():
            raise ValueError(f"See {dest}/{name}.log")
    print(dest.name, "RTL and gates:", checks, "checks passed", flush=True)
