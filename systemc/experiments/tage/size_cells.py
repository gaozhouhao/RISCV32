"""Resize selected combinational drivers to account for SRAM inputs and fanout."""
from collections import Counter
from pathlib import Path
import json
import re
import sys

lib = Path(sys.argv[1]).read_text()
available = set(re.findall(r"cell\s*\((\w+)\)\s*\{", lib))
design = json.loads(Path('mapped.json').read_text())
cells = design["modules"]["predict_path"]["cells"]
outputs = {"Z", "ZN", "Q", "QN"}
loads = Counter()
for c in cells.values():
    for port, wires in c["connections"].items():
        if c["type"].startswith("fakeram"):
            if port == "addr_in":
                for w in wires:
                    loads[w] += 6
        elif port not in outputs:
            loads.update(wires)
for c in cells.values():
    if c["type"].startswith(("fakeram","DFF")):
        continue
    for port, wires in c["connections"].items():
        if port not in outputs:
            continue
        fanout = loads[wires[0]]
        if fanout < 3:
            continue
        cell, size = c["type"].rsplit("_X",1)
        for new in ([4,2] if fanout >= 6 else [2]):
            if int(size) < new and f"{cell}_X{new}" in available:
                c["type"] = f"{cell}_X{new}"
                break
Path('sized.json').write_text(json.dumps(design))
