"""Check the signatures of known RTL defects independently of cycle equality."""
import csv


def rows(name):
    with open(f"build/{name}.csv", newline="") as f:
        return [{k: int(v) for k, v in r.items()} for r in csv.DictReader(f)]


def expect(condition, message):
    if not condition:
        raise SystemExit(f"Unexpected trace: {message}")
    print("REPRODUCED", message)


fence = rows("fence-npc")
expect(len(fence) == 256 and sum(r["commit"] for r in fence) == 2
       and all(r["fence_state"] == 1 and r["fence_pending"] and not r["ar"]
               for r in fence[-128:]), "NPC FENCE.I cannot drain")

split = rows("split")
aw = [r["cycle"] for r in split if r["aw"]]
w = [r["cycle"] for r in split if r["w"]]
expect(len(split) == 256 and len(aw) == len(w) == 1 and aw[0] < w[0]
       and all(r["lsu_state"] == 3 and r["bvalid"] and not r["bready"]
               for r in split[-128:]), "split AW/W leaves LSU in WRITE_REQ")

store = rows("store")
expect(any(r["aw"] and r["mask"] == 15 and r["awsize"] == 0 for r in store)
       and any(r["ar"] and r["araddr"] == 0x80001000 and r["arsize"] == 0
               for r in store), "SW/LW advertise single-byte AXI transfers")

counter = [r for r in rows("counter") if r["commit"] and r["inst"] >> 20 == 0xB00]
expect(len(counter) == 3 and counter[1]["inst"] == 0xB0001073
       and counter[2]["wdata"] - counter[0]["wdata"] == counter[2]["cycle"] - counter[0]["cycle"],
       "CSRW mcycle,zero overwritten by increment")

for mode, interval in (("npc", 5), ("cache", 4)):
    trace = rows(mode + "/throughput")
    for signal in ("f_valid", "commit"):
        ticks = [r["cycle"] for r in trace if r[signal]][20:-20]
        if len(ticks) < 400 or any(b - a != interval for a, b in zip(ticks, ticks[1:])):
            raise SystemExit(f"Unexpected {mode} {signal} spacing")
    print(f"{mode}: warm loop fetch and commit interval = {interval} cycles")
