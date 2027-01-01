"""Run the same binaries with one parameter changed per column."""
import argparse
import bz2
import csv
import hashlib
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from build import OUT, build
from report import write_report

BASE = dict(lines=2048, bp=32, latency=40, dc_latency=8, dcache_mib=4)
CASES = {
    "base": {},
    "dc4": dict(dc_latency=4),
    "bp512": dict(bp=512),
    "ic64": dict(lines=4096),
    "read20": dict(latency=20),
    "dc1m": dict(dcache_mib=1),
}
BTB_CASES = {f"btb{n}": dict(bp=n) for n in (32, 128, 256, 512, 1024, 2048)}
JAL_CASES = {"jal_off": dict(bp=512), "jal_on": dict(bp=512)}
PROGRAMS = ("bzip2", "sjeng", "glpk", "lua", "x264")
ISSUE = ("issue", "refill", "front", "branch_recovery", "jump_recovery",
         "queue_mem", "queue_ex", "load_raw", "md_raw", "div_busy", "other")


def values(line):
    return dict(item.split("=") for item in line.decode().split()[1:])


def measure(task, gshare=None, *, predictor_flags=(), simulator="build/rv64imsc"):
    name, variant = task
    path = OUT / name
    hierarchy = variant not in CASES
    changes = {**CASES, **BTB_CASES, **JAL_CASES, "l1d": {}, "l1d-blocking": {}}
    config = {**BASE, **changes[variant]}
    args = [simulator, path/"run.bin", "--roi", "--cache", "--memory", "dram",
            "--ram-mib", "64", "--max", "500000000"]
    for key, value in config.items():
        args += ["--"+key.replace("_", "-"), str(value)]
    if hierarchy:
        args.append("--l1d-blocking" if variant == "l1d-blocking" else "--l1d")
    # Keep all previous experiments on their original conditional-only BTB.
    if variant != "jal_on":
        args.append("--no-jal-btb")
    if gshare is not None:
        history, entries = gshare
        args += ["--gshare", "--ghr", str(history), "--pht", str(entries)]
    args.extend(predictor_flags)
    raw = subprocess.check_output(args)
    region, _, rest = raw.partition(b"\n")
    uart, _, verdict = rest.removesuffix(b"\n").rpartition(b"\n")
    if not region.startswith(b"ROI ") or not verdict.startswith(b"PASS "):
        raise ValueError(f"{task} invalid simulator output")
    if name == "bzip2":
        payload = (path/"inp.in").read_bytes()
        compressed = bz2.compress(payload, compresslevel=1)
        expected = b"".join(b"\xff\x01"+bytes([c]) for c in compressed)
        expected += f"bzip2 {len(payload)} -> {len(compressed)} -> {len(payload)}\n".encode()
    else:
        expected = (path/"expected").read_bytes()
    if uart != expected:
        raise ValueError(f"{task} output mismatch against native execution")
    s = {k: int(v) for k, v in values(region).items()}
    cycles, count = s["cycles"], s["retired"]
    if (sum(s[k] for k in ISSUE) != cycles or s["dc_busy"] + s["lsu_other"] + count > cycles
            or (not hierarchy and s["dc_lookup"] != config["dc_latency"] * (s["dc_hits"] + s["dc_misses"]))
            or (hierarchy and (s["l2_hits"] + s["l2_misses"] != s["dc_misses"]
                or s["l2_wb_hits"] + s["l2_wb_misses"] != s["dc_writebacks"]
                or s["l2_misses"] != s["l2_refills"] or s["dc_misses"] != s["dc_refills"]
                or s["dc_busy"] > s["l1_active"] or s["l1_active"] > cycles))
            or s["dc_hits"] + s["dc_misses"] != s["loads"] + s["stores"]):
        raise ValueError(f"{task} interval accounting mismatch")
    if not (0 <= s["btb_hit_mispred"] <= s["btb_hits"] <= s["branches"]
            and 0 <= s["mispred"]-s["btb_hit_mispred"] <= s["branches"]-s["btb_hits"]
            and s["jal"] + s["returns"] <= s["jumps"]):
        raise ValueError(f"{task} branch accounting mismatch")
    if variant in JAL_CASES:
        if not (s["redirects"] == s["mispred"] + s["jal_redirects"] + s["jumps"] - s["jal"]
                and s["jal_btb_hits"] + s["jal_redirects"] <= s["jal"]
                and (variant == "jal_on" or s["jal_redirects"] == s["jal"])):
            raise ValueError(f"{task} jump accounting mismatch")
    full = values(verdict)
    ipc = count/cycles
    label = variant if gshare is None else f"h{history}_p{entries}"
    print(f"{name:6s} {label:6s} {count:9d} inst {cycles:9d} cycles {ipc:.5f} IPC OK", flush=True)
    return dict(program=name, variant=variant, ipc=f"{ipc:.7f}", **s,
                i_mpki=f"{1000*s['misses']/count:.4f}", d_mpki=f"{1000*s['dc_misses']/count:.4f}",
                branch_mpki=f"{1000*s['mispred']/count:.4f}",
                full_cycles=full["cycles"], full_retired=full["retired"], full_ipc=full["IPC"],
                **config, binary_sha256=hashlib.sha256((path/"run.bin").read_bytes()).hexdigest())


def save(path, rows):
    with path.open("w", newline="") as f:
        table = csv.DictWriter(f, fieldnames=rows[0].keys())
        table.writeheader()
        table.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=3)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--base-only", action="store_true")
    mode.add_argument("--l1d", action="store_true")
    mode.add_argument("--btb", action="store_true")
    mode.add_argument("--jal", action="store_true")
    parser.add_argument("--reuse-images", action="store_true")
    args = parser.parse_args()
    os.chdir(Path(__file__).resolve().parents[2])
    os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
    if not args.reuse_images:
        subprocess.run(["bash", "workloads/deps.sh", "bzip2"], check=True)
        for name in PROGRAMS:
            build(name)
    cases = ["base"] if args.base_only else list(CASES)
    if args.l1d:
        cases = ["base", "l1d-blocking", "l1d"]
    if args.btb:
        cases = list(BTB_CASES)
    if args.jal:
        cases = list(JAL_CASES)
    tasks = [(name, variant) for variant in cases for name in PROGRAMS]
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        rows = list(pool.map(measure, tasks))
    comparison = []
    for name in PROGRAMS:
        subset = [r for r in rows if r["program"] == name]
        base = subset[0]
        for key in ("binary_sha256", "retired", "loads", "stores", "full_retired"):
            if len({r[key] for r in subset}) != 1:
                raise ValueError(f"{name} inconsistent {key}")
        if args.btb or args.jal:
            for key in ("branches", "jumps", "jal", "returns"):
                if len({r[key] for r in subset}) != 1:
                    raise ValueError(f"{name} inconsistent {key}")
        gain = {r["variant"]+"_pct": round(100*(base["cycles"]/r["cycles"]-1), 3)
                for r in subset[1:]}
        comparison.append(dict(program=name, ipc=base["ipc"], **gain))
    if args.jal:
        save(OUT / "jal.csv", rows)
        save(OUT / "jal-speedup.csv", comparison)
        write_report(jal=True)
        return
    if args.btb:
        save(OUT / "btb.csv", rows)
        save(OUT / "btb-speedup.csv", comparison)
        write_report(btb=True)
        return
    if args.l1d:
        save(OUT / "l1d.csv", rows)
        save(OUT / "l1d-speedup.csv", comparison)
        write_report(l1d=True)
        return
    save(OUT / ("base.csv" if args.base_only else "runs.csv"), rows)
    if not args.base_only:
        save(OUT / "speedup.csv", comparison)
        write_report()


if __name__ == "__main__":
    main()
