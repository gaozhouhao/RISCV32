"""Collect post-buffer counts, areas, constrained paths and test outcomes."""
from collections import Counter
from pathlib import Path
import csv
import json
import re

root = Path("build")


def number(pattern, path):
    match = re.search(pattern, path.read_text())
    if not match:
        raise ValueError(f"Missing {pattern} in {path}")
    return float(match.group(1))


def summarize(kib, ways, variant=""):
    case = f"{kib}k{ways}{variant}"
    base = root/case
    log = (base/"sta.log").read_text().splitlines()
    constants = set((base/"constant.txt").read_text().splitlines())
    assert [s for s in log if s.startswith(("Warning:", "Error:"))] == [
        f"Warning: There are {len(constants)} unconstrained endpoints."], case
    assert {s.strip() for s in log if s.startswith("  ")} == constants, case
    netlist = json.loads((base/"physical.json").read_text())
    cells = netlist["modules"]["l1hit"]["cells"]
    counts = Counter(c["type"] for c in cells.values())
    ram = {k: n for k, n in counts.items() if k.startswith("fakeram45_")}
    sets = kib*16//ways
    tag = {32: "32x32", 64: "64x25", 128: "128x32", 256: "256x32", 512: "256x32"}[sets]
    data = "256x32" if sets == 32 else "512x64"
    assert ram == {"fakeram45_" + tag: (ways+1)*max(1,sets//256),
                   "fakeram45_" + data: kib//(1 if sets == 32 else 4)}, case
    logic = number(r"Chip area for module .*?:\s*([\d.]+)", base/"area.log")
    unknown = re.findall(r"Area for cell type \\(\w+) is unknown!", (base/"area.log").read_text())
    assert set(unknown) == set(ram), case
    area = 0
    min_period = 0
    for name, count in ram.items():
        lib = root/f"vendor/ram/{name}.lib"
        area += count*number(r"\barea\s*:\s*([\d.]+)", lib)
        min_period = max(min_period, number(r"\bmin_period\s*:\s*([\d.]+)", lib))

    def slack(name):
        return round(1000 * number(r"(-?[\d.]+)\s+slack \(", base/f"{name}.rpt"), 2)

    def violations(prefix):
        return (base/f"{prefix}drv.rpt").read_text().count("VIOLATED")

    row = dict(kib=kib, ways=ways, variant=variant.lstrip("_") or "final", sets=sets,
               tag_and_dirty=f"{ram['fakeram45_'+tag]}*{tag}",
               data=f"{ram['fakeram45_'+data]}*{data}",
               flops=sum(n for k,n in counts.items() if k.startswith("DFF")),
               logic_um2=round(logic, 3), sram_um2=round(area, 3),
               total_mm2=round((area+logic)/1e6, 8), sram_min_period_ps=round(min_period*1000),
               constant_pins=len(constants))
    stages = ("inputs", "s1", "s2")
    for stage in stages:
        row[stage+"_ps"] = round(1000-slack(stage), 2)
    assert slack("critical") == min(slack(s) for s in stages), case
    row.update(setup_slack_ps=slack("critical"), hold_slack_ps=slack("hold"),
               input_hold_slack_ps=slack("input_hold"), slew_or_period_violations=violations(""))
    for cap in (10, 20):
        prefix = f"stress{cap}_"
        row[prefix+"slack_ps"] = min(slack(prefix+s) for s in stages)
        row[prefix+"slew_violations"] = violations(prefix)
    if not variant:
        assert min(slack("critical"), slack("hold"), slack("input_hold")) >= 0, case
        assert not violations("") and min_period <= 1, case
        results = [(base/f"{mode}.log").read_text().splitlines()[0] for mode in ("rtl", "gate")]
        assert results[0] == results[1], case
        row["rtl_and_gate_cycles"] = int(re.fullmatch(r"PASS (\d+) cycles, latency=2", results[0])[1])
    return row


def save(name, rows):
    with open(root/name, "w", newline="") as file:
        writer = csv.DictWriter(file, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    save("results.csv", [summarize(k,w) for k in (16,32,64) for w in (2,4,8)])
    tuning = [summarize(32,8,v) for v in ("_raw", "_buf", "_decode", "")]
    tuning[-1].pop("rtl_and_gate_cycles")
    save("tuning.csv", tuning)
