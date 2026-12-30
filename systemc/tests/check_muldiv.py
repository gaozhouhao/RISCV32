"""Check issue, bypass, completion and ordered WB on the actual SystemC traces."""
import csv
from pathlib import Path
import random
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments/divider"))
from vectors import MASK, reference


def rows(path):
    with path.open() as stream:
        for row in csv.DictReader(stream):
            yield {k: int(v) for k, v in row.items()}


def pipeline(directory, mode):
    symbols = {}
    for line in (directory/"pipeline.sym").read_text().splitlines():
        address, _, name = line.split()
        symbols[name] = int(address, 16)
    trace = list(rows(directory/(mode+".csv")))
    issue = {r["d_pc"]: r["cycle"] for r in trace if r["d_valid"] and r["d_ready"]}
    commit = {r["pc"]: r["cycle"] for r in trace if r["commit"]}
    done = {r[key]: r["cycle"] for r in trace
            for key in ("mul_done_pc", "div_done_pc") if r[key]}
    assert symbols["wrong_path"] not in issue
    assert len(done) == 21
    for pc, cycle in done.items():
        assert cycle == issue[pc] + trace[issue[pc]-1]["m_latency"]
        assert commit[pc] > cycle
    old, mul, add = (symbols[x] for x in ("older", "overlap", "forward"))
    assert issue[old] < issue[mul] < done[mul] <= issue[add] < done[old]
    assert commit[old] < commit[mul] < commit[add]
    assert issue[symbols["first_mul"]] == done[symbols["producer"]]
    assert issue[symbols["second_mul"]] == issue[symbols["first_mul"]] + 1
    assert done[symbols["second_mul"]] == done[symbols["first_mul"]] + 1
    assert commit[symbols["second_mul"]] == commit[symbols["first_mul"]] + 1
    assert issue[symbols["raw_add"]] == done[symbols["raw_mul"]]
    assert issue[symbols["divide_b"]] == done[symbols["divide_a"]]
    assert any(r["div_stall"] for r in trace)
    assert any(r["raw_stall"] and r["d_pc"] == symbols["raw_add"] for r in trace)
    if mode == "direct":
        assert any(r["full_stall"] and r["ex_count"] == 4 and r["d_pc"] == symbols["blocked"]
                   for r in trace)
        assert issue[symbols["blocked"]] == done[old]
        assert done[symbols["dual_div"]] == done[symbols["dual_mul"]]
    else:
        assert done[symbols["behind_load"]] < commit[symbols["slow_load"]]
        assert not trace[done[symbols["behind_load"]]-1]["x_ready"]
    for name in ("older", "overlap", "first_mul", "second_mul", "behind_load"):
        pc = symbols[name]
        print(f"{mode} {name}: issue={issue[pc]} done={done[pc]} WB={commit[pc]}")


def cases():
    # Check every opcode against integer arithmetic, including W operands
    # whose upper bits disagree with bit 31. Force long and short quotients.
    edge = [0, 1, 2, 7, MASK, MASK-1, 1 << 63, (1 << 63)-1, 0x80000000,
            0xffffffff, 0x7423915680000000, 0x1357abcdffffffff]
    pairs = [(a, b) for a in edge for b in edge]
    pairs += [(1 << i, 3) for i in range(2, 64)]
    rng = random.Random(0x64d)
    pairs += [(rng.getrandbits(64), rng.getrandbits(64)) for _ in range(64)]
    for a, b in pairs:
        x = a - ((a >> 63) << 64)
        y = b - ((b >> 63) << 64)
        low = a*b & 0xffffffff
        yield a, b, [
            ("mul", a*b & MASK, 3),
            ("mulh", (x*y >> 64) & MASK, 3),
            ("mulhsu", (x*b >> 64) & MASK, 3),
            ("mulhu", (a*b >> 64) & MASK, 3),
            ("mulw", (low - ((low >> 31) << 32)) & MASK, 3),
        ]
        for w in (False, True):
            for signed in (False, True):
                q, r, delay = reference("r8-skip-hc", a, b, w, signed)
                suffix = ("" if signed else "u") + ("w" if w else "")
                yield a, b, [("div"+suffix, q, delay), ("rem"+suffix, r, delay)]


def arithmetic(directory):
    prefix = directory/"arithmetic"
    expected = []
    with prefix.with_suffix(".S").open("w") as asm:
        print(".globl _start\n_start:", file=asm)
        for a, b, ops in cases():
            print(f"li t0, {a:#x}\nli t1, {b:#x}", file=asm)
            for op, result, delay in ops:
                print(f"{op} t2, t0, t1", file=asm)
                expected.append((op, a, b, result, delay))
        print("li a0, 0\nebreak\nnop\nnop", file=asm)
    subprocess.run(["bash", "tests/compile64.sh", prefix, "-march=rv64im_zicsr_zifencei",
                    prefix.with_suffix(".S")], check=True)
    trace = prefix.with_suffix(".csv")
    subprocess.run(["build/rv64imsc", prefix.with_suffix(".bin"), "--trace", trace,
                    "--max", "200000"], check=True)
    accepted, completed, retired = {}, set(), 0
    for row in rows(trace):
        if row["mul_issue"] or row["div_issue"]:
            pc = row["d_pc"]
            ref = expected[len(accepted)]
            assert pc not in accepted and row["m_latency"] == ref[4], ref
            assert row["mul_issue"] == ref[0].startswith("mul")
            accepted[pc] = (ref, row["cycle"] + ref[4])
        for field in ("mul_done_pc", "div_done_pc"):
            pc = row[field]
            if pc:
                assert pc not in completed and row["cycle"] == accepted[pc][1], pc
                completed.add(pc)
        if row["commit"] and row["pc"] in accepted:
            pc = row["pc"]
            ref, ready = accepted[pc]
            assert ref == expected[retired] and pc in completed and row["cycle"] > ready
            assert row["wen"] and row["rd"] == 7 and row["wdata"] == ref[3], (ref, row)
            retired += 1
    assert retired == len(accepted) == len(completed) == len(expected)
    print(f"PASS {retired} RV64M results and latencies")


build = Path(sys.argv[1])
for config in ("direct", "cache"):
    pipeline(build, config)
arithmetic(build)
