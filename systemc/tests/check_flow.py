"""Check RV64IM port limits and ready/valid behavior from full-core traces."""
import csv
from pathlib import Path
import sys

BASE = 0x80000000
build = Path(sys.argv[1])


def read(name, latency=1):
    with (build / (name + ".csv")).open() as stream:
        trace = [{k: int(v) for k, v in r.items()} for r in csv.DictReader(stream)]
    issued = [r["d_pc"] for r in trace if r["d_valid"] and r["d_ready"]]
    committed = [r["pc"] for r in trace if r["commit"]]
    assert issued == committed and trace[-1]["ebreak"], name
    due = []
    for r, nxt in zip(trace, trace[1:]):
        t = r["cycle"]
        # Single issue, single transfer. Occupancy is sampled before the edge.
        enqueue = r["d_valid"] * r["d_ready"]
        dequeue = r["x_valid"] * r["x_ready"]
        assert 0 <= r["ex_count"] <= 4
        assert nxt["ex_count"] == r["ex_count"] + enqueue - dequeue, (name, t)
        if 1 <= r["lsu_state"] <= 4:
            assert not r["x_ready"] and not r["commit"], (name, t)
        if r["if_hit"]:
            assert r["if_accept"] and not r["if_miss"]
            assert nxt["if_response"] and nxt["if_pc"] == r["fetch_pc"], (name, t)
        if r["if_response"] and not r["if_drop"] and r["f_valid"] and not r["f_ready"]:
            assert not r["if_accept"] and nxt["if_response"]
            assert nxt["if_pc"] == r["if_pc"], (name, t)
        # Registered grant, one outstanding read. Check every beat, including
        # wrong-path refills that must drain while the target waits.
        if r["ar"]:
            assert not due and not r["owner"]
            assert r["arlen"] in (0, 3)
            due = [(t + latency + i, r["grant"]) for i in range(r["arlen"] + 1)]
        assert bool(r["r"]) == bool(due and due[0][0] == t), (name, t)
        if r["r"]:
            assert due.pop(0) == (t, r["owner"])
            if r["owner"] == 2:
                assert not r["if_accept"], (name, t)  # no lookup during refill
    return trace


def throughput(name, interval):
    trace = read(name)
    commits = [r for r in trace if r["commit"]]
    expected = list(range(4)) + list(range(4, 12))*64 + [12, 13]
    assert [r["pc"] for r in commits] == [BASE + 4*i for i in expected]
    # Omit the first and final laps, including branch training and exit.
    warm = commits[12:-10]
    for a, b in zip(warm, warm[1:]):
        assert b["cycle"] - a["cycle"] == interval
    if interval == 1:
        for row in warm:
            wb = row["cycle"] - 1
            request, response, fetch, issue, ex = trace[wb-5:wb]
            assert request["if_hit"] and response["if_response"]
            assert fetch["f_valid"] and fetch["f_ready"]
            assert issue["d_valid"] and issue["d_ready"]
            assert ex["x_valid"] and ex["x_ready"]
            assert request["fetch_pc"] == response["if_pc"] == fetch["f_pc"] == row["pc"]
            assert issue["d_pc"] == ex["x_pc"] == row["pc"]
        assert any(r["if_drop"] and r["stale"] for r in trace)
    print(f"PASS {name}: {len(warm)} consecutive loop commits, interval={interval}")


throughput("warm", 1)
throughput("uncached", 4)
read("fault", 4)
read("direct")
wide = read("wide", 8)
assert any(r["lsu_state"] == 5 and r["commit"] and r["x_valid"] and r["x_ready"] for r in wide)
blocked = read("cache", 8)
assert any(r["if_response"] and r["f_valid"] and not r["f_ready"] for r in blocked)
assert any(r["full_stall"] for r in blocked)

for name, latency in (("patch", 8), ("patch-direct", 1)):
    trace = read(name, latency)
    commits = [r for r in trace if r["commit"]]
    write, readback = commits[1:3]
    assert write["mcycle"] == 123
    assert readback["wdata"] == write["mcycle"] + readback["cycle"] - write["cycle"] - 1
    # Both versions of the patched instruction must execute, in order.
    assert [r["wdata"] for r in commits if r["wen"] and r["rd"] == 9] == [3, 9]
    if name == "patch":
        assert readback["cycle"] == write["cycle"] + 1
        assert any(r["fence_state"] and r["if_drop"] for r in trace)
        assert any(all(r["mul_issue"] for r in trace[i:i+6]) for i in range(len(trace)-5))
        for i, r in enumerate(trace):
            if r["mul_issue"]:
                assert trace[i+3]["mul_done_pc"] == r["d_pc"]
print("PASS refill arbitration, backpressure, memory handoff, MUL stream, CSR and FENCE.I")
