"""Independently reconstruct reservations and completions from the edge trace."""
import csv
import os
import subprocess
from pathlib import Path

os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
out = Path("build/rob")
out.mkdir(parents=True, exist_ok=True)


def verify(name, source, *flags):
    prefix = out/name
    subprocess.run(["bash", "tests/compile64.sh", prefix, "-march=rv64im_zicsr_zifencei",
                    f"tests/{source}.S"], check=True)
    command = ["build/rv64imsc", prefix.with_suffix(".bin"), "--max", "100000", *flags]
    normal = subprocess.check_output(command, text=True)
    result = subprocess.check_output([*command, "--check-shadow-rob", "--trace",
                                      prefix.with_suffix(".csv")], text=True)
    assert "rob_" not in normal and " ".join(normal.split()) == " ".join(
        v for v in result.split() if not v.startswith("rob_"))
    stats = {k: int(v) for k,v in (s.split("=") for s in result.split() if s.startswith("rob_"))}
    with prefix.with_suffix(".csv").open() as f:
        rows = [{k: int(v) for k, v in r.items()} for r in csv.DictReader(f)]
    queue = {}
    head = tail = 0
    due = {}
    counted = dict.fromkeys(("allocated", "checked", "squashed", "completed", "occupancy",
                             "head_wait", "younger_ready", "peak", "full"), 0)
    for r in rows:
        cycle = r["cycle"]
        issue = r["d_valid"] and r["d_ready"]
        assert r["rob_issue"].bit_count() == issue
        if issue:
            tag = next(i for i in queue if not queue[i]["issued"])
            assert 1 << tag == r["rob_issue"] and queue[tag]["pc"] == r["d_pc"]
            queue[tag]["issued"] = True
            if r["div_issue"] or r["mul_issue"]:
                due[tag] = cycle + r["m_latency"]
        for tag, entry in queue.items():
            ready = bool(r["rob_complete"] & (1 << tag))
            if tag in due:
                assert ready == (cycle == due[tag])
                if ready:
                    del due[tag]
            if ready:
                assert entry["issued"] and not entry["done"]
                entry["done"] = True
                counted["completed"] += 1
        assert r["rob_complete"] & ~sum(1 << i for i in queue) == 0
        assert r["rob_retire"] == (1 << head if r["commit"] else 0)
        if r["commit"]:
            entry = queue.pop(head)
            assert entry["done"] and (entry["pc"], entry["inst"]) == (r["pc"], r["inst"])
            assert not r["wen"] or r["rd"] == entry["rd"] != 0
            head = (head+1) % 16
            counted["checked"] += 1
        if r["rob_squash"]:
            assert r["commit"] and r["redirect"] and not r["rob_issue"]
            assert all(not e["issued"] for e in queue.values())
            assert r["rob_squash"] == sum(1 << i for i in queue)
            counted["squashed"] += len(queue)
            queue.clear()
            tail = head
        alloc = r["f_valid"] and r["f_ready"]
        assert r["rob_alloc"] == (1 << tail if alloc else 0)
        if alloc:
            assert tail not in queue and not r["redirect"]
            queue[tail] = dict(pc=r["f_pc"], inst=r["rob_alloc_inst"], rd=r["rob_alloc_rd"],
                               issued=False, done=False)
            tail = (tail+1) % 16
            counted["allocated"] += 1
        valid = sum(1 << tag for tag in queue)
        done = sum(1 << tag for tag, e in queue.items() if e["done"])
        assert (valid, done, head, tail, len(queue)) == tuple(
            r[k] for k in ("rob_valid", "rob_done", "rob_head", "rob_tail", "rob_count"))
        waiting = bool(queue) and not queue[head]["done"]
        counted["head_wait"] += waiting
        counted["younger_ready"] += waiting and bool(done)
        counted["occupancy"] += len(queue)
        counted["peak"] = max(len(queue), counted["peak"])
        counted["full"] += len(queue) == 16
    assert not queue and not due and not stats["rob_live"]
    assert counted["checked"] + counted["squashed"] == counted["allocated"]
    assert all(stats["rob_"+k] == value for k, value in counted.items())
    if "--roi" in flags:
        roi = dict(v.split("=") for v in result.splitlines()[0].split()[1:])
        start, end = [i for i, r in enumerate(rows) if r["commit"] and
                      r["inst"] in (0x6a102013, 0x6a202013)]
        window = rows[start+1:end]
        assert int(roi["rob_start"]) == rows[start]["rob_count"]
        assert int(roi["rob_live"]) == window[-1]["rob_count"]
        assert int(roi["rob_occupancy"]) == sum(r["rob_count"] for r in window)
        assert int(roi["rob_peak"]) == max(r["rob_count"] for r in window)
        assert roi["rob_checked"] == roi["retired"]
    print("PASS", name, len(rows), "cycles", counted["checked"], "checked",
          counted["squashed"], "squashed, peak", counted["peak"])
    return rows


cache = ["--cache", "--lines", "2048"]
direct = verify("direct", "m_pipeline")
assert any(r["div_done_pc"] and r["mul_done_pc"] and r["rob_complete"].bit_count() >= 2
           for r in direct)
pipeline = verify("pipeline", "m_pipeline", *cache, "--l1d")
assert any(r["rob_done"] and not (r["rob_done"] >> r["rob_head"] & 1) for r in pipeline)
faults = verify("fault", "fault64", *cache, "--l1d")
assert any(r["rob_squash"] for r in faults)
verify("wide", "wide64", "--cache", "--split-store", "--latency", "8")
verify("fence", "flow64", *cache, "--latency", "8")
verify("interval", "interval64", *cache, "--dcache", "--memory", "dram", "--roi")
verify("l1", "l1d64", *cache, "--ram-mib", "64", "--l1d", "--memory", "dram",
       "--tage", "4", "--bp-late", "--bp-banks", "2", "--bp-wbuf", "2", "--bp-xor-banks")
