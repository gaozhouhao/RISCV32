"""Compare architectural traces and check the two-level data path on every edge."""
import csv
import os
from pathlib import Path
import subprocess

os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
out = Path("build/l1d")
out.mkdir(exist_ok=True, parents=True)
sim = "build/rv64imsc"
for name in ("l1d64", "flow64", "memory64", "dcache64", "interval64", "fault64"):
    subprocess.run(["bash", "tests/compile64.sh", out/name, "-march=rv64im_zicsr_zifencei",
                    f"tests/{name}.S"], check=True)


def run(image, label, *args):
    trace = out/(label+".csv")
    cmd = [sim, out/(image+".bin"), "--ram-mib", "64", "--cache", "--lines", "2048",
           "--max", "100000", "--trace", trace, *args]
    raw = subprocess.check_output(cmd, text=True)
    assert "PASS " in raw, raw[-300:]
    stats = dict(item.split("=") for item in raw.splitlines()[-1].split()[1:])
    with trace.open() as f:
        rows = [{k: int(v) for k, v in r.items() if v != "0"} for r in csv.DictReader(f)]
    # Keep zeroes implicit in stored traces to bound memory during FENCE.I.
    return [Zeros(r) for r in rows], {k: int(v) for k,v in stats.items() if k != "IPC"}


class Zeros(dict):
    def __missing__(self, key):
        return 0


def commits(rows):
    return [tuple(r[k] for k in ("pc", "inst", "npc", "wen", "rd", "wdata"))
            for r in rows if r["commit"]]


def check(rows, stats, latency=8, blocking=False):
    pending = []
    in_miss = retry_at = None
    longest = streak = 0
    for i, r in enumerate(rows):
        if r["dc_done"]:
            assert pending
            first, launch = pending.pop(0)
            assert rows[i+1]["commit"] and rows[i+1]["pc"] == rows[first]["x_pc"]
            if r["dc_hit"]:
                assert not in_miss and i == launch+2
            else:
                assert in_miss and i == retry_at+2
                in_miss = retry_at = None
                if pending:  # younger held tag is re-read on this edge
                    pending[0][1] = i
                    assert rows[i+2]["dc_hit"] or rows[i+2]["dc_miss"]
        if r["dc_miss"]:
            assert pending and not in_miss and i == pending[0][1]+2
            in_miss = i
            lower = rows[i+latency]
            assert lower["l2_hit"] or lower["l2_miss"]
        if r["dc_access"]:
            assert not in_miss and len(pending) < (1 if blocking else 2)
            pending.append([i, i])
        if in_miss:
            # The preceding WB slot can still retire on the miss edge.
            assert (i == in_miss or not r["commit"]) and not r["x_ready"]
        if r["l1_retry"]:
            assert in_miss and not retry_at and rows[i-1]["dc_refill"]
            retry_at = i
        if r["l2_hit"]:
            assert rows[i+1]["l1_wb_beat" if r["l2_wb_probe"] else "l1_fill_beat"] == 1
        if r["l2_refill"]:
            assert rows[i+latency+1]["l1_fill_beat"] == 1
        for signal, complete in (("l1_fill_beat","dc_refill"), ("l1_wb_beat","dc_wb")):
            assert bool(r[complete]) == (r[signal] == 8)
            if r[signal] == 1:
                assert [v[signal] for v in rows[i:i+8]] == list(range(1,9))
            if r[signal]:
                assert not r["dc_access"] and not r["dc_done"]
                assert not (r["l1_fill_beat"] and r["l1_wb_beat"])
        streak = streak+1 if r["dc_access"] and rows[i+2]["dc_hit"] else 0
        longest = max(streak, longest)
    assert not (pending or in_miss or retry_at)
    for stat, col in (("dc_hits","dc_hit"), ("dc_misses","dc_miss"), ("l1_active","l1_active"),
                      ("dc_refills","dc_refill"), ("dc_writebacks","dc_wb"),
                      ("l2_refills","l2_refill"), ("l2_writebacks","l2_wb")):
        assert stats[stat] == sum(r[col] for r in rows)
    assert (stats["dc_hits"] + stats["dc_misses"] + sum(r["mmio"] for r in rows)
            == stats["loads"] + stats["stores"])
    assert stats["dc_misses"] == stats["dc_refills"] == stats["l2_hits"] + stats["l2_misses"]
    assert stats["l2_misses"] == stats["l2_refills"]
    assert stats["dc_writebacks"] == stats["l2_wb_hits"] + stats["l2_wb_misses"]
    assert stats["dc_busy"] == sum(r["l1_active"] and not r["commit"] for r in rows)
    return longest


ref = commits(run("l1d64", "direct")[0])
for blocking, latency, extra in ((False, 8, ["--memory","dram","--split-store","--beat-gap","2"]),
                                 (True, 5, ["--dcache-mib","1"])):
    label = "blocking" if blocking else "pipe"
    data, stats = run("l1d64", label, "--l1d-blocking" if blocking else "--l1d",
                      "--dc-latency", str(latency), *extra)
    assert commits(data) == ref
    longest = check(data, stats, latency, blocking)
    assert longest == (1 if blocking else 64), longest
    assert stats["l2_wb_misses"] and stats["l2_wb_hits"] and stats["l2_writebacks"]
    # 3 initial lines, 17 further aliases, 18 re-reads, the first line
    # again, then 9 more aliases and one read hitting the lower level.
    assert stats["l2_hits"] and stats["dc_misses"] == 49, stats
    # Last miss writes a dirty L1 victim into L2 and refills from there.
    first = max(r["cycle"] for r in data if r["dc_access"])
    last = max(r["cycle"] for r in data if r["dc_done"])
    assert last-first == 2 + 2*(latency+8) + 3
    print(label, "consecutive two-cycle hits", longest, "commits", len(ref))

for name in ("flow64", "memory64", "dcache64", "interval64", "fault64"):
    data, stats = run(name, name, "--l1d", "--memory", "dram", "--split-store")
    if name == "memory64":
        assert sum(r["mmio"] for r in data) == 2 and sum(r["dc_access"] for r in data) == 5
    elif name == "flow64":
        assert [r["wdata"] for r in data if r["wen"] and r["rd"] == 9] == [3, 9]
        assert stats["dc_writebacks"] == stats["l2_writebacks"] == 1
    elif name == "fault64":
        assert sum(r["dc_access"] for r in data) == 2
        assert all(r["dc_addr"] <= 0xffffffff for r in data)
    else:
        assert commits(data) == commits(run(name, name+"-ref")[0])
    check(data, stats)
    if name == "interval64":
        timed, _ = run(name, "observer", "--l1d", "--memory", "dram", "--split-store", "--roi")
        assert timed == data
assert subprocess.run([sim, out/"flow64.bin", "--l1d", "--dcache-mib", "0"],
                      capture_output=True).returncode == 4
print("PASS L1D hit streaming, miss replay, dirty evictions, FENCE.I, MMIO and retirement")
