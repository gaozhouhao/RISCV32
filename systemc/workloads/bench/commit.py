"""Compare W and head-selected retirement on the same dual-port RV64IM images."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess

from rob import FLAGS
from run import OUT, PROGRAMS, build, measure, save


def compare(name):
    flags = [*FLAGS, "--rob-wb", "2"]
    before = measure((name, "jal_on"), predictor_flags=flags)
    after = measure((name, "jal_on"), predictor_flags=[*flags, "--rob-commit"])
    # The markers are retired instructions. EX counters can include a
    # younger branch past the end marker when the old W path is longer.
    for key in ("binary_sha256", "retired", "full_retired", "loads", "stores",
                "retired_branches", "commit_signature"):
        if before[key] != after[key]:
            raise ValueError(f"{name}: changed {key}: {before[key]} -> {after[key]}")
    for r in (before, after):
        if (r["rob_checked"] != r["retired"] or r["rob_peak"] > 16 or
                r["rob_start"] + r["rob_allocated"] !=
                r["rob_live"] + r["rob_checked"] + r["rob_squashed"] or
                r["wb_ports"] != 2 or r["wb_writes"] > 2*r["cycles"] or
                r["wb_start"] + r["wb_produced"] != r["wb_pending"] + r["wb_writes"]):
            raise ValueError(f"{name}: inconsistent ROB or result counters")
    if after["rob_commit"] != 1:
        raise ValueError("expected head retirement")
    row = dict(program=name, retired=after["retired"], w_cycles=before["cycles"],
               head_cycles=after["cycles"], saved=before["cycles"]-after["cycles"],
               w_ipc=before["ipc"], head_ipc=after["ipc"],
               ipc_change_pct=100*(before["cycles"]/after["cycles"]-1),
               binary_sha256=after["binary_sha256"], commit_signature=after["commit_signature"],
               retired_branches=after["retired_branches"], w_resolved=before["branches"],
               head_resolved=after["branches"])
    for key in ("rob_peak", "rob_direct", "rob_full_stalls", "rob_ordered_stalls",
                "rob_detached_raw", "rob_head_wait", "rob_younger_ready", "wb_conflicts"):
        row[key] = after[key]
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--reuse-images", action="store_true")
    args = parser.parse_args()
    os.chdir(Path(__file__).resolve().parents[2])
    os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
    if not args.reuse_images:
        subprocess.run(["bash", "workloads/deps.sh", "bzip2"], check=True)
        for name in PROGRAMS:
            build(name)
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        rows = list(pool.map(compare, PROGRAMS))
    save(OUT/"commit.csv", rows)
    retired, old, new = (sum(r[k] for r in rows) for k in ("retired", "w_cycles", "head_cycles"))
    print(f"PASS {retired} instructions, W {old} cycles ({retired/old:.6f} IPC), "
          f"head {new} cycles ({retired/new:.6f} IPC), {old-new} cycles saved")


if __name__ == "__main__":
    main()
