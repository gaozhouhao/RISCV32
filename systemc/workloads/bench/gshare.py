"""Measure Gshare against the default 512-entry JAL-enabled BTB."""
import argparse
import csv
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from run import OUT, PROGRAMS, build, measure, save

HISTORY = (0, 4, 8, 12, 16, 20)
ENTRIES = (512, 2048, 4096, 8192, 16384, 32768)
INVARIANTS = ("binary_sha256", "retired", "full_retired", "loads", "stores", "branches",
              "jumps", "jal", "returns", "multiplies", "divides")


def cases():
    return [(0, 0)] + [(h, n) for n in ENTRIES for h in HISTORY]


def trial(task):
    name, h, n = task
    row = measure((name, "jal_on"), (h, n) if n else None)
    row.update(variant=f"h{h}_p{n}" if n else "baseline", ghr=h, pht=n,
               accuracy_pct=f"{100 * (1 - row['mispred'] / row['branches']):.6f}",
               direction_pct=f"{100 * (1 - row['direction_misses'] / row['branches']):.6f}")
    return row


def report():
    with (OUT / "gshare.csv").open() as f:
        data = list(csv.DictReader(f))
    index = {(r["program"], int(r["ghr"]), int(r["pht"])): r for r in data}
    if len(index) != len(data) or set(index) != {(p, h, n) for p in PROGRAMS for h, n in cases()}:
        raise ValueError("incomplete or duplicate Gshare grid")
    metrics = ("retired", "cycles", "branches", "mispred", "direction_misses", "btb_hits",
               "btb_hit_mispred", "jumps", "jal", "returns", "jal_redirects", "redirects",
               "branch_recovery", "jump_recovery", "misses", "refill")
    groups = {}
    for label in ("total", *PROGRAMS):
        rows = groups[label] = []
        for h, n in cases():
            programs = PROGRAMS if label == "total" else (label,)
            parts = [index[name, h, n] for name in programs]
            s = {key: sum(int(r[key]) for r in parts) for key in metrics}
            base = rows[0] if rows else s
            rows.append(dict(ghr=h, pht=n, **s, ipc=s["retired"]/s["cycles"],
                             ipc_gain_pct=100*(base["cycles"]/s["cycles"] - 1),
                             branch_mpki=1000*s["mispred"]/s["retired"],
                             accuracy_pct=100*(1 - s["mispred"]/s["branches"]),
                             direction_pct=100*(1 - s["direction_misses"]/s["branches"])))
    save(OUT / "gshare-total.csv", groups["total"])
    template = Path(__file__).with_suffix(".html").read_text()
    (OUT / "gshare.html").write_text(template.replace("__DATA__", json.dumps(groups)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--reuse-images", action="store_true")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()
    os.chdir(Path(__file__).resolve().parents[2])
    os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
    if args.report_only:
        report()
        return
    if not args.reuse_images:
        subprocess.run(["bash", "workloads/deps.sh", "bzip2"], check=True)
        for name in PROGRAMS:
            build(name)
    tasks = [(name, h, n) for h, n in cases() for name in PROGRAMS]
    baseline, rows = {}, []
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for row in pool.map(trial, tasks):
            name = row["program"]
            base = baseline.setdefault(name, row)
            for key in INVARIANTS:
                if row[key] != base[key]:
                    raise ValueError(f"{name} {row['variant']} changes {key}")
            row["ipc_gain_pct"] = f"{100 * (base['cycles'] / row['cycles'] - 1):.6f}"
            rows.append(row)
            if len(rows) % len(PROGRAMS) == 0:
                save(OUT / "gshare.csv", rows)
                print(f"Verified {len(rows)}/{len(tasks)} runs through {row['variant']}", flush=True)
    report()


if __name__ == "__main__":
    main()
