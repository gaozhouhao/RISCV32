"""Collect paired timing results. Reject incomplete or inconsistent runs."""
import csv
import json
import re
import sys
from measure import BUILD, HERE, entry


def slack(path):
    return 1000 * entry(path, r"([-\d.]+)\s+slack \(")


def summarize(case, areas):
    base = BUILD / ("bal-" + case)
    count = int(entry(base/"synth.log", r"\n\s*DFF_X1\s+(\d+)\s*\n"))
    logic_area = entry(base/"synth.log", r"Chip area for module [^:]+:\s*([\d.]+)") - count*areas["DFF_X1"]
    latency = 1 if case.startswith("a") else 3
    for ff, work in (("DFF_X1", base), ("DFF_X2", base/"X2")):
        check = (work/"check.log").read_text()
        if not check.startswith("PASS ") or f"latency {latency}," not in check:
            raise RuntimeError(f"{work}: functional check missing")
        if (work/"drv.rpt").read_text().strip():
            raise RuntimeError(f"{work}: slew violation")
        if re.search("Error:|Warning:", (work/"sta.log").read_text()):
            raise RuntimeError(f"{work}: inspect STA log")
        stages = [1000 - slack(work/f"stage{i+1}.rpt") for i in range(latency)]
        path = work/"critical.rpt"
        period = 1000 - slack(path)
        if abs(max(stages)-period) > 0.02:
            raise RuntimeError(f"{work}: stage periods do not match worst path")
        cq = 1000*entry(path, r"([\d.]+)\s+[\d.]+\s+[v^] \S+/QN? \("+ff+r"\)")
        cap = entry(path, r"/QN? \("+ff+r"\)\n\s+\d+\s+([\d.]+)")
        setup = -1000*entry(path, r"([-\d.]+)\s+[-\d.]+\s+library setup time")
        fmt = lambda t: f"{t:.2f}"
        yield [case, ff, count, f"{logic_area:.3f}", f"{logic_area+count*areas[ff]:.3f}",
               *map(fmt, stages), *([""]*(3-latency)), fmt(period), fmt(1000-period),
               fmt(slack(work/"hold.rpt")), fmt(max(stages)-min(stages)), f"{cap:.3f}",
               fmt(cq), fmt(period-cq-setup), fmt(setup)]


def report(cases):
    with (BUILD/"dff.csv").open() as f:
        areas = {r["cell"]: float(r["area_um2"]) for r in csv.DictReader(f)}
    with (BUILD/"comparison.csv").open("w", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["case", "ff", "dffs", "logic_um2", "area_um2", "s1_ps", "s2_ps",
                      "s3_ps", "period_ps", "setup_slack_1GHz_ps", "hold_slack_ps",
                      "spread_ps", "launch_load_fF", "cq_ps", "logic_ps", "setup_ps"])
        for case in cases:
            for row in summarize(case, areas):
                out.writerow(row)
                print(f"{case:11} {row[1]}  {row[8]:>7} ps  {row[4]:>9} um^2")


def render_view():
    html = (HERE/"view.html.in").read_text()
    for filename, tag in (("comparison.csv", "__DATA__"), ("dff.csv", "__CELLS__")):
        with (BUILD/filename).open() as f:
            records = list(csv.DictReader(f))
        html = html.replace(tag, json.dumps(records, separators=(",", ":")))
    (BUILD/"balance.html").write_text(html)


if __name__ == "__main__":
    report(sys.argv[1:])
    render_view()
