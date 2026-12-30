"""Observe LSU handshakes at clock edges, including dirty line replacement."""
import csv
import os
from pathlib import Path
import subprocess
import sys

os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
out = Path("build/dcache")
out.mkdir(exist_ok=True, parents=True)
sim = "build/rv64imsc"


def compile_image(name, *sources):
    subprocess.run(["bash", "tests/compile64.sh", out/name, "-march=rv64im_zicsr_zifencei",
                    "-O2", *sources], check=True)


def run(image, name, *options, trace=True):
    cmd = [sim, out/(image+".bin"), "--max", "5000000000", "--ram-mib", "64", *options]
    if trace:
        cmd += ["--trace", out/(name+".csv")]
    report = subprocess.check_output(cmd, text=True).strip().splitlines()[-1]
    print(name, report)
    stats = dict(item.split("=") for item in report.split() if "=" in item)
    if not trace:
        return stats
    with (out/(name+".csv")).open() as f:
        rows = [{k: int(v) for k, v in row.items()} for row in csv.DictReader(f)]
    for key, column in (("dc_hits", "dc_hit"), ("dc_misses", "dc_miss"),
                        ("dc_refills", "dc_refill"), ("dc_writebacks", "dc_wb")):
        assert int(stats[key]) == sum(row[column] for row in rows)
    return rows


def commits(rows):
    return [(r["pc"], r["inst"], r["npc"], r["wen"], r["rd"], r["wdata"])
            for r in rows if r["commit"]]


def check(rows, latency, gap, split):
    # Inputs have no uncached data requests. Keep an independent schedule for
    # address acceptance, each W/R beat, the B response and the LSU retry.
    probe = retry = due_b = aw = None
    read = []
    write = []
    victims = []
    for r in rows:
        t = r["cycle"]
        if r["dc_access"]:
            assert probe is None and retry is None
            probe = t + latency
        assert bool(r["dc_hit"] or r["dc_miss"]) == (t == probe), t
        if t == probe:
            probe = None
        assert bool(r["dc_done"]) == (bool(r["dc_hit"]) or t == retry), t
        if t == retry:
            retry = None
        if r["ar"] and r["grant"] == 1:
            assert not read and not due_b and r["arlen"] == 15
            assert r["araddr"] % 64 == 0 and r["arsize"] == 2
            read = [t + r["mem_rd_delay"] + i*gap for i in range(16)]
        assert bool(r["r"] and r["owner"] == 1) == bool(read and read[0] == t)
        assert bool(r["dc_refill"]) == (read == [t])
        if read and read[0] == t:
            read.pop(0)
            if not read:
                retry = t + latency
        if r["aw"]:
            assert aw is None and not due_b and r["awlen"] == 15
            assert r["awaddr"] % 64 == 0 and r["awsize"] == 2
            victims.append((r["awaddr"], []))
            aw = t
            write = [t + split + i*gap for i in range(16)]
        assert bool(r["w"]) == bool(write and write[0] == t), t
        if r["w"]:
            assert r["mask"] == 15 and r["wlast"] == (len(write) == 1)
            assert r["dc_wb"] == (len(write) == 16)
            if r["dc_wb"]:
                due_b = t + r["mem_wr_delay"]
                assert due_b > write[-1]
            victims[-1][1].append(r["data"])
            write.pop(0)
        assert bool(r["b"]) == (t == due_b), t
        if r["b"]:
            assert not write and aw is not None
            aw = due_b = None
        if r["lsu_state"] >= 6:
            assert not r["x_ready"] and not r["commit"]
    assert not any((probe, retry, due_b, aw, write, read))
    return victims


if "--capacity" in sys.argv:
    compile_image("capacity", "tests/start64.S", "tests/cache_capacity.c")
    for mib in (1, 4):
        counts = run("capacity", f"capacity-{mib}", "--dcache-mib", str(mib), "--cache",
                     "--lines", "2048", "--memory", "dram", trace=False)
        values = tuple(int(counts[k]) for k in ("dc_hits", "dc_misses", "dc_writebacks"))
        assert values == ((0, 98304, 49152) if mib == 1 else (49152, 49152, 0))
        counts = run("capacity", f"l1d-{mib}", "--l1d", "--dcache-mib", str(mib), "--cache",
                     "--lines", "2048", "--memory", "dram", trace=False)
        assert (int(counts["dc_hits"]), int(counts["dc_misses"])) == (0, 98304)
        assert int(counts["dc_writebacks"]) == int(counts["l2_wb_hits"]) == 49152
        assert tuple(int(counts[k]) for k in ("l2_hits", "l2_misses", "l2_writebacks")) == values
    print("PASS 3 MiB working set with and without L1D")
    sys.exit()

compile_image("conflict", "tests/dcache64.S")
compile_image("loop", "tests/start64.S", "tests/loop64.c")
compile_image("patch", "tests/flow64.S")
compile_image("mmio", "tests/memory64.S")
flags = ["--ysyx-icache", "--memory", "dram"]
baseline = run("conflict", "uncached", *flags)
for gap, split, latency in ((3, 1, 6), (1, 0, 8)):
    trace = run("conflict", f"conflict-{gap}", *flags, "--dcache", "--dc-latency", str(latency),
                "--beat-gap", str(gap), *(["--split-store"] if split else []))
    assert commits(baseline) == commits(trace)
    evicted = check(trace, latency, gap, split)
    assert [addr for addr, _ in evicted] == [0x82000000, 0x82100000, 0x82200000]
    assert evicted[0][1] == [0]*14 + [0xfffefe88, 0xfffffffe]
    assert evicted[1][1] == [0]*14 + [4, 0]

direct = run("conflict", "direct", "--dcache", "--write-latency", "1", "--beat-gap", "2")
assert commits(direct) == commits(baseline)
check(direct, 8, 2, 0)
patch = run("patch", "patch", *flags, "--dcache", "--split-store")
assert len(check(patch, 8, 1, 1)) == 1
assert [r["wdata"] for r in patch if r["wen"] and r["rd"] == 9] == [3, 9]
loop = run("loop", "array", *flags, "--dcache")
assert not check(loop, 8, 1, 0)
assert sum(r["dc_hit"] for r in loop) == 60 and sum(r["dc_miss"] for r in loop) == 4
mmio = run("mmio", "mmio", *flags, "--dcache")
assert sum(r["dc_access"] for r in mmio) == 5 and sum(r["mmio"] for r in mmio) == 2
for args in (["--dcache-mib", "3"], ["--dcache", "--dc-latency", "1"], ["--ram-mib", "2049"]):
    assert subprocess.run([sim, out/"loop.bin", *args], capture_output=True).returncode == 4
print("PASS D-cache timing, data, dirty eviction, FENCE.I, MMIO and split writes")
