"""Check finite buffer credits and single-port usage on every simulator edge."""
import csv
import os
import subprocess
from collections import deque
from pathlib import Path

os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
out = Path("build/banks")
out.mkdir(exist_ok=True, parents=True)
subprocess.run(["bash", "tests/compile64.sh", out/"test", "tests/banks64.S"], check=True)
sim = ["build/rv64imsc", out/"test.bin", "--max", "50000", "--cache", "--lines", "2048",
       "--tage", "4", "--bp-late"]


def run(name, *flags):
    path = out/f"{name}.csv"
    result = subprocess.check_output([*sim, "--trace", path, *flags], text=True)
    assert result.startswith("PASS "), result
    stats = dict(v.split("=") for v in result.split()[1:])
    with path.open() as f:
        rows = [{k: int(v) for k, v in row.items()} for row in csv.DictReader(f)]
    commits = [tuple(r[k] for k in ("pc", "inst", "npc", "wen", "rd", "wdata"))
               for r in rows if r["commit"]]
    return rows, commits, {k: int(v) for k, v in stats.items() if k.startswith("bp_")}


def indices(pc, history):
    word = pc // 4
    result = [word % 2048]
    for length in (4, 8, 16, 32):
        index = word ^ (word >> 9)
        for j in range(length):
            index ^= ((history >> j) & 1) << (j % 9)
        result.append(index % 512)
    return result


def verify(banks, depth, extra=()):
    flags = ["--bp-banks", str(banks), "--bp-wbuf", str(depth), *extra]
    rows, commits, stats = run(f"b{banks}-d{depth}-{'_'.join(extra)}", *flags)
    assert commits == expected
    def bank_for(t, index):
        if "--bp-row-banks" in extra:
            index //= 2 if t else 16
        elif "--bp-xor-banks" in extra:
            index ^= index // banks
        return index % banks

    fifo = [[] for _ in range(5)]
    pending = deque()
    credits = 0
    counts = dict(bp_conflicts=0, bp_physical=0, bp_forwarded=0, bp_merged=0, bp_port_stalls=0)
    for r in rows:
        read = r["if_accept"]
        assert not (read and (r["bp_port_busy"] or r["bp_override"] or r["redirect"]))
        query = indices(r["fetch_pc"], r["ghr"])
        if r["d_valid"] and r["d_ready"]:
            pc, train = pending.popleft()
            assert pc == r["d_pc"]
        if r["redirect"] or (r["commit"] and r["inst"] == 0x100f):
            pending.clear()
        if read:
            pending.append((r["fetch_pc"], query))
        assert not r["bp_updates"] or r["br_resolve"]
        if "--bp-no-elide" in extra:
            assert (r["bp_updates"] & 1) == r["br_resolve"]
        conflicts = merges = forwarded = writes = rd = wr = sizes = 0
        blocked = False
        for t, q in enumerate(fifo):
            bit = 1 << t
            bank = bank_for(t, query[t])
            if read:
                rd |= bank << (4*t)
                if query[t] in q:
                    forwarded |= bit
            if r["bp_updates"] & bit:
                if train[t] in q:
                    merges |= bit
                else:
                    q.append(train[t])
            if q:
                dest = bank_for(t, q[0])
                if dest == bank:
                    conflicts |= bit
                    blocked |= len(q) > depth
                if not read or dest != bank:
                    q.pop(0)
                    writes |= bit
                    wr |= dest << (4*t)
            assert len(q) <= depth
            sizes |= len(q) << (4*t)
        assert r["bp_port_busy"] == blocked
        assert r["bp_conflict"] == (conflicts if read or r["bp_port_stall"] else 0)
        assert (r["bp_merges"], r["bp_forward"], r["bp_writes"]) == (merges, forwarded, writes)
        assert (r["bp_read_banks"], r["bp_write_banks"], r["bp_depths"]) == (rd, wr, sizes)
        assert not r["bp_port_stall"] or (blocked and not r["bp_bubble"])
        credits += r["bp_updates"].bit_count() - writes.bit_count() - merges.bit_count()
        assert credits == sum(map(len, fifo))
        counts["bp_conflicts"] += bool(r["bp_conflict"])
        counts["bp_physical"] += writes.bit_count()
        counts["bp_forwarded"] += forwarded.bit_count()
        counts["bp_merged"] += merges.bit_count()
        counts["bp_port_stalls"] += r["bp_port_stall"]
    assert all(stats[k] == v for k, v in counts.items())
    assert stats["bp_candidates"]-stats["bp_elided"]-stats["bp_merged"]-stats["bp_physical"] == credits
    assert credits == stats["bp_pending"]
    if not extra:
        assert stats["bp_elided"] > 0
    print("PASS", sim[1], *flags, len(rows), "cycles", counts)
    return rows, stats


expected = run("reference")[1]
legacy = run("legacy", "--bp-1rw")[0]
direct, _ = verify(1, 0, ["--bp-no-elide"])
assert [(r["if_accept"],r["d_pc"],r["pc"]) for r in direct] == [
    (r["if_accept"],r["d_pc"],r["pc"]) for r in legacy]
_, full = verify(1, 4, ["--bp-no-elide"])
assert full["bp_merged"] and full["bp_forwarded"] and full["bp_port_stalls"]
for b, d in [(1, 0), (1, 8), (2, 1), (4, 2), (8, 4), (16, 8)]:
    verify(b, d)
verify(4, 2, ["--bp-row-banks"])
for bad in (["--bp-banks", "0"], ["--bp-banks", "3"], ["--bp-banks", "32"], ["--bp-wbuf", "1"],
            ["--bp-banks", "4", "--bp-wbuf", "9"], ["--bp-banks", "4", "--bp-1rw"],
            ["--bp-banks", "2", "--bp-row-banks", "--bp-xor-banks"]):
    assert subprocess.run([*sim, *bad], capture_output=True).returncode != 0

# A low-bit bank choice aliases on eight-byte strides. Verify that the
# model can still reach capacity and that the alternative maps spread reads.
subprocess.run(["bash", "tests/compile64.sh", out/"stride", "tests/bank_stride64.S"], check=True)
sim[1] = out/"stride.bin"
reference, expected, _ = run("stride-reference")
print("Stride reference", len(reference), "cycles")
low, busy = verify(2, 2)
hashed, hstats = verify(2, 2, ["--bp-xor-banks"])
four, fstats = verify(4, 2)
assert busy["bp_port_stalls"] > 0 and len(low) > len(reference)
assert hstats["bp_port_stalls"] == fstats["bp_port_stalls"] == 0
assert len(hashed) == len(four) == len(reference)
