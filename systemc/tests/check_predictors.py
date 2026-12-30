"""Replay multitable lookup, training and late overrides from accepted requests."""
import csv
import os
import subprocess
from collections import defaultdict, deque
from pathlib import Path

os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
out = Path("build/predictors")
out.mkdir(exist_ok=True, parents=True)
subprocess.run(["bash", "tests/compile64.sh", out/"test", "tests/gshare64.S"], check=True)
sim = ["build/rv64imsc", out/"test.bin", "--max", "50000"]
cache = ["--cache", "--lines", "2048", "--l1d", "--dcache-mib", "1"]


def run(name, *options):
    path = out/f"{name}.csv"
    result = subprocess.check_output([*sim, "--trace", path, *options], text=True)
    assert result.startswith("PASS "), result
    with path.open() as f:
        rows = [{k: int(v) for k, v in r.items()} for r in csv.DictReader(f)]
    commits = [tuple(r[k] for k in ("pc", "inst", "npc", "wen", "rd", "wdata"))
               for r in rows if r["commit"]]
    return rows, commits


def fold(history, width):
    value = 0
    for i in range(history.bit_length()):
        if history & (1 << i):
            value ^= 1 << (i % width)
    return value


def step(value, bit, limit=3):
    return min(limit, value+1) if bit else max(0, value-1)


def replay(kind, kib, late, options, ports=()):
    flags = ["--"+kind, str(kib)] + (["--bp-late"] if late else [])
    suffix = "-".join(ports)
    rows, commits = run(f"{kind}-{kib}-{late}{suffix}", *flags, *options, *ports)
    assert commits == reference
    actual, pending = deque(commits), deque()
    tage = kind == "tage"
    bits = 32 if tage else (12 if kib <= 2 else 16)
    mask = (1 << bits)-1
    base, chooser, global_table = (defaultdict(lambda: 1) for _ in range(3))
    tagged, btb, sources = {}, {}, set()
    resolved = indirect = changes = bubbles = 0
    correction = None

    for r in rows:
        cycle = r["cycle"]
        history = resolved
        for q in pending:
            if q["known"]:
                history = (history*2 + q["taken"]) & mask
        assert (r["ghr"], r["resolved_ghr"]) == (history, resolved), cycle
        kill = r["redirect"] or (r["commit"] and r["inst"] == 0x100f)
        assert r["bp_override"] == (correction is not None and not kill), cycle
        if r["bp_override"]:
            assert r["override_pc"] == correction and not r["if_accept"]
            pending[-1]["taken"] = pending[-1]["final"]
            pending[-1]["npc"] = correction
            changes += 1
        assert r["bp_bubble"] <= r["bp_override"]
        bubbles += r["bp_bubble"]
        correction = incoming = None
        if r["if_accept"]:
            pc = r["fetch_pc"]
            word = pc >> 2
            b = word % ((512 if tage else 1024)*kib)
            fast = base[b] >= 2
            provider, alt, final = 0, False, fast
            keys = []
            if tage:
                width = (128*kib).bit_length()-1
                for i, length in enumerate((4, 8, 16, 32)):
                    h = history % (1 << length)
                    ix = (word ^ (word >> width) ^ fold(h, width)) % (128*kib)
                    tag = ((word >> width) ^ (word >> 2) ^ fold(h, 8) ^ (fold(h, 7)*2)) % 256
                    keys.append(((i, ix), tag))
                    entry = tagged.get((i, ix))
                    if entry and entry[0] == tag:
                        provider, alt, final = i+1, final, entry[1] >= 4
                index = b
            else:
                width = (2048*kib).bit_length()-1
                index = (word ^ fold(history, width)) % (2048*kib)
                alt = global_table[index] >= 2
                provider = int(chooser[b] >= 2)
                final = alt if provider else fast
            tag, target, jump = btb.get(word % 512, (None, None, False))
            hit = tag == pc
            known = hit and not jump
            taken = known and (fast if late else final)
            npc = target if taken or (hit and jump) else pc+4
            assert r["prediction"] == npc and r["pht_index"] == index, cycle
            if late and known and fast != final:
                correction = target if final else pc+4
            incoming = dict(pc=pc, b=b, index=index, keys=keys, provider=provider, known=known,
                            fast=fast, alt=alt, final=final, taken=taken, npc=npc)
        if r["d_valid"] and r["d_ready"]:
            q = pending.popleft()
            pc, inst, dest, *_ = actual.popleft()
            assert pc == q["pc"] == r["d_pc"], cycle
            op = inst & 127
            if op == 0x63:
                # BEQ x0,x0,+4 has no next-PC mismatch even when predicted not taken.
                taken = inst == 0x263 or dest != pc+4
                assert r["br_resolve"] and r["br_taken"] == taken
                assert r["br_btb_hit"] == q["known"] and r["br_pred_taken"] == q["taken"]
                assert r["br_mispred"] == r["redirect"] == (dest != q["npc"])
                provider = q["provider"]
                assert provider == r["br_provider"] and q["index"] == r["br_index"]
                sources.add(provider)
                resolved = (resolved*2 + taken) & mask
                b = q["b"]
                base[b] = step(base[b], taken)
                if not tage:
                    ix = q["index"]
                    global_table[ix] = step(global_table[ix], taken)
                    if q["fast"] != q["alt"]:
                        chooser[b] = step(chooser[b], q["alt"] == taken)
                else:
                    if provider:
                        slot, tag = q["keys"][provider-1]
                        e = tagged[slot]
                        if e[0] == tag:
                            e[1] = step(e[1], taken, 7)
                            if q["final"] != q["alt"]:
                                e[2] = step(e[2], q["final"] == taken)
                    if q["final"] != taken:
                        longer = q["keys"][provider:]
                        for slot, tag in longer:
                            if slot in tagged and tagged[slot][0] == tag:
                                break
                            if slot not in tagged or not tagged[slot][2]:
                                tagged[slot] = [tag, 3+int(taken), 0]
                                break
                        else:
                            for slot, _ in longer:
                                tagged[slot][2] -= 1
                if taken:
                    btb[pc >> 2 & 511] = pc, dest, False
            elif op == 0x6f:
                assert r["jal_resolve"] and r["redirect"] == (dest != q["npc"])
                btb[pc >> 2 & 511] = pc, dest, True
            elif op == 0x67:
                assert r["jalr_resolve"] and r["redirect"]
                indirect += 1
        if kill:
            pending.clear()
            assert incoming is None
        if r["fence_state"] == 2:
            resolved = 0
            btb.clear()
        if incoming:
            pending.append(incoming)
    assert not actual and indirect == 12
    assert sources == set(range(5 if tage else 2)), sources
    assert bool(changes) == late and bool(bubbles) == (late and options == cache)
    print("PASS", kind, *ports, kib, "KiB", "late" if late else "fast", "overrides", changes, "bubbles", bubbles)


reference = run("reference", *cache)[1]
for kind in ["tage", "tournament"]:
    replay(kind, 1, False, cache)
    replay(kind, 4, True, cache)
    replay(kind, 8, True, ["--ysyx-icache"])
    replay(kind, 2, True, [])
# The reference above immediately applies every training update. A different
# bank schedule may stall fetches, but may never change what a query sees.
replay("tage", 4, True, cache, ["--bp-banks", "1", "--bp-wbuf", "4"])
replay("tage", 4, True, cache, ["--bp-banks", "2", "--bp-wbuf", "1"])
replay("tage", 4, True, cache, ["--bp-banks", "4", "--bp-wbuf", "2", "--bp-row-banks"])
replay("tage", 4, True, cache, ["--bp-banks", "2", "--bp-wbuf", "2", "--bp-xor-banks"])
for bad in (["--tage", "0"], ["--tournament", "3"], ["--tage", "16"], ["--tage", "1", "--ghr", "4"],
            ["--gshare", "--tournament", "2"], ["--bp-late"], ["--tage", "4", "--bp", "0"]):
    assert subprocess.run([*sim, *bad], capture_output=True).returncode != 0
