"""Collect timing checks available for this typ-only, pre-layout experiment."""
import csv
import json
import re
import sys
from pathlib import Path


def entry(path, pattern):
    match = re.search(pattern, path.read_text())
    if not match:
        raise ValueError(f"Missing {pattern} in {path}")
    return float(match[1])


def row(case):
    base = Path("build") / case
    checks = json.loads((base/"check.json").read_text())
    area = entry(base/"synth.log", r"Chip area for module [^:]+:\s*([\d.]+)")
    dffs = int(entry(base/"synth.log", r"\n\s*DFF_X1\s+(\d+)\s*\n"))
    if dffs != checks["dffs"] or (base/"drv.rpt").read_text().strip():
        raise ValueError(f"{case}: DFF count mismatch or slew violation")
    setup, hold, overall = [
        1000 * entry(base/(name+".rpt"), r"([-\d.]+)\s+slack \(")
        for name in ("critical", "hold", "overall")]
    timing = "PASS" if min(setup, hold, overall) >= 0 else "FAIL"
    return [case, timing, f"{1000-setup:.2f}", f"{setup:.2f}", f"{overall:.2f}",
            f"{hold:.2f}", f"{area:.3f}", dffs, checks["rv64"][0], checks["rv64"][1],
            checks["rv64"][-1], checks["word"][1], checks["word"][-1],
            checks["example"], checks["lanes"]]


with Path("build/results.csv").open("w", newline="") as f:
    out = csv.writer(f, lineterminator="\n")
    out.writerow(["case", "timing_1GHz", "reg_period_ps", "reg_setup_slack_ps",
                  "overall_setup_slack_ps", "reg_hold_slack_ps", "area_um2", "dff_x1",
                  "fast_cycles", "rv64_normal_min", "rv64_normal_max", "w_normal_min",
                  "w_normal_max", "cycles_100_div_7", "request_pairs"])
    for case in sys.argv[1:]:
        data = row(case)
        print(*data)
        out.writerow(data)

with Path("build/results.csv").open() as f:
    records = list(csv.DictReader(f))
html = Path("view.html.in").read_text().replace("__DATA__", json.dumps(records))
Path("build/divider.html").write_text(html)
