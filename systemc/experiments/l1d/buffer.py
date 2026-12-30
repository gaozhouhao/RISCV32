"""Post-map buffer trees for macro loads, which ABC sees as unloaded outputs."""
import collections
import json
import sys
from pathlib import Path

netlist = json.loads(Path("mapped.json").read_text())
top = netlist["modules"]["l1hit"]
cells = top["cells"]
nets = top["netnames"]
next_id = max(bit for wire in nets.values() for bit in wire["bits"] if isinstance(bit, int)) + 1
sinks = collections.defaultdict(list)
const = set()
pins = {}
for name in ("response", "hit", "result", "dirty_out", "a0", "d0", "f0", "op0", "install0", "v0"):
    for bit in nets[name]["bits"]:
        pins[bit] = "out" if name in ("response", "hit", "result", "dirty_out") else "pre"

for i, (name, cell) in enumerate(list(cells.items())):
    if cell["type"].startswith("DFF"):
        cell["hide_name"] = 0
        dest = pins.get(cell["connections"]["Q"][0], "mid")
        cells[f"{dest}_ff_{i}"] = cells.pop(name)
        if cell["connections"]["D"][0] in ("0", "1"):
            const.add(f"{dest}_ff_{i}/D")
    if not cell["type"].startswith("fakeram"):
        continue
    for port, bits in cell["connections"].items():
        if port in ("clk", "rd_out"):
            continue
        for index, b in enumerate(bits):
            if isinstance(b, int):
                sinks[b].append((bits, index))
            else:
                assert b in ("0", "1")
                const.add(f"{name}/{port}[{index}]" if len(bits)>1 else f"{name}/{port}")


def distribute(source, targets):
    global next_id
    # Keep each leaf at most eight SRAM pins (5 fF each before wires).
    if len(targets) <= 8:
        count = 1
    elif len(targets) <= 32:
        count = (len(targets)+7)//8
    else:
        count = 4
    for i in range(count):
        group = targets[i*len(targets)//count:(i+1)*len(targets)//count]
        node = next_id
        next_id += 1
        label = f"local_{node}"
        nets[label] = dict(hide_name=0, bits=[node], attributes={})
        cells[f"driver_{node}"] = dict(hide_name=0, type="BUF_X4" if len(group)<=8 else "BUF_X2",
                                        parameters={}, attributes={}, connections={"A":[source], "Z":[node]})
        if len(group) > 8:
            distribute(node, group)
        else:
            for bits, index in group:
                bits[index] = node


if "--raw" not in sys.argv:
    for bit, targets in sinks.items():
        if len(targets) > 3:
            distribute(bit, targets)
Path("constant.txt").write_text("\n".join(sorted(const))+"\n")
Path("physical.json").write_text(json.dumps(netlist))

# The extra flip-flops belong to the previous LSU stage. They are used to
# check realistic setup/hold at the synchronous tag port, not charged to L1.
for name, port in top["ports"].items():
    if name == "clk" or port["direction"] != "input":
        continue
    before = port["bits"]
    after = list(range(next_id, next_id + len(before)))
    next_id += len(before)
    nets[name]["bits"] = port["bits"] = after
    nets["src_"+name] = dict(hide_name=0, bits=before, attributes={})
    for i, (d,q) in enumerate(zip(after, before)):
        cells[f"launch_{name}_{i}"] = dict(hide_name=0, type="DFF_X1", parameters={},
            attributes={}, connections={"CK":top["ports"]["clk"]["bits"], "D":[d], "Q":[q]})
Path("launch.json").write_text(json.dumps(netlist))
