"""Verify confidence, changing loop lengths, overflow and port backpressure."""
import csv
import os
import subprocess
from pathlib import Path

os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
out = Path("build/loop")
out.mkdir(exist_ok=True, parents=True)
subprocess.run(["bash", "tests/compile64.sh", out/"test", "tests/loop64.S"], check=True)
nm = os.environ.get("CROSS_COMPILE", "riscv64-linux-gnu-")+"nm"
symbols = {line[2]: int(line[0], 16) for line in
           (s.split() for s in subprocess.check_output([nm, out/"test.elf"], text=True).splitlines())
           if len(line) == 3}
sim = ["build/rv64imsc", out/"test.bin", "--max", "100000", "--cache", "--lines", "2048"]


def run(name, *options):
    path = out/f"{name}.csv"
    raw = subprocess.check_output([*sim, *options, "--trace", path], text=True)
    assert raw.startswith("PASS "), raw
    stats = dict(t.split("=") for t in raw.split()[1:])
    commits, runs, current = [], [], []
    uses = exits = helped = hurt = stalls = suppressed = 0
    with path.open() as f:
        for row in csv.DictReader(f):
            if row["commit"] == "1":
                commits.append(tuple(row[k] for k in ("pc", "inst", "npc", "wen", "rd", "wdata")))
            assert int(row["bp_port_busy"]) == ("--bp-1rw" in options and row["br_resolve"] == "1")
            if int(row["bp_port_busy"]):
                assert not int(row["if_accept"])
            if int(row["bp_port_stall"]):
                assert int(row["bp_port_busy"]) and not int(row["bp_bubble"])
                stalls += 1
            if not int(row["br_resolve"]):
                continue
            pc = int(row["d_pc"])
            taken, pred, tage, used = [int(row[k]) for k in
                                       ("br_taken", "br_pred_taken", "br_tage_taken", "br_loop_used")]
            if used:
                assert int(row["br_btb_hit"])
                uses += 1
                exits += not taken
                helped += pred == taken and pred != tage
                hurt += pred != taken and pred != tage
            if pc == symbols["branch"]:
                current.append((used, pred))
                if not taken:
                    runs.append(current)
                    current = []
            if pc == symbols["tight_branch"] and int(row["br_btb_hit"]) and not used:
                suppressed += 1
    assert list(map(len, runs)) == [40]*6+[3]*5+[4098]+[3]*5
    assert [uses, exits, helped, hurt, stalls] == [int(stats[k]) for k in
        ("loop_uses", "loop_exits", "loop_help", "loop_hurt", "bp_port_stalls")]
    assert bool(stalls) == ("--bp-1rw" in options)
    if "--loop" in options:
        assert all(not any(u for u, _ in runs[i]) for i in (0,1,2,7,8,12,13,14))
        for i in (3,4,5,6,9,10,15,16):
            assert all(u for u, _ in runs[i]), (i, runs[i])
        assert runs[3] == [(1,1)]*39+[(1,0)]
        assert runs[6][-1] == (1,1)   # first early exit
        assert runs[11][2] == (1,0)  # first late exit
        assert not any(u for u, _ in runs[11][3:])
        assert suppressed > 32 and helped
    else:
        assert uses == 0
    print("PASS", name, "loop uses", uses, "exits", exits, "port stalls", stalls)
    return commits


ref = run("original")
for name, opts in [("fast", []), ("late", ["--bp-late"]), ("shared", ["--bp-late", "--bp-1rw"])]:
    assert run(name, "--tage", "4", "--loop", "64", *opts) == ref
for bad in [["--loop", "64"], ["--tage", "4", "--loop", "0"], ["--tage", "4", "--loop", "3"],
            ["--tage", "4", "--loop", "512"], ["--tournament", "1", "--bp-1rw"]]:
    assert subprocess.run([*sim, *bad], capture_output=True).returncode != 0
