"""Reconstruct a single commit port from the previous edge, independently of W."""
import csv
import os
from pathlib import Path
import subprocess

os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
out = Path("build/commit")
out.mkdir(exist_ok=True, parents=True)
cache = ["--cache", "--lines", "2048"]
l1 = [*cache, "--l1d"]
sim = "build/rv64imsc"


def run(image, flags, variant, options):
    trace = out / f"{image}-{variant}.csv"
    output = subprocess.check_output([sim, out / f"{image}.bin", *flags, *options,
                                      "--trace", trace, "--max", "100000"], text=True)
    verdict = output.splitlines()[-1]
    assert verdict.startswith("PASS ")
    stats = dict(x.split("=") for x in verdict.split()[1:])
    with trace.open() as f:
        rows = [{k: int(v) for k, v in row.items()} for row in csv.DictReader(f)]
    arch = ("pc", "inst", "npc", "wen", "rd", "wdata", "mmio", "ebreak",
            "mstatus", "mtvec", "mepc", "mcause")
    commits = []
    for i, r in enumerate(rows):
        if not r["commit"]:
            continue
        # mcycle is time-dependent. W samples at retirement, whereas the
        # head CSR read completes one edge before its architectural write.
        counter = r["wen"] and r["inst"] & 0xfff0007f == 0xb0000073
        if counter:
            edge = i if variant == "w" else i - 1
            assert rows[edge]["rob_complete"] & r["rob_retire"]
            assert r["wdata"] == rows[edge - 1]["mcycle"]
        commits.append(tuple(None if counter and k == "wdata" else r[k] for k in arch))
    if image == "fill":
        assert output.splitlines()[0] == "K"
    if image in ("roi", "boundary"):
        roi = dict(x.split("=") for x in output.splitlines()[0].split()[1:])
        start, stop = [i for i, c in enumerate(commits) if c[1] in (0x6a102013, 0x6a202013)]
        body = commits[start+1:stop]
        signature = 0
        for c in body:
            for v in c[:6]:
                signature = ((signature ^ v) * 1099511628211) % (1 << 64)
        assert int(roi["commit_signature"]) == signature
        assert int(roi["retired_branches"]) == sum(c[1] & 127 == 0x63 for c in body)
        if image == "boundary":
            assert int(roi["branches"]) == (variant == "w")
            assert int(roi["retired_branches"]) == 0
    return commits, rows, stats


def replay(rows, width):
    queue = {}
    head = done = pending = tail = 0
    for r in rows:
        front = 1 << head
        # Only last cycle's registered Done is visible to selection.
        assert r["rob_retire"] == (done & front), r["cycle"]
        assert r["commit"] == bool(done & front)
        assert not r["rob_complete"] & (r["rob_retire"] | done)
        assert not pending & ~r["wb_request"]
        ordered = [bit for bit in queue if bit & r["wb_request"]]
        assert r["wb_grant"] == sum(ordered[:width])
        pending = sum(ordered[width:])
        assert pending == r["wb_denied"]
        assert r["rob_complete"] & r["wb_request"] == r["wb_grant"]
        if r["commit"]:
            pc, inst = queue.pop(front)
            assert (r["pc"], r["inst"]) == (pc, inst)
            assert bool(r["rd"]) == bool(r["wen"])
            assert not (r["wen"] and r["rd"] != (inst >> 7) & 31)
            head = (head + 1) % 16
        if r["rob_squash"]:
            assert r["commit"] and r["redirect"] and not r["rob_issue"]
            assert sum(queue) == r["rob_squash"]
            queue.clear()
            tail = head
        if r["rob_lsu_start"]:
            bit = r["rob_lsu_start"]
            assert queue[bit][1] & 127 in (3, 35, 15)
            if not r["dc_access"]:  # direct bus, MMIO, FENCE.I
                assert bit == 1 << head
        if r["rob_store_write"]:
            bit = r["rob_store_write"]
            assert queue[bit][1] & 127 == 35
            for older in queue:
                if older == bit:
                    break
                assert older & (done | r["rob_complete"])
        done = (done & ~r["rob_retire"]) | r["rob_complete"]
        assert not done & ~sum(queue)
        if r["rob_alloc"]:
            assert len(queue) < 16 and (1 << tail) not in queue
            assert r["rob_alloc"] == 1 << tail
            queue[1 << tail] = r["f_pc"], r["rob_alloc_inst"]
            tail = (tail + 1) % 16
        assert (head, tail, done, sum(queue), len(queue)) == tuple(
            r["rob_" + k] for k in ("head", "tail", "done", "valid", "count"))
        assert not pending & ~sum(queue)
    assert not (queue or done or pending)


def check(name, source, flags):
    subprocess.run(["bash", "tests/compile64.sh", out/name, "-march=rv64im_zicsr_zifencei",
                    f"tests/{source}.S"], check=True)
    original, old, _ = run(name, flags, "w", ["--rob-wb", "2"])
    for width in (2, 1, 3):
        options = ["--rob-commit"]
        if width != 2:
            options += ["--rob-wb", str(width)]
        commits, rows, stats = run(name, flags, f"head{width}", options)
        assert stats["rob_commit"] == "1" and int(stats["wb_ports"]) == width
        assert int(stats["rob_checked"]) == len(commits) == len(original)
        assert commits == original, (name, width, next(
            (a, b) for a, b in zip(commits, original) if a != b))
        replay(rows, width)
        if name == "fill":
            assert int(stats["rob_peak"]) == 16 and int(stats["rob_full_stalls"])
            assert any(r["rob_retire"] & r["rob_alloc"] for r in rows)
            assert int(stats["rob_detached_raw"])
            pc = 0x8000000c  # add t2, t0, t1
            def latency(trace):
                issue = next(r for r in trace if r["d_pc"] == pc and r["rob_issue"])
                assert issue["rob_issue"] & issue["rob_complete"]
                return next(r["cycle"] for r in trace if r["pc"] == pc) - issue["cycle"]
            assert latency(rows) == 1 and latency(old) == 2
        if name == "burst":
            assert any(r["wb_request"].bit_count() == 3 and r["mul_done_pc"]
                       and r["div_done_pc"] for r in rows)
            assert bool(int(stats["wb_deferrals"])) == (width < 3)
        if name == "fault":
            assert any(r["rob_squash"] for r in rows)
        if name == "stream":
            assert any(a["rob_store_write"] and b["dc_hit"]
                       for a, b in zip(rows, rows[1:]))
    print("PASS", name, "1/2/3 ports,", len(original), "checked commits")


check("fill", "commit64", [*l1, "--memory", "dram", "--latency", "80"])
check("burst", "rob_wb64", l1)
check("fault", "fault64", l1)
check("muldiv", "m_pipeline", [])
check("split", "wide64", [*cache, "--split-store", "--latency", "8"])
check("fence", "flow64", [*l1, "--latency", "8"])
check("roi", "interval64", [*cache, "--dcache", "--memory", "dram", "--roi"])
check("boundary", "commit_boundary64", [*l1, "--roi"])
check("stream", "l1d64", [*l1, "--ram-mib", "64", "--memory", "dram",
                           "--tage", "4", "--bp-late", "--bp-banks", "2",
                           "--bp-wbuf", "2", "--bp-xor-banks"])
for flag in ("--shadow-rob", "--check-shadow-rob"):
    assert subprocess.run([sim, out/"burst.bin", "--rob-commit", flag],
                          capture_output=True).returncode == 4
