"""Rebuild Nangate45 gate-level ALU/ROB variants, check them, and measure timing."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
import csv
import hashlib
import os
import subprocess
import sys

from measure import measure
from verify import verify

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
BOOTH = ROOT.parent / "booth"
NPC = ROOT.parents[2] / "npc/vsrc"
NANGATE_SHA = "8d540a4d4cf6d09d27c87ad067857a9c0c2eeb023ab7a56e058cd3113db4e9b1"


def run(dest, name, *cmd):
    log = dest / (name + ".log")
    with log.open("w") as f:
        p = subprocess.run(cmd, cwd=dest, stdout=f, stderr=subprocess.STDOUT)
    if p.returncode or "Error:" in log.read_text():
        raise RuntimeError(f"See {log}\n{log.read_text()[-1000:]}")


def rtl_args(case, dest):
    dest.mkdir(exist_ok=True, parents=True)
    variant, stages = case.split("-")
    defines = ["-DNPC_RV64"]
    if stages == "2":
        defines.append("-DPIPE")
    files = [NPC / "ALU.sv", ROOT / "wb.sv"]
    if variant == "split":
        defines.append("-DSPLIT")
        files.append(ROOT / "split.sv")
    elif variant != "rtl":
        # The adder generator redirects stdout. Isolate it from parallel builds.
        run(dest, "generate", sys.executable, "-B", ROOT / "fast.py", variant)
        defines.append("-DPREFIX")
        files.append(dest / "fast.v")
    return [*defines, "-I" + str(NPC), *map(str, files)]


@lru_cache(None)
def nangate_lib():
    lib = Path(os.environ["LIBERTY"]).resolve()
    if hashlib.sha256(lib.read_bytes()).hexdigest() != NANGATE_SHA:
        raise ValueError("Expected the Nangate45 typical library used in the Booth experiment")
    return lib


def synth(case):
    lib = nangate_lib()
    dest = BUILD / case
    args = rtl_args(case, dest)
    (dest / "abc.constr").write_text("set_driving_cell BUF_X1\nset_load 5\n")
    (dest / "map.ys").write_text(f"""read_verilog -sv {' '.join(args)}
synth -top wb -flatten -noabc
dfflibmap -liberty {lib}
abc -exe yosys-abc -script {BOOTH}/prefix.abc -liberty {lib} -constr abc.constr -D 1000
clean
write_json mapped.json
""")
    run(dest, "synth", "yosys", "-Q", "-s", "map.ys")
    print(case, "mapped", flush=True)
    return dest, args


CASES = [f"{v}-{n}" for v in ("rtl", "hc", "ks", "split") for n in (1, 2)]


def experiment(case):
    lib = nangate_lib()
    dest, args = synth(case)
    if case.startswith("rtl-"):
        measure(dest, lib, run, raw=True)
    row = measure(dest, lib, run)
    print(case, row["period_ps"], "ps", flush=True)
    verify(dest, args, run)
    return row


def save(rows):
    with (ROOT / "results.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    lib = nangate_lib()
    selected = sys.argv[1:] or CASES
    if not set(selected) <= set(CASES) or len(selected) != len(set(selected)):
        raise SystemExit("Choose distinct cases from " + ", ".join(CASES))
    BUILD.mkdir(exist_ok=True)
    run(BUILD, "cells", "yosys", "-Q", "-p",
        f"read_liberty -ignore_miss_func {lib}; write_verilog -noattr cells.v")
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(experiment, selected))
    if selected == CASES:
        save(rows)
