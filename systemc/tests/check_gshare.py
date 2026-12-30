"""Replay accepted fetches independently and check Gshare at every edge."""
import csv
import os
import subprocess
from collections import deque
from pathlib import Path

os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
out = Path("build/gshare")
out.mkdir(exist_ok=True, parents=True)
subprocess.run(["bash", "tests/compile64.sh", out/"test", "tests/gshare64.S"], check=True)
sim = ["build/rv64imsc", out/"test.bin", "--max", "50000"]


def run(name, *flags):
    path = out/f"{name}.csv"
    result = subprocess.check_output([*sim, "--trace", path, *flags], text=True)
    assert result.startswith("PASS "), result
    stats = {k: int(v) for k, v in (item.split("=") for item in result.split()[1:]) if k != "IPC"}
    with path.open() as f:
        rows = [{k: int(v) for k, v in row.items()} for row in csv.DictReader(f)]
    commits = [tuple(r[k] for k in ("pc", "inst", "npc", "wen", "rd", "wdata"))
               for r in rows if r["commit"]]
    return rows, stats, commits


def replay(name, bits, size, *flags):
    rows, stats, commits = run(name, "--ghr", str(bits), "--pht", str(size), *flags)
    assert commits == reference
    pending, actual = deque(), deque(commits)
    btb, pht = {}, [1]*size
    mask, width = (1 << bits)-1, size.bit_length()-1
    resolved = errors = wrong_dir = returns = flushes = 0
    collisions = squashed = held = overlap = False
    for r in rows:
        cycle = r["cycle"]
        history = resolved
        predictions = [t for _, _, _, known, t, _ in pending if known]
        for t in predictions:
            history = (2*history + t) & mask
        assert len(pending) <= 3
        assert (r["ghr"], r["resolved_ghr"]) == (history, resolved), cycle
        overlap |= len(predictions) > 1
        held |= bool(predictions and r["d_valid"] and not r["d_ready"])
        # Sample before any update, including an update to this same index.
        incoming = None
        if r["if_accept"]:
            pc = r["fetch_pc"]
            index = (pc >> 2) % size
            for bit in range(bits):
                if history & (1 << bit):
                    index ^= 1 << (bit % width)
            assert r["pht_index"] == index, cycle
            tag, target, direct = btb.get(pc >> 2 & 511, (None, None, False))
            hit = tag == pc
            known = hit and not direct
            prediction = known and pht[index] >= 2
            npc = target if hit and (direct or prediction) else pc + 4
            assert r["prediction"] == npc, cycle
            incoming = pc, index, hit, known, prediction, npc
        if r["d_valid"] and r["d_ready"]:
            pc, index, hit, known, predicted, npc = pending.popleft()
            retired_pc, inst, dest, *_ = actual.popleft()
            assert pc == retired_pc == r["d_pc"], cycle
            op = inst & 127
            assert (r["br_resolve"], r["jal_resolve"], r["jalr_resolve"]) == (
                op == 0x63, op == 0x6f, op == 0x67)
            if op == 0x63:
                # The two BEQ x0,x0,+4 instructions are always taken.
                taken = inst == 0x263 or dest != pc + 4
                assert (r["br_index"], r["br_btb_hit"], r["br_taken"], r["br_pred_taken"]) == (
                    index, hit, taken, predicted), cycle
                assert r["br_mispred"] == r["redirect"] == (dest != npc)
                errors += dest != npc
                wrong_dir += taken != predicted
                resolved = (2*resolved + taken) & mask
                collisions |= incoming is not None and incoming[1] == index and incoming[3]
                pht[index] = min(3, max(0, pht[index] + (1 if taken else -1)))
                if taken:
                    btb[pc >> 2 & 511] = pc, dest, False
            if op == 0x6f:
                assert hit == r["jal_btb_hit"] and r["redirect"] == (dest != npc)
                btb[pc >> 2 & 511] = pc, dest, True
            if op == 0x67:
                assert not hit and r["redirect"]
                returns += 1
        if r["redirect"] or (r["commit"] and r["inst"] == 0x100f):
            squashed |= any(item[3] for item in pending)
            pending.clear()
            assert incoming is None
        if r["fence_state"] == 2:
            assert not pending
            btb.clear()
            resolved = 0
            flushes += 1
        if incoming:
            pending.append(incoming)
    assert not actual and returns == stats["returns"] == 12 and flushes == 1
    assert wrong_dir == stats["direction_misses"] > errors == stats["mispred"]
    if name == "alias":
        assert collisions and held and squashed and overlap
    print("PASS Gshare", name, bits, size, "cycles", len(rows), "mispred", errors)


cache = ("--cache", "--lines", "2048", "--l1d", "--dcache-mib", "1")
reference = run("baseline", *cache)[2]
replay("bimodal", 0, 512, *cache)
replay("alias", 12, 2, *cache)
replay("folded", 32, 64, *cache)
replay("wide", 8, 65536, "--ysyx-icache")
replay("direct", 4, 8)
for invalid in (("--pht", "0"), ("--pht", "3"), ("--pht", "131072"), ("--ghr", "33"),
                ("--ghr", "-1"), ("--gshare", "--bp", "0")):
    assert subprocess.run([*sim, *invalid], capture_output=True).returncode != 0
print("PASS Gshare argument checks, speculative recovery, FENCE.I, JALR and identical commits")
