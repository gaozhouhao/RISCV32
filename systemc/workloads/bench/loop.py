"""Paired RV64IM TAGE / loop-predictor runs, with a separate port sensitivity test."""
import argparse
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from gshare import INVARIANTS
from run import OUT, PROGRAMS, build, measure, save

# Direction KiB, prediction stages, shared read/write port, loop entries.
CASES = [(4, 2, 0, n) for n in (0, 64, 16, 256)] + [
    (k, s, p, n) for k, s, p in [(4, 2, 1), (1, 2, 0), (8, 2, 0), (4, 1, 0)] for n in (0, 64)]


def trial(task):
    name, (k, stages, shared, entries) = task
    flags = ["--tage", str(k)]
    if stages == 2:
        flags.append("--bp-late")
    if shared:
        flags.append("--bp-1rw")
    if entries:
        flags += ["--loop", str(entries)]
    r = measure((name, "jal_on"), predictor_flags=flags)
    r.update(variant=f"k{k}_s{stages}_p{shared}_l{entries}", kib=k, stages=stages,
             shared=shared, entries=entries, accuracy_pct=100*(1-r["mispred"]/r["branches"]))
    if not (r["loop_help"] + r["loop_hurt"] <= r["loop_uses"] <= r["btb_hits"]
            and r["loop_exits"] <= r["loop_uses"] and (entries or not r["loop_uses"])
            and (shared or not r["bp_port_stalls"]) and r["bp_bubbles"] <= r["bp_overrides"]):
        raise ValueError(f"{task} invalid loop or port counters")
    return r


def paired(r, ref):
    r["ipc_gain_pct"] = 100*(ref["cycles"]/r["cycles"] - 1)
    r["saved_cycles"] = ref["cycles"]-r["cycles"]
    r["saved_misses"] = ref["mispred"]-r["mispred"]


def summarize(rows):
    metrics = ("cycles", "retired", "branches", "mispred", "btb_hits", "jal", "jumps",
               "jal_redirects", "bp_overrides", "bp_bubbles", "bp_port_stalls",
               "loop_uses", "loop_exits", "loop_help", "loop_hurt", "branch_recovery",
               "refill", "misses", "front", "load_raw")
    totals, refs = [], {}
    for i, (k, stages, shared, entries) in enumerate(CASES):
        group = rows[i*len(PROGRAMS):(i+1)*len(PROGRAMS)]
        assert [r["program"] for r in group] == list(PROGRAMS)
        s = {field: sum(r[field] for r in group) for field in metrics}
        s.update(variant=group[0]["variant"], kib=k, stages=stages, shared=shared, entries=entries,
                 ipc=s["retired"]/s["cycles"], accuracy_pct=100*(1-s["mispred"]/s["branches"]),
                 mpki=1000*s["mispred"]/s["retired"])
        paired(s, refs.setdefault((k, stages, shared), s))
        totals.append(s)
    save(OUT/"loop-total.csv", totals)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reuse-images", action="store_true")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    os.chdir(Path(__file__).resolve().parents[2])
    os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
    if not args.reuse_images:
        subprocess.run(["bash", "workloads/deps.sh", "bzip2"], check=True)
        for name in PROGRAMS:
            build(name)
    tasks = [(name, case) for case in CASES for name in PROGRAMS]
    baselines, refs, rows = {}, {}, []
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for r in pool.map(trial, tasks):
            b = baselines.setdefault(r["program"], r)
            for key in INVARIANTS:
                if r[key] != b[key]:
                    raise ValueError(f"{r['program']} {r['variant']} changed {key}")
            paired(r, refs.setdefault((r["program"], r["kib"], r["stages"], r["shared"]), r))
            rows.append(r)
            if len(rows) % len(PROGRAMS) == 0:
                save(OUT/"loop.csv", rows)
                print(f"Verified {len(rows)}/{len(tasks)} through {r['variant']}", flush=True)
    summarize(rows)


if __name__ == "__main__":
    main()
