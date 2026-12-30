"""Compare direction predictors with equal table bits on five RV64IM workloads."""
import argparse
import csv
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from gshare import INVARIANTS
from run import OUT, PROGRAMS, build, measure, save


def cases():
    yield "baseline", 0, 1, ()
    for k in (4, 1, 8):
        yield "gshare", k, 1, ("--ghr", "12" if k == 1 else "16", "--pht", str(4096*k))
        for kind in ("tage", "tournament"):
            for stages in (1, 2):
                flags = ("--"+kind, str(k)) + (("--bp-late",) if stages == 2 else ())
                yield kind, k, stages, flags


def trial(task):
    program, (kind, k, stages, flags) = task
    row = measure((program, "jal_on"), predictor_flags=flags)
    row.update(variant=f"{kind}_{k}k_{stages}", predictor=kind, kib=k, stages=stages,
               accuracy_pct=100*(1-row["mispred"]/row["branches"]))
    if not 0 <= row["bp_bubbles"] <= row["bp_overrides"] or (stages == 1 and row["bp_overrides"]):
        raise ValueError(f"{task} invalid override count")
    return row


def summarize(rows, programs):
    metrics = ("cycles", "retired", "branches", "mispred", "direction_misses", "btb_hits",
               "btb_hit_mispred", "bp_overrides", "bp_bubbles", "redirects", "jal", "jumps",
               "jal_redirects", "branch_recovery", "jump_recovery", "refill", "misses")
    totals = []
    for kind, k, stages, _ in cases():
        group = [r for r in rows if (r["predictor"], r["kib"], r["stages"]) == (kind, k, stages)]
        if [r["program"] for r in group] != list(programs):
            raise ValueError("incomplete predictor sweep")
        s = {key: sum(r[key] for r in group) for key in metrics}
        s.update(predictor=kind, kib=k, stages=stages, variant=group[0]["variant"],
                 accuracy_pct=100*(1-s["mispred"]/s["branches"]),
                 ipc=s["retired"]/s["cycles"], branch_mpki=1000*s["mispred"]/s["retired"])
        totals.append(s)
        ref = next((r for r in totals if r["kib"] == k and r["predictor"] == "gshare"), totals[0])
        s.update(gain_pct=100*(totals[0]["cycles"]/s["cycles"]-1),
                 vs_gshare_pct=100*(ref["cycles"]/s["cycles"]-1))
    return totals


def report():
    with (OUT/"predictors.csv").open() as f:
        rows = [{k: int(v) if v.isdecimal() else v for k, v in row.items()}
                for row in csv.DictReader(f)]
    if len(rows) != len(PROGRAMS)*len(list(cases())):
        raise ValueError("missing or extra predictor rows")
    totals = summarize(rows, PROGRAMS)
    save(OUT/"predictors-total.csv", totals)
    names = {"gshare": "Gshare", "tournament": "Tournament", "tage": "TAGE 简化版"}
    tabs, panels, styles = [], [], []
    for i, label in enumerate(("五项合计", *PROGRAMS)):
        result = totals if i == 0 else summarize([r for r in rows if r["program"] == label], [label])
        tabs.append(f'<input type="radio" name="program" id="p{i}" {"checked" if not i else ""}>'
                    f'<label for="p{i}">{label}</label>')
        styles.append(f'#p{i}:checked ~ #panel{i} {{ display:block }}')
        b = result[0]
        panel = [f'<section id="panel{i}"><p>原预测器　准确率 {b["accuracy_pct"]:.3f}%　'
                 f'IPC {b["ipc"]:.5f}　提交 {b["retired"]:,} 条　条件分支 {b["branches"]:,} 条</p>']
        for k in sorted({r["kib"] for r in result if r["kib"]}):
            variants = [r for r in result if r["kib"] == k]
            fastest = min(r["cycles"] for r in variants)
            panel.append(f'<h2>{k} KiB</h2><div><table><thead><tr><th>方向预测</th><th>拍数</th>'
                         '<th>准确率</th><th>MPKI</th><th>IPC</th><th>比原预测器</th><th>比 Gshare</th>'
                         '<th>纠正次数</th><th>取指气泡</th></tr></thead><tbody>')
            for r in variants:
                delta = r["vs_gshare_pct"]
                color = "up" if delta > 0 else "down" if delta < 0 else ""
                panel.append(f'<tr class="{"best" if r["cycles"] == fastest else ""}">'
                             f'<td>{names[r["predictor"]]}</td><td>{r["stages"]}</td>'
                             f'<td>{r["accuracy_pct"]:.3f}%</td><td>{r["branch_mpki"]:.3f}</td>'
                             f'<td>{r["ipc"]:.5f}</td><td>{r["gain_pct"]:+.3f}%</td>'
                             f'<td class="{color}">{delta:+.3f}%</td>'
                             f'<td>{r["bp_overrides"]:,}</td><td>{r["bp_bubbles"]:,}</td></tr>')
            panel.append("</tbody></table></div>")
        panels.append("".join(panel)+"</section>")
    template = Path(__file__).with_suffix(".html").read_text()
    html = template.replace("/* PANELS */", "\n".join(styles)).replace("<!-- RESULTS -->", "\n".join(tabs+panels))
    (OUT/"predictors.html").write_text(html)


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
    tasks = [(p, case) for case in cases() for p in PROGRAMS]
    baseline, rows = {}, []
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for row in pool.map(trial, tasks):
            base = baseline.setdefault(row["program"], row)
            for key in INVARIANTS:
                if row[key] != base[key]:
                    raise ValueError(f"{row['program']} {row['variant']} changes {key}")
            row["gain_pct"] = 100*(base["cycles"]/row["cycles"]-1)
            rows.append(row)
            if len(rows) % len(PROGRAMS) == 0:
                save(OUT/"predictors.csv", rows)
                print(f"Verified {len(rows)}/{len(tasks)} through {row['variant']}", flush=True)
    report()


if __name__ == "__main__":
    main()
