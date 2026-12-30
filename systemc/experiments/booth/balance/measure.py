"""Use OpenSTA to compare launch/capture costs and post-map drive changes."""
import csv
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent / "build"


def probe(work):
    result = subprocess.run(["sta", "-no_init", "-exit", str(HERE / "dff.tcl")],
                            cwd=work, text=True, stderr=subprocess.STDOUT, stdout=subprocess.PIPE)
    (work / "sta.log").write_text(result.stdout)
    if result.returncode or re.search(r"Error:|Warning:", result.stdout):
        raise RuntimeError(result.stdout)


def entry(report, regex):
    return float(re.search(regex, report.read_text())[1])


def characterize():
    lib = Path(os.environ["LIBERTY"]).read_text()
    with (BUILD / "dff.csv").open("w", newline="") as f:
        table = csv.writer(f, lineterminator="\n")
        table.writerow(["cell", "area_um2", "ck_fF", "load_fF", "cq_ps", "setup_ps",
                        "hold_ps", "cq_plus_setup_ps"])
        for name in ("DFF_X1", "DFF_X2"):
            cell = lib.split(f"cell ({name}) {{", 1)[1].split("\n  cell (", 1)[0]
            area = float(re.search(r"\barea\s*:\s*([.0-9]+)", cell)[1])
            ck = float(re.search(r"pin \(CK\).*?\bcapacitance\s*:\s*([.0-9]+)", cell, re.S)[1])
            work = BUILD / name
            work.mkdir(exist_ok=True, parents=True)
            (work / "cell.v").write_text(f"""module ff(input clk, input d, output q);
wire qb;
{name} dut(.CK(clk), .D(d), .Q(q), .QN(qb));
endmodule
""")
            probe(work)
            setup = -1000 * entry(work/"setup.rpt", r"([-\d.]+)\s+[\d.-]+\s+library setup time")
            hold = 1000 * entry(work/"hold.rpt", r"([-\d.]+)\s+[\d.-]+\s+library hold time")
            for path in sorted(work.glob("q*.rpt"), key=lambda p: int(p.stem[1:])):
                load = int(path.stem[1:])
                cq = 1000 * entry(path, r"([\d.]+)\s+[\d.]+\s+[v^] dut/Q ")
                assert abs(entry(path, r"\d+\s+([\d.]+)\s+q \(net\)") - load) < 0.001
                table.writerow([name, area, ck, load, *[f"{v:.3f}" for v in
                                (cq, setup, hold, cq+setup)]])


def x2(case):
    # Same combinational netlist, clocks and placement of pipeline boundaries.
    base = BUILD / ("bal-" + case)
    work = base / "X2"
    work.mkdir(exist_ok=True)
    netlist, n = re.subn(r"\bDFF_X1\b", "DFF_X2", (base/"mapped.v").read_text())
    assert n == int(entry(base/"synth.log", r"\n\s*DFF_X1\s+(\d+)\s*\n"))
    (work / "mapped.v").write_text(netlist)
    latency = "1" if case.startswith("a") else "3"
    subprocess.run(["bash", str(HERE.parent/"analyze.sh"), str(work), latency], check=True)


if __name__ == "__main__":
    if sys.argv[1] == "dff":
        characterize()
    else:
        x2(sys.argv[1])
