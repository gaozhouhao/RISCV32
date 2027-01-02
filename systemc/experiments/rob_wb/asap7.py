"""Map the existing writeback experiment to the predictive ASAP7 7.5-track library."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
import csv
import gzip
import hashlib
import json
import re
import subprocess

from measure import name_registers
from run import BOOTH, BUILD, ROOT, rtl_args, run
from verify import verify

WORK = BUILD / "asap7"
DOC = ROOT / "asap7"
URL = ("https://raw.githubusercontent.com/The-OpenROAD-Project/"
       "OpenROAD-flow-scripts/master/flow/platforms/asap7/lib/NLDM")
CORNERS = {"TT": (0.70, 25), "SS": (0.63, 100), "FF": (0.77, 0)}
CASES = [(vt, case) for case in ("rtl-1", "hc-1", "split-2") for vt in ("RVT", "LVT")]


def fetch(line):
    sha, filename = line.split()
    src = WORK / filename
    if not src.exists():
        tmp = src.with_suffix(".part")
        subprocess.run(["curl", "-fsSL", "--retry", "3", "--max-time", "90",
                        f"{URL}/{filename}", "-o", tmp], check=True)
        if hashlib.sha256(tmp.read_bytes()).hexdigest() != sha:
            raise ValueError(f"Unexpected download: {filename}")
        tmp.replace(src)
    data = src.read_bytes()
    if hashlib.sha256(data).hexdigest() != sha:
        raise ValueError(f"Unexpected local file: {src}")
    if src.suffix == ".gz":
        src.with_suffix("").write_bytes(gzip.decompress(data))


def prepare():
    WORK.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(fetch, (DOC / "libraries.sha256").read_text().splitlines()))


@lru_cache(None)
def libs(vt, corner):
    result = {}
    voltage, temperature = CORNERS[corner]
    for group in ("AO", "OA", "INVBUF", "SIMPLE", "SEQ"):
        path, = WORK.glob(f"asap7sc7p5t_{group}_{vt}_{corner}_nldm_*.lib")
        with path.open() as f:
            header = f.read(7000)
        if ('time_unit : "1ps"' not in header or 'capacitive_load_unit (1,ff)' not in header
                or float(re.search(r"nom_voltage : ([\d.]+)", header)[1]) != voltage
                or float(re.search(r"nom_temperature : ([\d.]+)", header)[1]) != temperature):
            raise ValueError(path)
        result[group] = path
    return result


def synth(pair):
    vt, case = pair
    dest = WORK / vt / case
    args = rtl_args(case, dest)
    tt = libs(vt, "TT")
    comb = " ".join(f"-liberty {p}" for name, p in tt.items() if name != "SEQ")
    (dest / "abc.constr").write_text(f"set_driving_cell BUFx2_ASAP7_75t_{vt[0]}\nset_load 5\n")
    # Use the non-inverting positive-edge cell for consistent launch/capture labels.
    (dest / "map.ys").write_text(f"""read_verilog -sv {' '.join(args)}
synth -top wb -flatten -noabc
dfflibmap -dont_use DFFHQN* -liberty {tt['SEQ']}
abc -exe yosys-abc -script {BOOTH}/prefix.abc {comb} -constr abc.constr -D 1000
clean
write_json mapped.json
""")
    run(dest, "synth", "yosys", "-Q", "-s", "map.ys")
    print(vt, case, "mapped", flush=True)


@lru_cache(None)
def cell_data(vt, corner):
    areas, pins = {}, {}
    for path in libs(vt, corner).values():
        blocks = re.split(r"\n  cell \((\w+)\) \{", path.read_text())
        for cell, data in zip(blocks[1::2], blocks[2::2]):
            areas[cell] = float(re.search(r"\n\s*area : ([\d.]+)", data)[1])
            ports = re.split(r"\n    pin \((\w+)\) \{", data)
            for pin, desc in zip(ports[1::2], ports[2::2]):
                cap = re.search(r"\n      (max_capacitance|capacitance) : ([\d.]+)", desc)
                if cap:
                    pins[cell, pin] = (cap[1] == "max_capacitance", float(cap[2]))
    return areas, pins


def resize(cells, vt):
    # Use the Nangate45 fanout thresholds and ASAP7 drive strengths.
    areas, pins = cell_data(vt, "TT")
    loads = Counter(w for c in cells.values() for p, bits in c["connections"].items()
                    if not pins[c["type"], p][0] for w in bits)
    for c in cells.values():
        # ABC also sees the small hold buffer as a logic buffer. Both
        # have Y=A, but HB1 is a poor choice on data distribution trees.
        c["type"] = c["type"].replace("HB1xp67_", "BUFx2_")
        match = re.fullmatch(r"(\w+)x(\d*p?\d+)(_ASAP7_75t_\w)", c["type"])
        if not match or "Y" not in c["connections"]:
            continue
        fanout = loads[c["connections"]["Y"][0]]
        if fanout < 3:
            continue
        # NOR4 has only quarter and three-quarter strength variants.
        if fanout >= 6 and match[1] == "NOR4" and match[2] == "p25":
            c["type"] = f"NOR4xp75{match[3]}"
            continue
        strength = float(match[2].replace("p", "."))
        for size in ([4, 2, 1] if fanout >= 6 else [2, 1]):
            new = f"{match[1]}x{size}{match[3]}"
            if size > strength and new in areas:
                assert all((new, p) in pins for p in c["connections"])
                c["type"] = new
                break


def export(pair):
    vt, case = pair
    dest = WORK / vt / case
    net = json.loads((dest / "mapped.json").read_text())
    module = net["modules"]["wb"]
    cells = name_registers(module, case)
    resize(cells, vt)
    module["cells"] = cells
    (dest / "named.json").write_text(json.dumps(net))
    run(dest, "export", "yosys", "-Q", "-p",
        "read_json named.json; write_verilog -noattr -noexpr -nodec -simple-lhs gates.v")
    print(vt, case, "exported", flush=True)


def check_loads(module, vt, corner):
    areas, pins = cell_data(vt, corner)
    loads = Counter()
    drivers = {}
    area = 0.0
    for c in module["cells"].values():
        if c["type"] == "$scopeinfo":
            continue
        area += areas[c["type"]]
        for p, (w,) in c["connections"].items():
            driver, cap = pins[c["type"], p]
            if driver:
                drivers[w] = cap
            else:
                loads[w] += cap
    for p in module["ports"].values():
        if p["direction"] == "output":
            for w in p["bits"]:
                loads[w] += 5
    ratio = max(loads[w] / cap for w, cap in drivers.items())
    if ratio > 1:
        raise ValueError(f"{vt}/{corner} overloaded cell output: {ratio:.5f}")
    return round(area, 2), round(ratio, 4)


def time_case(item):
    vt, case, corner = item
    design = WORK / vt / case
    d = design / corner
    d.mkdir(exist_ok=True)
    link = d / "gates.v"
    if not link.exists():
        link.symlink_to("../gates.v")
    if not link.samefile(design / "gates.v"):
        raise ValueError(f"Unexpected netlist: {link}")
    files = " ".join(map(str, libs(vt, corner).values()))
    run(d, "sta", "env", "STAGES=" + case[-1], "CASE=" + case, "ASAP7_LIBS=" + files,
        "sta", "-no_init", "-exit", ROOT / "timing.tcl")
    if "Warning:" in (d / "sta.log").read_text():
        raise ValueError(f"Inspect STA log in {d}")

    def slack(name):
        text = (d / (name + ".rpt")).read_text()
        return round(float(re.search(r"(-?[\d.]+)\s+slack", text)[1]), 2)

    def ps(name):
        return round(1000 - slack(name), 2)

    path = (d / "critical.rpt").read_text().splitlines()
    violations = (d / "drv.rpt").read_text().count("VIOLATED")
    module = json.loads((design / "named.json").read_text())["modules"]["wb"]
    area, ratio = check_loads(module, vt, corner)
    voltage, temperature = CORNERS[corner]
    print(vt, case, corner, ps("critical"), "ps, hold", slack("hold"),
          "ps, drv", violations, "max load ratio", ratio, flush=True)
    return dict(vt=vt, case=case, corner=corner, voltage_V=voltage, temp_C=temperature,
                period_ps=ps("critical"), setup_ps=slack("critical"),
                guarded_setup_ps=slack("stress"), hold_ps=slack("hold"),
                alu_ps=ps("alu"), write_ps=ps("write"), older_ps=ps("older"),
                status_ps=ps("status"), read_ps=ps("read"), area_um2=area,
                max_load_fraction=ratio, violations=violations,
                start=path[0].split()[1], end=path[1].split()[1])


def timings():
    # Time identical gates at all three corners, without remapping.
    items = [(*pair, corner) for corner in ("SS", "TT", "FF") for pair in CASES]
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(time_case, items))
    if any(r["violations"] or r["hold_ps"] < 0 for r in rows):
        raise ValueError("Check transition, load or hold violations")
    with (DOC / "results.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def verify_case(pair):
    vt, case = pair
    d = WORK / vt / case
    verify(d, rtl_args(case, d), run)


def verify_all():
    for vt in ("RVT", "LVT"):
        cmds = "; ".join(f"read_liberty -ignore_miss_func {p}" for p in libs(vt, "TT").values())
        run(WORK / vt, "cells", "yosys", "-Q", "-p", cmds + "; write_verilog -noattr cells.v")
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(verify_case, CASES))


def build():
    prepare()
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(synth, CASES))
        list(pool.map(export, CASES))
    verify_all()
    timings()


if __name__ == "__main__":
    build()
