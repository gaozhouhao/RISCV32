"""Compare bounded ROB write ports with the RV64IM shadow observer."""
import argparse
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from gshare import INVARIANTS
from rob import FLAGS
from run import OUT, PROGRAMS, build, measure, save


def trial(task, baseline):
    name, ports = task
    flags = ["--rob-wb", str(ports)] if ports else ["--shadow-rob"]
    sim = "build/rv64imsc" if ports else baseline
    r = measure((name, "jal_on"), predictor_flags=[*FLAGS, *flags], simulator=sim)
    r["variant"] = f"wb{ports}" if ports else "shadow"
    if r["rob_checked"] != r["retired"] or (r["rob_start"] + r["rob_allocated"] !=
            r["rob_live"] + r["rob_squashed"] + r["rob_checked"]):
        raise ValueError(f"{task}: inconsistent reservations")
    if ports:
        hist = [r[f"wb_new{i}"] for i in range(5)]
        if (r["wb_ports"] != ports or r["wb_writes"] > ports*r["cycles"]
                or r["wb_pending"] + r["wb_writes"] != r["wb_start"] + r["wb_produced"]
                or not r["wb_x_blocked"] <= r["wb_conflicts"] <= r["wb_deferrals"]
                or sum(hist) != r["cycles"] or sum(i*n for i,n in enumerate(hist)) != r["wb_produced"]):
            raise ValueError(f"{task}: inconsistent write port counts")
    return r


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--baseline", type=Path, help="optional previous shadow simulator")
    parser.add_argument("--reuse-images", action="store_true")
    args = parser.parse_args()
    baseline = args.baseline.resolve() if args.baseline else Path("build/rv64imsc")
    os.chdir(Path(__file__).resolve().parents[2])
    os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
    if not args.reuse_images:
        subprocess.run(["bash", "workloads/deps.sh", "bzip2"], check=True)
        for name in PROGRAMS:
            build(name)
    tasks = [(name, p) for p in range(4) for name in PROGRAMS]
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        rows = list(pool.map(lambda task: trial(task, baseline), tasks))
    refs = {r["program"]:r for r in rows if r["variant"] == "shadow"}
    cols = [key for key in rows[-1] if key.startswith("wb_")]
    for r in rows:
        ref = refs[r["program"]]
        for k in INVARIANTS:
            if r[k] != ref[k]:
                raise ValueError(f"{r['program']} {r['variant']} changed {k}")
        for k in cols:
            r.setdefault(k, "")
        r["extra_cycles"] = r["cycles"] - ref["cycles"]
        r["ipc_loss_pct"] = 100*(1-ref["cycles"]/r["cycles"])
    save(OUT/"rob-wb.csv", rows)
    totals = []
    for variant in ("shadow", "wb1", "wb2", "wb3"):
        group = [r for r in rows if r["variant"] == variant]
        t = {"variant": variant}
        for k in ["retired","cycles","extra_cycles","rob_checked","full_stalls",*cols]:
            t[k] = group[0][k] if k == "wb_ports" or group[0][k] == "" else sum(r[k] for r in group)
        totals.append(t)
        t["ipc"] = t["retired"]/t["cycles"]
        t["ipc_loss_pct"] = 100*(1-totals[0]["cycles"]/t["cycles"])
        print(variant, t["cycles"], "cycles", t["ipc"], "IPC", t["wb_conflicts"], "conflict cycles")
    save(OUT/"rob-wb-total.csv", totals)


if __name__ == "__main__":
    main()
