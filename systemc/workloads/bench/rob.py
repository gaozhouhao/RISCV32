"""Replay five fixed RV64IM images with and without the 16-entry shadow ROB."""
import argparse
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from run import OUT, PROGRAMS, build, measure, save

FLAGS = ["--tage", "4", "--bp-late", "--bp-banks", "2", "--bp-wbuf", "2", "--bp-xor-banks"]


def trial(name, baseline):
    original = measure((name, "jal_on"), predictor_flags=FLAGS, simulator=baseline)
    observed = measure((name, "jal_on"), predictor_flags=[*FLAGS, "--check-shadow-rob"])
    # The checked run also compares a second uninstrumented core every edge.
    for key, value in original.items():
        if observed[key] != value:
            raise ValueError(f"{name}: changed {key}: {value} -> {observed[key]}")
    r = observed
    if (r["rob_checked"] != r["retired"] or r["rob_peak"] > 16 or
            r["rob_start"] + r["rob_allocated"] !=
            r["rob_checked"] + r["rob_squashed"] + r["rob_live"] or
            not 0 <= r["rob_younger_ready"] <= r["rob_head_wait"] <= r["cycles"]):
        raise ValueError(f"{name}: ROB accounting mismatch")
    r.update(variant="shadow16", baseline_cycles=original["cycles"],
             checked_edges=original["full_cycles"], rob_average=r["rob_occupancy"]/r["cycles"])
    return r


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--reuse-images", action="store_true")
    parser.add_argument("--baseline", type=Path, help="optional previous simulator executable")
    args = parser.parse_args()
    baseline = args.baseline.resolve() if args.baseline else Path("build/rv64imsc")
    os.chdir(Path(__file__).resolve().parents[2])
    os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
    if not args.reuse_images:
        subprocess.run(["bash", "workloads/deps.sh", "bzip2"], check=True)
        for name in PROGRAMS:
            build(name)
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        rows = list(pool.map(lambda name: trial(name, baseline), PROGRAMS))
    save(OUT/"rob.csv", rows)
    print("PASS shadow ROB checks on", sum(int(r["checked_edges"]) for r in rows),
          "edges including startup and exit")
    for r in rows:
        print(r["program"], "ROI", r["cycles"], "cycles, average", round(r["rob_average"], 4),
              "peak", r["rob_peak"], "younger ready", r["rob_younger_ready"])


if __name__ == "__main__":
    main()
