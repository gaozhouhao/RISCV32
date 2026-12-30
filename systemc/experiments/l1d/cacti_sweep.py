"""Independent analytical sensitivity test, not a source of STA timing arcs."""
import csv
from pathlib import Path
import re
import subprocess

here = Path.cwd()
tool = here / "build/vendor/cacti-1ffd8dfb10303d306ecd8d215320aea07651e878"
dest = here / "build/cacti"
dest.mkdir(exist_ok=True)
template = (tool/"cache.cfg").read_text()


def run(kib, ways, banks, device):
    # 32-bit byte addresses with 64 B lines. Charge a valid and dirty bit.
    tag = 32 - 6 - ((kib*16//ways).bit_length()-1) + 2
    config = template
    for prefix, value in {
        "-size (bytes)": kib*1024, "-associativity": ways, "-technology (u)": "0.045",
        "-output/input bus width": 64, "-tag size (b)": tag, "-UCA bank count": banks,
        "-operating temperature (K)": 300, "-Add ECC": '- "false"',
    }.items():
        config, n = re.subn("^"+re.escape(prefix)+" .*", prefix+" "+str(value), config, flags=re.M)
        assert n == 1
    config = (config.replace('"normal"', '"sequential"').replace('"ED^2"', '"NONE"')
              .replace("0:0:0:100:0", "100:0:0:0:0").replace('"Global_30"', '"default"')
              .replace("itrs-hp", "itrs-"+device))
    path = dest / f"{kib}k{ways}_b{banks}_{device}.cfg"
    path.write_text(config)
    text = subprocess.check_output(["./cacti", "-infile", str(path)], cwd=tool, text=True)
    path.with_suffix(".rpt").write_text(text)
    def scalar(label):
        return float(re.search(re.escape(label)+r"\s*:\s*([.0-9]+)", text).group(1))
    assert scalar("Tag size") == tag and scalar("Temperature") == 300
    assert scalar("Access mode") == 1 and scalar("Optimization target") == 0
    assert scalar("Data array cell type") == int(device=="lstp")
    h, w = re.search(r"Cache height x width \(mm\): ([.0-9]+) x ([.0-9]+)", text).groups()
    return dict(kib=kib, ways=ways, banks=banks, device=device, tag_bits=tag,
                tag_ns=scalar("Tag side (with Output driver) (ns)"),
                data_ns=scalar("Data side (with Output driver) (ns)"),
                access_ns=scalar("Access time (ns)"), cycle_ns=scalar("Cycle time (ns)"),
                footprint_mm2=round(float(h)*float(w), 6),
                read_nj=scalar("Total dynamic read energy per access (nJ)"))


if __name__ == "__main__":
    rows = [run(size, ways, banks, kind)
            for size in (16, 32, 64) for ways in (2, 4, 8)
            for banks in ((1, 2, 4) if (size, ways) == (32, 8) else (1,))
            for kind in ("hp", "lstp")]
    with open("build/cacti.csv", "w", newline="") as file:
        writer = csv.DictWriter(file, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
