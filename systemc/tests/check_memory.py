"""Check the channel schedule against handshakes, then emit RTL replay inputs."""
import csv
import os
from pathlib import Path
import subprocess

os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
out = Path("build/memory")
out.mkdir(parents=True, exist_ok=True)
sim = "build/rv64imsc"
for test in ("throughput", "flow64", "memory64", "loop64"):
    sources = ["-O2", "tests/start64.S", "tests/loop64.c"] if test == "loop64" else [f"tests/{test}.S"]
    subprocess.run(["bash", "tests/compile64.sh", out/test, "-march=rv64im_zicsr_zifencei", *sources],
                   check=True)


def run(name, image, *args):
    path = out/(name+".csv")
    cmd = [sim, out/(image+".bin"), *args, "--max", "100000", "--trace", path]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"{cmd}: {result.stdout} {result.stderr}")
    report = result.stdout.strip().splitlines()[-1]
    print(name, report)
    with path.open() as stream:
        trace = [{key: int(v) for key, v in row.items()} for row in csv.DictReader(stream)]
    stats = dict(field.split("=") for field in report.split() if "=" in field)
    for field, count in memory_counts(trace).items():
        assert int(stats[field]) == count, (name, field, stats[field], count)
    return trace


def memory_counts(trace):
    events = [r[key] for r in trace for key in ("mem_rd_row", "mem_wr_row")]
    return {
        "mem_reads": sum(bool(r["mem_rd_delay"]) for r in trace),
        "mem_writes": sum(bool(r["mem_wr_delay"]) for r in trace),
        "mem_wait": sum(r["mem_rd_wait"] + r["mem_wr_wait"] for r in trace),
        "row_hits": events.count(1),
        "row_empty": events.count(2),
        "row_conflicts": events.count(3),
    }


def replay(name, trace):
    """Extract interface stimulus. RTL computes tags, hit/miss and data itself."""
    with (out/(name+".bus")).open("w") as f:
        pc = None
        beats = 0
        for r in trace:
            ar = int(r["ar"] and r["grant"] == 2)
            rd = int(r["r"] and r["owner"] == 2)
            if ar:
                assert beats == 0 and r["arlen"] == 3 and r["arsize"] == 2
                assert pc is not None and r["araddr"] == (pc & ~15)
                beats = 4
            if rd:
                assert beats
                beats -= 1
            if r["if_accept"]:
                assert r["cache_state"] == 0
                pc = r["fetch_pc"]
            assert not (r["if_response"] and r["if_accept"])
            print(r["cycle"], r["cache_state"], int(r["fence_state"] == 2),
                  r["if_accept"], format(r["fetch_pc"], "x"), r["if_take"],
                  r["if_response"], format(r["if_data"], "x"), ar, rd,
                  format(r["rdata"], "x"), int(rd and not beats), file=f)


def timing(trace, read, write, gap, penalties=None):
    # Reconstruct command order from actual AR and AW/W transfers.
    # Each tuple is (activation, precharge, turnaround) in core cycles.
    active = {}
    previous = None
    finish = 0
    due_r = []
    due_b = None
    aw = None
    events = []
    for r in trace:
        t = r["cycle"]
        assert bool(r["r"]) == bool(due_r and due_r[0] == t), t
        if r["r"]:
            due_r.pop(0)
        assert bool(r["b"]) == (due_b == t), t
        if r["b"]:
            due_b = None
        if r["aw"]:
            assert aw is None
            aw = r["awaddr"]
        for kind, fire in (("rd", r["ar"]), ("wr", r["w"])):
            prefix = "mem_" + kind
            if not fire:
                assert not r[prefix+"_delay"]
                continue
            addr = r["araddr"] if kind == "rd" else aw
            assert addr is not None
            if kind == "wr":
                aw = None
            base = read if kind == "rd" else write
            beats = r["arlen"]+1 if kind == "rd" else 1
            delay = base
            wait = event = 0
            if not 0x80000000 <= addr < 0x81000000:
                assert not r[prefix+"_delay"]
                delay = 1 if kind == "rd" else 2
            else:
                if penalties:
                    act, pre, turn = penalties
                    bank, row = (addr >> 11) & 3, addr >> 13
                    event = 2 if bank not in active else 1 if active[bank] == row else 3
                    active[bank] = row
                    if bank == 1:
                        events.append(event)
                    wait = max(0, finish + 1 + (turn if previous != kind and previous else 0) - t)
                    delay += wait + {1: 0, 2: act, 3: act+pre}[event]
                    finish = t + delay + (beats-1)*gap
                    previous = kind
                observed = tuple(r[prefix+"_"+x] for x in ("delay", "wait", "row"))
                assert observed == (delay, wait, event), (t, observed, delay, wait, event)
            if kind == "rd":
                assert not due_r
                due_r = [t+delay+i*gap for i in range(beats)]
            else:
                assert due_b is None
                due_b = t+delay
    assert due_b is None and aw is None
    return events


def commits(trace):
    return [(r["pc"], r["inst"], r["npc"], r["wen"], r["rd"], r["wdata"])
            for r in trace if r["commit"]]


cache = "--ysyx-icache"
dram = ["--memory", "dram"]
warm = run("warm", "throughput", cache)
ticks = [r["cycle"] for r in warm if r["commit"]][12:-10]
assert len(ticks) == 496 and all(b-a == 2 for a, b in zip(ticks, ticks[1:]))
timing(warm, 1, 2, 1)
replay("warm", warm)
patch = run("patch", "flow64", cache, *dram, "--beat-gap", "2", "--split-store")
timing(patch, 40, 40, 2, (20, 20, 2))
assert [r["wdata"] for r in patch if r["wen"] and r["rd"] == 9] == [3, 9]
replay("patch", patch)
rows = run("rows", "memory64", cache, *dram, "--split-store")
assert timing(rows, 40, 40, 1, (20, 20, 2)) == [2, 1, 1, 1, 3, 1, 3]
assert any(r["mem_rd_delay"] and r["mem_wr_wait"] for r in rows)
replay("rows", rows)

array = run("array", "loop64", cache, "--latency", "7", *dram, "--write-latency", "9",
            "--activate", "5", "--precharge", "6", "--turnaround", "4", "--beat-gap", "3")
timing(array, 7, 9, 3, (5, 6, 4))
assert any(r["mem_rd_wait"] or r["mem_wr_wait"] for r in array)
assert any(r["if_response"] and not r["if_take"] for r in array)
replay("array", array)
fixed = run("fixed", "loop64", "--cache", "--latency", "3", "--write-latency", "11",
            "--beat-gap", "4", "--split-store")
timing(fixed, 3, 11, 4)
direct = run("direct", "loop64", *dram, "--write-latency", "1", "--latency", "4")
timing(direct, 4, 1, 1, (20, 20, 2))
assert commits(direct) == commits(array) == commits(fixed)
for flags in ([cache, "--lines", "8"], ["--beat-gap", "0"], ["--write-latency", "0"],
              ["--precharge", "10"], ["--memory", "unknown"]):
    assert subprocess.run([sim, out/"throughput.bin", *flags], capture_output=True).returncode == 4


# Same binaries and cache capacity. Change only the handshake and RAM profile.
with (out/"comparison.csv").open("w", newline="") as f:
    summary = csv.writer(f)
    summary.writerow(["program", "icache", "memory", "cycles", "retired", "ipc",
                      "hits", "misses", "refills", "data_reads", *memory_counts([])])
    for test in ("throughput", "loop64"):
        baseline = None
        for icache in ("--cache", "--ysyx-icache"):
            for mode in ("fixed", "dram"):
                name = test + icache + "-" + mode
                trace = run(name, test, icache, "--memory", mode)
                sequence = commits(trace)
                if baseline is None:
                    baseline = sequence
                assert sequence == baseline
                if mode == "dram":
                    timing(trace, 40, 40, 1, (20, 20, 2))
                else:
                    timing(trace, 1, 2, 1)
                counts = memory_counts(trace)
                refills = sum(bool(r["mem_rd_delay"] and r["arlen"] == 3) for r in trace)
                summary.writerow([test, icache, mode, len(trace), len(sequence),
                                  f"{len(sequence)/len(trace):.6f}",
                                  sum(r["if_hit"] for r in trace),
                                  sum(r["if_miss"] for r in trace),
                                  refills, counts["mem_reads"] - refills, *counts.values()])
print("PASS cache handshake, row events, shared channel, split writes, MMIO and FENCE.I")
