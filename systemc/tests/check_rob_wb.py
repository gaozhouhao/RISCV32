"""Rebuild producer arrival masks and oldest-ready arbitration from CPU traces."""
import csv
import os
import subprocess
from pathlib import Path

os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
out = Path("build/rob-wb")
out.mkdir(exist_ok=True, parents=True)


def run(image, flags, ports):
    path = out/f"{image}-{ports}.csv"
    option = ["--rob-wb", str(ports)] if ports else ["--shadow-rob"]
    raw = subprocess.check_output(["build/rv64imsc", out/f"{image}.bin", "--max", "100000",
                                   *flags, *option, "--trace", path], text=True)
    assert raw.splitlines()[-1].startswith("PASS ")
    stats = dict(item.split("=") for item in raw.splitlines()[-1].split()[1:])
    with path.open() as f:
        rows = [{k: int(v) for k,v in r.items()} for r in csv.DictReader(f)]
    commits = [tuple(r[k] for k in ("pc","inst","npc","wen","rd","wdata"))
               for r in rows if r["commit"]]
    return commits, rows, {k: int(v) for k, v in stats.items() if k.startswith("wb_")}


def replay(rows, width, stats):
    # Each eventual architectural write has exactly one first request.
    # Obtain the destination and actual operation from ordered retirement,
    # not from the arbiter's masks. Time loads from entry into W, CSR at W.
    arrivals = [0]*(len(rows)+1)
    issued = {}
    for r in rows:
        cycle = r["cycle"]
        if r["rob_issue"]:
            issued[r["rob_issue"]] = (cycle, r["m_latency"])
        if r["commit"]:
            bit = r["rob_retire"]
            start, latency = issued.pop(bit)
            if r["wen"]:
                op = r["inst"] & 127
                t = cycle-1 if op == 3 else cycle if op == 0x73 else start+latency
                assert t >= start and not (arrivals[t] & bit)
                arrivals[t] |= bit
    assert not issued
    head = pending = done = 0
    hist = [0]*5
    writes = deferrals = conflicts = blocks = 0
    for r in rows:
        new = arrivals[r["cycle"]]
        hist[new.bit_count()] += 1
        assert not new & pending
        request = new | pending
        assert not request & done
        # Slot zero can be younger than slot fifteen after wraparound.
        order = [1 << ((head+i) % 16) for i in range(16)]
        grant = sum([bit for bit in order if request & bit][:width])
        pending = request ^ grant
        assert (request,grant,pending) == (r["wb_request"],r["wb_grant"],r["wb_denied"])
        assert (r["rob_complete"] & request) == grant
        assert not pending & (r["rob_done"] | r["rob_retire"] | r["rob_squash"])
        done |= r["rob_complete"]
        assert not r["rob_retire"] & ~done
        done &= ~(r["rob_retire"] | r["rob_squash"])
        assert done == r["rob_done"]
        if r["wb_x_blocked"]:
            assert pending and r["x_valid"] and not r["x_ready"]
        writes += grant.bit_count()
        conflicts += bool(pending)
        blocks += r["wb_x_blocked"]
        deferrals += pending.bit_count()
        head = r["rob_head"]
    assert not pending and not done
    assert stats["wb_writes"] == stats["wb_produced"] == writes
    assert (stats["wb_deferrals"],stats["wb_conflicts"],stats["wb_x_blocked"]) == (
        deferrals,conflicts,blocks)
    assert hist == [stats[f"wb_new{i}"] for i in range(5)]


def verify(image, source, *flags):
    subprocess.run(["bash","tests/compile64.sh",out/image,"-march=rv64im_zicsr_zifencei",
                    f"tests/{source}.S"], check=True)
    reference, _, _ = run(image, flags, 0)
    for width in (1, 2, 3):
        commits, rows, stats = run(image, flags, width)
        assert commits == reference, (image, width)
        replay(rows, width, stats)
        if image == "burst":
            triple = next(r for r in rows if r["mul_done_pc"] and r["div_done_pc"] and
                          r["rob_issue"] & r["wb_request"])
            assert triple["wb_grant"].bit_count() == width
            assert triple["wb_denied"].bit_count() == 3-width
            assert bool(stats["wb_x_blocked"]) == (width == 1)
        print("PASS", image, width, "ports", stats["wb_writes"], "writes",
              stats["wb_conflicts"], "conflict cycles", stats["wb_x_blocked"], "blocked")


cache = ["--cache","--lines","2048"]
verify("burst", "rob_wb64", *cache, "--l1d")
verify("direct", "m_pipeline")
verify("split", "wide64", "--cache", "--split-store", "--latency", "8")
verify("exceptions", "fault64", *cache, "--l1d")
verify("fence", "flow64", *cache, "--latency", "8")
verify("roi", "interval64", *cache, "--dcache", "--memory", "dram", "--roi")
verify("l1", "l1d64", *cache, "--ram-mib", "64", "--l1d", "--memory", "dram",
       "--tage", "4", "--bp-late", "--bp-banks", "2", "--bp-wbuf", "2", "--bp-xor-banks")
for args in (["0"],["4"],["1","--shadow-rob"],["2","--check-shadow-rob"]):
    assert subprocess.run(["build/rv64imsc",out/"burst.bin","--rob-wb",*args],
                          capture_output=True).returncode == 4
