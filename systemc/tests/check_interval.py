"""Cross-check the optional interval observer against the normal cycle trace."""
import csv
import os
from pathlib import Path
import subprocess

os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
out = Path("build/interval")
out.mkdir(parents=True, exist_ok=True)
subprocess.run(["bash", "tests/compile64.sh", out/"test", "-march=rv64im_zicsr_zifencei",
                "tests/interval64.S"], check=True)
cmd = ["build/rv64imsc", out/"test.bin", "--cache", "--lines", "2048", "--dcache",
       "--memory", "dram", "--max", "5000"]
plain = subprocess.check_output([*cmd, "--trace", out/"plain.csv"], text=True)
measured = subprocess.check_output([*cmd, "--roi", "--trace", out/"roi.csv"], text=True)
assert measured.endswith(plain) and measured.startswith("ROI ")
assert (out/"plain.csv").read_bytes() == (out/"roi.csv").read_bytes()
counts = {k: int(v) for k, v in (p.split("=") for p in measured.splitlines()[0].split()[1:])}
with (out/"roi.csv").open() as f:
    rows = [{k: int(v) for k, v in r.items()} for r in csv.DictReader(f)]
start, end = [i for i, r in enumerate(rows) if r["commit"] and r["inst"] in (0x6a102013, 0x6a202013)]
rows = rows[start+1:end]
assert counts["cycles"] == len(rows)
assert counts["issue"] == sum(r["d_valid"] and r["d_ready"] for r in rows)
assert counts["retired"] == sum(r["commit"] for r in rows)
for stat, key in (("raw", "raw_stall"), ("full_stalls", "full_stall"), ("dc_hits", "dc_hit"),
                  ("dc_misses", "dc_miss"), ("multiplies", "mul_issue"), ("divides", "div_issue")):
    assert counts[stat] == sum(r[key] for r in rows)
assert counts["dc_lookup"] == 80 and counts["dc_extra"] > 0
assert counts["dc_busy"] == sum(r["lsu_state"] >= 6 for r in rows)
assert counts["refill"] == sum(not r["d_valid"] and r["cache_state"] in (3, 4) for r in rows)
assert counts["load_raw"] and counts["md_raw"] and counts["branch_recovery"]
assert counts["queue_mem"] + counts["queue_ex"] == counts["full_stalls"]
assert counts["branches"] == counts["loads"] == counts["stores"] == 5
# A missing end marker must not produce a partial result.
(out/"bad.bin").write_bytes((out/"test.bin").read_bytes().replace(
    (0x6a202013).to_bytes(4, "little"), (0x13).to_bytes(4, "little")))
bad = subprocess.run([cmd[0], out/"bad.bin", *cmd[2:], "--roi"], capture_output=True)
assert bad.returncode == 4 and b"no complete" in bad.stderr
print("PASS interval boundaries, unchanged execution, issue and LSU accounting")
