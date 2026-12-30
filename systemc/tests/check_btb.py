"""Exercise aliasing, tag/next-PC accounting, jumps and FENCE.I in RV64IM."""
import csv
import os
from pathlib import Path
import subprocess

out = Path("build/btb")
out.mkdir(exist_ok=True, parents=True)
os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
subprocess.run(["bash", "tests/compile64.sh", out/"alias", "tests/btb64.S"], check=True)


def run(entries):
    trace = out/f"{entries}.csv"
    args = ["build/rv64imsc", out/"alias.bin", "--cache", "--lines", "2048", "--latency", "5",
            "--trace", trace, "--max", "5000", "--roi"]
    if entries is not None:
        args.extend(["--bp", str(entries)])
    roi, end = subprocess.check_output(args, text=True).strip().splitlines()
    assert roi.startswith("ROI ") and end.startswith("PASS ")
    def stats(line):
        return {k: int(v) for k, v in (i.split("=") for i in line.split()[1:]) if k != "IPC"}
    full = stats(end)
    with trace.open() as f:
        rows = [{k: int(v) for k,v in r.items()} for r in csv.DictReader(f)]
    branches = [r for r in rows if r["br_resolve"]]
    assert len(branches) == full["branches"] == 30
    assert sum(r["br_btb_hit"] for r in branches) == full["btb_hits"]
    assert sum(r["br_mispred"] for r in branches) == full["mispred"]
    assert sum(r["br_mispred"] and r["br_btb_hit"] for r in branches) == full["btb_hit_mispred"]
    assert full["jumps"] == 8 and full["jal"] == full["returns"] == 4
    assert all(r["d_ready"] and r["d_valid"] and r["br_mispred"] == r["redirect"] for r in branches)
    enabled = int(entries != 0)
    assert [r["br_btb_hit"] for r in branches[-4:]] == [0, enabled, enabled, 0]
    assert [r["br_mispred"] for r in branches[-4:]] == [1, enabled, 0, 1]
    assert branches[1]["d_pc"] - branches[0]["d_pc"] == 1024
    counts = stats(roi)
    assert counts["branches"] == 26
    if entries in (0, 32, 128, 256):
        assert (counts["btb_hits"], counts["mispred"], counts["btb_hit_mispred"]) == (0, 25, 0)
    else:
        assert (counts["btb_hits"], counts["mispred"], counts["btb_hit_mispred"]) == (24, 3, 1)
    commits = [tuple(r[k] for k in ("pc","inst","npc","wen","rd","wdata")) for r in rows if r["commit"]]
    return commits, trace.read_bytes()


reference, _ = run(0)
for size in (32, 128, 256, 512, 1024, 2048):
    assert run(size)[0] == reference
assert run(None)[1] == (out/"512.csv").read_bytes()
print("PASS BTB capacity, disabled mode, tag counters, returns, FENCE.I and identical commits")
