"""Turn check-rob's real m_pipeline trace into a standalone teaching aid."""
import csv
import json
import os
import re
import subprocess
from pathlib import Path

out = Path("build/rob")
prefix = os.environ.get("CROSS_COMPILE", "riscv64-linux-gnu-")
disassembly = subprocess.check_output([prefix+"objdump", "-d", "-M", "no-aliases",
                                       out/"pipeline.elf"], text=True)
names = {}
for line in disassembly.splitlines():
    match = re.match(r"\s*([\da-f]+):\s+([\da-f]{8})\s+(.+)", line)
    if match:
        pc, inst, asm = match.groups()
        names[int(pc, 16), int(inst, 16)] = " ".join(asm.split("<")[0].split())

ops, frames = [], []
slots = [None]*16
with (out/"pipeline.csv").open() as stream:
    for line in csv.DictReader(stream):
        r = {k: int(v) for k, v in line.items()}
        frame = dict(n=r["cycle"], head=r["rob_head"], tail=r["rob_tail"], count=r["rob_count"])
        for event in ("issue", "complete", "retire", "squash", "alloc"):
            frame[event] = []
            for tag in range(16):
                if not (r["rob_"+event] >> tag & 1):
                    continue
                if event == "alloc":
                    assert slots[tag] is None
                    slots[tag] = len(ops)
                    inst, pc = r["rob_alloc_inst"], r["f_pc"]
                    ops.append(dict(tag=tag, pc=f"0x{pc:08x}", asm=names[pc, inst],
                                    rd=r["rob_alloc_rd"]))
                index = slots[tag]
                frame[event].append(index)
                ops[index][event] = r["cycle"]
                if event == "retire" and r["wen"]:
                    # Preserve all 64 bits when viewed in JavaScript.
                    ops[index]["value"] = hex(r["wdata"])
                if event in ("retire", "squash"):
                    slots[tag] = None
        frame["slots"] = slots.copy()
        assert sum(1 << i for i, x in enumerate(slots) if x is not None) == r["rob_valid"]
        assert sum(1 << i for i, x in enumerate(slots)
                   if x is not None and "complete" in ops[x]) == r["rob_done"]
        frames.append(frame)
assert slots == [None]*16
template = Path(__file__).with_name("rob.html").read_text()
payload = json.dumps(dict(ops=ops, frames=frames), separators=(",", ":")).replace("<", "\\u003c")
(out/"rob.html").write_text(template.replace("__TRACE__", payload))
print("Generated", out/"rob.html", len(frames), "cycles", len(ops), "reservations")
