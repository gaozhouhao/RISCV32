"""Compare interleaved 1RW TAGE arrays to a read-before-write 1R1W reference."""
import argparse
import csv
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from gshare import INVARIANTS
from run import OUT, PROGRAMS, build, measure, save, values

BANKS = (1, 2, 4, 8)
DEPTHS = (0, 1, 2, 4, 8)
# (layout, banks per table, entries per table, skip unchanged updates)
CASES = [("reference", 0, 0, False), ("entry", 1, 0, False)]
CASES += [("entry", b, d, True) for d in DEPTHS for b in BANKS]
CASES += [("entry", 4, d, False) for d in (0, 2)]
CASES += [("row", 4, d, True) for d in (0, 2, 4)]
CASES += [("entry", 1, 2, False)]
CASES += [("entry", 2, d, False) for d in (0, 1, 2)]
CASES += [("row", 2, d, True) for d in (1, 2)]
CASES += [("xor", 2, d, True) for d in (0, 1, 2)]


def options(layout, banks, depth, elide):
    flags = ["--tage", "4", "--bp-late"]
    if banks:
        flags += ["--bp-banks", str(banks), "--bp-wbuf", str(depth)]
        if not elide:
            flags.append("--bp-no-elide")
        if layout in ("row", "xor"):
            flags.append(f"--bp-{layout}-banks")
    return flags


def identify(r, layout, banks, depth, elide):
    r.update(variant=f"{layout}_b{banks}_d{depth}_e{int(elide)}", layout=layout,
             banks=banks, depth=depth, elide=int(elide),
             accuracy_pct=100*(1-r["mispred"]/r["branches"]))
    if (r.get("bp_start_pending", 0) + r["bp_candidates"] !=
            r["bp_physical"] + r["bp_elided"] + r["bp_merged"] + r["bp_pending"]
            or r["bp_port_stalls"] > r["bp_conflicts"]
            or max(r.get("bp_start_pending", 0), r["bp_pending"]) > 5*depth
            or (not depth and (r["bp_forwarded"] or r["bp_merged"] or r["bp_occupancy"]))
            or (not elide and r["bp_elided"]) or r["loop_uses"]):
        raise ValueError(f"{r['program']} {r['variant']}: direction write accounting mismatch")
    return r


def trial(task):
    name, case = task
    return identify(measure((name, "jal_on"), predictor_flags=options(*case)), *case)


def compare(r, base):
    r["extra_cycles"] = r["cycles"]-base["cycles"]
    r["ipc_loss_pct"] = 100*(1-base["cycles"]/r["cycles"])


def stride():
    # Full run, no ROI markers. Keep synthetic traffic out of the totals.
    subprocess.run(["bash", "tests/compile64.sh", OUT/"stride", "tests/bank_stride64.S"], check=True)
    rows = []
    for case in CASES:
        raw = subprocess.check_output(["build/rv64imsc", OUT/"stride.bin", "--max", "50000",
                                       "--cache", "--lines", "2048", *options(*case)])
        if not raw.startswith(b"PASS "):
            raise ValueError(f"Failed stride test {case}")
        r = {k: int(v) for k, v in values(raw).items() if k != "IPC" and v.isdecimal()}
        r.update(program="8 B 步长压力测试", bp_start_pending=0, ipc=r["retired"]/r["cycles"])
        rows.append(identify(r, *case))
        if r["retired"] != rows[0]["retired"]:
            raise ValueError(f"Stride retirement mismatch {case}")
        compare(r, rows[0])
    save(OUT/"banks-stride.csv", rows)
    return rows


def read_csv(path):
    with path.open() as f:
        return [{k: v if k in ("layout", "variant", "program", "binary_sha256")
                 else int(v) if v.lstrip("-").isdecimal() else float(v)
                 for k, v in r.items()} for r in csv.DictReader(f)]


def summarize(rows, stress):
    metrics = ("cycles", "retired", "branches", "mispred", "btb_hits", "jal", "jumps",
               "jal_redirects", "bp_overrides", "bp_bubbles", "bp_port_stalls", "bp_conflicts",
               "bp_candidates", "bp_physical", "bp_elided", "bp_merged", "bp_forwarded",
               "bp_occupancy", "bp_start_pending", "bp_pending", "branch_recovery", "refill",
               "misses", "front", "load_raw")
    if len(rows) != len(CASES)*len(PROGRAMS):
        raise ValueError("Incomplete experiment")
    totals = []
    for i, (layout, banks, depth, elide) in enumerate(CASES):
        group = rows[i*len(PROGRAMS):(i+1)*len(PROGRAMS)]
        variant = f"{layout}_b{banks}_d{depth}_e{int(elide)}"
        if (any(r["variant"] != variant for r in group) or
                [r["program"] for r in group] != list(PROGRAMS)):
            raise ValueError(f"Expected {variant} for every workload")
        s = {field: sum(r[field] for r in group) for field in metrics}
        s.update(variant=group[0]["variant"], layout=layout, banks=banks, depth=depth,
                 elide=int(elide), ipc=s["retired"]/s["cycles"],
                 accuracy_pct=100*(1-s["mispred"]/s["branches"]))
        totals.append(s)
        compare(s, totals[0])
    save(OUT/"banks-total.csv", totals)
    # Keep only fields used by the portable report. Derive IPC from counts
    # for both fresh trials and the previously saved per-program CSV.
    data = {"合计": totals}
    for name in PROGRAMS:
        group = [{k: r[k] for k in totals[0] if k != "ipc"}
                 for r in rows if r["program"] == name]
        for r in group:
            r["ipc"] = r["retired"]/r["cycles"]
        data[name] = group
    if [r["variant"] for r in stress] != [r["variant"] for r in totals]:
        raise ValueError("Mismatched stride configurations")
    data[stress[0]["program"]] = stress
    template = Path(__file__).with_suffix(".html").read_text()
    (OUT/"banks.html").write_text(template.replace("__DATA__", json.dumps(data)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--reuse-images", action="store_true")
    parser.add_argument("--report-only", action="store_true", help="regenerate from banks.csv")
    args = parser.parse_args()
    os.chdir(Path(__file__).resolve().parents[2])
    os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
    if args.report_only:
        summarize(read_csv(OUT/"banks.csv"), read_csv(OUT/"banks-stride.csv"))
        return
    if not args.reuse_images:
        subprocess.run(["bash", "workloads/deps.sh", "bzip2"], check=True)
        for name in PROGRAMS:
            build(name)
    tasks = [(name, case) for case in CASES for name in PROGRAMS]
    refs, rows = {}, []
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for r in pool.map(trial, tasks):
            base = refs.setdefault(r["program"], r)
            for key in INVARIANTS:
                if base[key] != r[key]:
                    raise ValueError(f"{r['program']} {r['variant']} changed {key}")
            compare(r, base)
            rows.append(r)
            if len(rows) % len(PROGRAMS) == 0:
                save(OUT/"banks.csv", rows)
                print(f"Verified {len(rows)}/{len(tasks)} through {r['variant']}", flush=True)
    summarize(rows, stride())


if __name__ == "__main__":
    main()
