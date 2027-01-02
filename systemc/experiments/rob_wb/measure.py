"""Preserve start/end register names after ABC for grouped timing reports."""
from collections import Counter
import json
import re


CUT = {"calc." + reg for reg in (
    "low high0 high1 left right logical amount code extend signs_differ less_if_different"
).split()}


def resize(cells, lib):
    # Same fanout rule as the TAGE experiment. Never resize the DFFs.
    available = set(re.findall(r"cell\s*\((\w+)\)\s*\{", lib.read_text()))
    outputs = {"Z", "ZN", "Q", "QN"}
    loads = Counter(bit for cell in cells.values()
                    for pin, bits in cell["connections"].items()
                    if pin not in outputs for bit in bits)
    for cell in cells.values():
        if cell["type"].startswith("DFF"):
            continue
        for pin, bits in cell["connections"].items():
            if pin not in outputs or loads[bits[0]] < 3:
                continue
            gate, strength = cell["type"].rsplit("_X", 1)
            for size in ([4, 2] if loads[bits[0]] >= 6 else [2]):
                if size > int(strength) and f"{gate}_X{size}" in available:
                    cell["type"] = f"{gate}_X{size}"
                    break


def name_registers(module, case):
    labels = {}
    for name, net in module["netnames"].items():
        if case == "split-2" and name in CUT:
            for index, wire in enumerate(net["bits"]):
                labels[wire] = f"ff_cut_{name[5:]}_{index}"
        if not net["hide_name"] and "." not in name and (
                name.endswith("_q") or name in module["ports"]):
            for index, wire in enumerate(net["bits"]):
                labels[wire] = f"ff_{name}_{index}"
    cells = {}
    for name, cell in module["cells"].items():
        if cell["type"].startswith("DFF"):
            name = labels[cell["connections"]["Q"][0]]
        assert name not in cells
        cells[name] = cell
    assert sum(n.startswith("ff_result_q_") for n in cells) == 1024
    return cells


def measure(dest, lib, run, raw=False):
    case = dest.name
    root = dest.parents[1]
    netlist = json.loads((dest / "mapped.json").read_text())
    module = netlist["modules"]["wb"]
    cells = name_registers(module, case)
    if raw:
        dest = dest / "raw"
        dest.mkdir(exist_ok=True)
    else:
        resize(cells, lib)
    module["cells"] = cells
    (dest / "named.json").write_text(json.dumps(netlist))
    (dest / "area.ys").write_text(f"""read_json named.json
stat -liberty {lib}
write_verilog -noattr -noexpr -nodec -simple-lhs gates.v
""")
    run(dest, "area", "yosys", "-Q", "-s", "area.ys")
    run(dest, "sta", "env", "LIBERTY=" + str(lib), "STAGES=" + case[-1], "CASE=" + case,
        "sta", "-no_init", "-exit", root / "timing.tcl")
    if "Warning:" in (dest / "sta.log").read_text():
        raise ValueError(f"Check STA constraints in {dest}")
    return report(dest, case)


def report(dest, case):
    def slack(name):
        rpt = (dest / (name + ".rpt")).read_text()
        return round(1000 * float(re.search(r"(-?[0-9.]+)\s+slack", rpt)[1]), 2)

    def period(name):
        return round(1000 - slack(name), 2)

    critical = (dest / "critical.rpt").read_text()
    area = (dest / "area.log").read_text()
    if slack("hold") < 0 or (dest / "drv.rpt").read_text().strip():
        raise ValueError(f"Check hold and design rule reports in {dest}")
    return dict(case=case, period_ps=period("critical"), setup_ps=slack("critical"),
                setup_100ps_guard_ps=slack("stress"), hold_ps=slack("hold"),
                alu_ps=period("alu"), alu_second_ps=period("second") if case.endswith("-2") else "",
                write_ps=period("write"), older_ps=period("older"), status_ps=period("status"),
                read_ps=period("read"), dff=int(re.search(r"DFF_X1\s+(\d+)", area)[1]),
                area_um2=round(float(re.search(r"Chip area .*: ([0-9.]+)", area)[1]), 2),
                start=critical.splitlines()[0].split()[1], end=critical.splitlines()[1].split()[1])
