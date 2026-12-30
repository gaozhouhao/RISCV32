"""Compare direct jump prediction, bypass, invalidation and aliasing by edge."""
import csv
import os
from pathlib import Path
import subprocess

os.environ["SYSTEMC_DISABLE_COPYRIGHT_MESSAGE"] = "1"
out = Path("build/jal")
out.mkdir(exist_ok=True, parents=True)
subprocess.run(["bash", "tests/compile64.sh", out/"test", "tests/jal64.S"], check=True)
nm = os.environ.get("CROSS_COMPILE", "riscv64-linux-gnu-") + "nm"
symbols = {row[2]: int(row[0], 16) for row in
           (line.split() for line in subprocess.check_output([nm, out/"test.elf"], text=True).splitlines())
           if len(row) == 3}


def run(name, *extra):
    trace = out/f"{name}.csv"
    args = ["build/rv64imsc", out/"test.bin", "--max", "50000", "--trace", trace, *extra]
    output = subprocess.check_output(args, text=True).strip()
    assert output.startswith("PASS "), output
    stats = dict(field.split("=") for field in output.split()[1:])
    with trace.open() as stream:
        rows = [{k: int(v) for k, v in row.items() if v != "0"} for row in csv.DictReader(stream)]
    direct = [r for r in rows if r.get("jal_resolve")]
    indirect = [r for r in rows if r.get("jalr_resolve")]
    assert len(indirect) == 13 and int(stats["returns"]) == 10
    assert all(r.get("redirect") and not r.get("jal_btb_hit") for r in indirect)
    assert len(direct) == int(stats["jal"]) == 20
    assert sum(r.get("jal_btb_hit", 0) for r in rows) == int(stats["jal_btb_hits"])
    assert sum(r.get("redirect", 0) for r in direct) == int(stats["jal_redirects"])
    assert all(r["d_valid"] and r["d_ready"] for r in direct+indirect)
    calls = [r for r in direct if r["d_pc"] == symbols["callsite"]]
    back = [r for r in direct if r["d_pc"] == symbols["back"]]
    assert len(calls) == 10 and len(back) == 8
    if name in ("baseline", "disabled", "alias"):
        assert not any(r.get("jal_btb_hit") for r in direct)
        if name != "alias":
            assert all(r.get("redirect") for r in direct)
    else:
        # FENCE.I clears both the unchanged jump and the patched call.
        assert [r.get("jal_btb_hit", 0) for r in calls] == [0]+[1]*7+[0,1]
        assert [r.get("jal_btb_hit", 0) for r in back] == [0]+[1]*6+[0]
        assert [r["target"] for r in calls if r.get("redirect")] == [symbols["first"], symbols["second"]]
        assert all(not r.get("redirect") for r in direct if r.get("jal_btb_hit"))
        assert not direct[-1].get("jal_btb_hit") and not direct[-1].get("redirect")
        assert int(stats["jal_redirects"]) == 5
    commits = [tuple(r.get(k, 0) for k in ("pc","inst","npc","wen","rd","wdata"))
               for r in rows if r.get("commit")]
    assert [r[2] for r in commits if r[0] == symbols["callsite"]] == (
        [symbols["first"]]*8 + [symbols["second"]]*2)
    print(name, "JAL hits", stats["jal_btb_hits"], "JAL redirects", stats["jal_redirects"])
    return commits


cache = ["--cache", "--lines", "2048", "--memory", "dram", "--l1d"]
reference = run("baseline", *cache, "--no-jal-btb")
for mode, options in (("pipeline", cache), ("disabled", ["--bp","0"]),
                      ("alias", ["--cache","--bp","1"]), ("ysyx", ["--ysyx-icache"]),
                      ("uncached", [])):
    assert run(mode, *options) == reference
print("PASS JAL cold/hot, link, FENCE.I patch, BTB conflicts, unchanged JALR and identical commits")
