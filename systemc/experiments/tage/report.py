"""Count mapped cells and SRAM area, and check constrained timing endpoints."""
import csv
import json
import re
from pathlib import Path
from sweep import ROOT, VENDOR, cases, directory


def collect(case):
    k, late, loop, opt = case
    dest = directory(case)
    def read(file):
        return (dest/file).read_text()
    def slack(name):
        return round(1000*float(re.search(r'(-?\d+\.\d+)\s+slack', read(name+'.rpt'))[1]), 2)
    for stage in ("rtl", "gate"):
        assert 'PASS 2048 clocks' in read(stage+'.log'), dest
    design = json.loads(read("sized.json"))["modules"]["predict_path"]
    rams = {name: c for name,c in design['cells'].items() if c["type"].startswith("fakeram")}
    assert len(rams) == 6+loop
    # Confirm that the only untimed endpoints are constant SRAM controls
    # and the always-enabled output of the single-cycle variant.
    pins = set()
    for name, cell in rams.items():
        for port in ("ce_in","we_in","wd_in","w_mask_in"):
            wires = cell["connections"][port]
            assert all(w in ("0","1") for w in wires)
            for j in range(len(wires)):
                pins.add(f"{name}/{port}"+(f"[{j}]" if len(wires)>1 else ""))
    if not late:
        assert design["ports"]["valid"]["bits"] == ["1"]
        pins.add("valid")
    warning = re.search(r"Warning: There are (\d+) unconstrained endpoints.\n(.*)", read("sta.log"), re.S)
    assert warning and int(warning[1]) == len(pins) and set(warning[2].split()) == pins, dest
    def area(c):
        lib = (VENDOR/'ram'/(c["type"]+".lib")).read_text()
        return float(re.search(r'\barea\s*:\s*([\d.]+)', lib)[1])
    macros = sum(area(c) for c in rams.values())
    logic = float(re.search(r'Chip area for module .*: ([\d.]+)', read('area.log'))[1])
    return dict(kib=k, stages=late+1, loop_entries=loop*64, precompute=opt,
                setup_ps=slack("critical"), period_ps=round(1000-slack("critical"),2),
                feedback_ps=round(1000-slack("feedback"),2), tagged_ps=round(1000-slack("tagged"),2),
                hold_ps=slack("hold"), stress_setup_ps=slack("stress"),
                violations=read("drv.rpt").count("VIOLATED"),
                stress_violations=read("stress_drv.rpt").count("VIOLATED"),
                logic_um2=logic, macros_um2=round(macros,3), total_um2=round(logic+macros,3),
                start=read("critical.rpt").splitlines()[0].split()[1],
                end=read("critical.rpt").splitlines()[1].split()[1])


if __name__ == "__main__":
    rows = [collect(case) for case in sorted(cases)]
    with (ROOT/"build/results.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print("PASS", len(rows), "netlists with verified endpoint coverage and function")
