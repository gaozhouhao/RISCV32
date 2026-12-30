"""Read the STA and mapping reports, cross-check stage and overall slack."""
import csv
import re
import sys
from pathlib import Path


def slack(path):
    report = path.read_text()
    return float(re.search(r"([-\d.]+)\s+slack \(", report)[1])


def summarize(name):
    folder = Path("build", name)
    stages = name.count("-") + 1
    assert (folder / "check.log").read_text().startswith("PASS ")
    worst = slack(folder / "critical.rpt")
    periods = [1.0 - slack(folder / f"stage{i+1}.rpt") for i in range(stages)]
    assert abs(max(periods) - (1.0-worst)) < 0.00002, name
    synth = (folder / "synth.log").read_text()
    area = float(re.search(r"Chip area for module .*?:\s*([\d.]+)", synth)[1])
    dffs = int(re.search(r"^\s*DFF_X1\s+(\d+)\s*$", synth, re.M)[1])
    return [name, name[1], stages, dffs, f"{area:.3f}", f"{worst:.5f}",
            f"{1-worst:.5f}", f"{1000/(1-worst):.2f}",
            *[f"{p:.5f}" for p in periods], *([""]*(4-stages))]


with open("build/results.csv", "w", newline="") as f:
    out = csv.writer(f, lineterminator="\n")
    out.writerow(["case", "radix", "stages", "DFF", "area_um2", "slack_1GHz_ns",
                  "period_ns", "MHz", "S1_ns", "S2_ns", "S3_ns", "S4_ns"])
    for case in sys.argv[1:]:
        row = summarize(case)
        print(" ".join(map(str, row)))
        out.writerow(row)
