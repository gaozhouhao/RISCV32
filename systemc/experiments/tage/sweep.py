"""Synthesize a closed prediction read path with Nangate45 synchronous RAMs."""
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
L1 = ROOT.parent / "l1d"
sys.path.insert(0, str(L1))
from generate import model, ram_name

VENDOR = L1/"build/vendor"
LIB = VENDOR/"orfs.lib"
SHAPES = [(32,32), (128,32), (256,32), (512,64), (64,64)]
LOOP = """
    // Reject matches with an older unresolved instance of the same branch.
    reg [29:0] a, b, c;
    reg [2:0] live;
    always @(posedge clk) begin
        a <= pc_q; b <= a; c <= b;
        live <= redirect ? 0 : {live[1:0],!repair};
    end
    wire busy = (live[0] && a == pc_q) || (live[1] && b == pc_q) || (live[2] && c == pc_q);
    wire [63:0] lp;
    fakeram45_64x64 loop_ram(clk, 1'b1, 1'b0, pc[5:0], 64'b0, 64'b0, lp);
    wire use_loop = btb[53] && !busy && lp[43] && !lp[42] && (&lp[41:40]) &&
                    lp[39:24] == pc_q[21:6];
    wire final_dir = use_loop ? (lp[23:12] != lp[11:0]) : tagged_dir;
"""


def folded(bits, width):
    return '('+' ^ '.join(f"((hist & 32'h{(1<<bits)-1:x}) >> {i})"
                          for i in range(0, bits, width))+')'


def generate(k, late, loop, opt, out):
    w = (128*k).bit_length()-1
    base = ram_name(32*k, 32)
    depth, width = {1: (128,32), 4: (256,32), 8: (512,64)}[k]
    banks = []
    for i, n in enumerate((4,8,16,32)):
        addr = f'ix{i}' if k == 1 else f'ix{i}[{w-1}:1]'
        offset = '0' if k == 1 else f'(half{i} ? 14 : 0)'
        logic = f"""wire [{w-1}:0] ix{i} = pc ^ (pc >> {w}) ^ {folded(n,w)};
    wire [7:0] tag{i} = (pc >> {w}) ^ (pc >> 2) ^ {folded(n,8)} ^ (({folded(n,7)} & 127) << 1);
    reg [7:0] check{i};
    always @(posedge clk) check{i} <= tag{i};"""
        if opt:
            # Compute all XORs independently of late BTB hit and direction.
            logic = f"""wire [7:0] check{i} = (pc_q >> {w}) ^ (pc_q >> 2) ^ {folded(n,8).replace('hist','hist_q')} ^
                              (({folded(n,7).replace('hist','hist_q')} & 127) << 1);"""
            mux = []
            for name, word, h in [('seq','sequential','hist_q'),('nt','sequential','nt_h'),
                                  ('jump','target','hist_q'),('br','target','br_h'),
                                  ('retry','repair_pc','repair_hist'),('redir','restart_pc','restart_hist')]:
                logic += f"""
    (* keep *) wire [{w-1}:0] {name}{i} = {word} ^ ({word} >> {w}) ^ {folded(n,w).replace("hist",h)};"""
                mux.append(f"({{{w}{{sel_{name}}}}} & {name}{i})")
            logic += f"\n    wire [{w-1}:0] ix{i} = " + " | ".join(mux) + ";"
        banks.append(f"""
    {logic}
    reg half{i};
    always @(posedge clk) half{i} <= ix{i}[0];
    wire [{width-1}:0] row{i};
    {ram_name(depth,width)} bank{i}_ram(clk, 1'b1, 1'b0, {addr}, {width}'b0, {width}'b0, row{i});
    wire [13:0] e{i} = row{i} >> {offset};
    assign tags_hit[{i}] = e{i}[13] && e{i}[12:5] == check{i};
    assign choice[{i}] = e{i}[4];""")
    text = (ROOT/"path.v.in").read_text()
    if opt:
        text = text.replace('@TABLES@', """wire [31:0] nt_h = {hist_q[30:0],1'b0};
    wire [31:0] br_h = {hist_q[30:0],1'b1};
    wire normal = !redirect && !repair;
    wire sel_redir = redirect, sel_retry = repair && !redirect;
    wire sel_seq = normal && !hit;
    wire sel_jump = normal && hit && btb[51];
    wire sel_br = normal && conditional && primary;
    wire sel_nt = normal && conditional && !primary;
@TABLES@""")
    for key, value in dict(BASE=base, B=w+1, TABLES='\n'.join(banks),
                           LATE=late, LOOP=LOOP if loop else '    wire final_dir = tagged_dir;').items():
        text = text.replace(f"@{key}@", str(value))
    (out/"path.v").write_text(text)
    (out/"rams.v").write_text(''.join(model(*s) for s in SHAPES))


def directory(case):
    k, late, loop, opt = case
    return ROOT/f"build/k{k}_s{late+1}_l{loop}_o{opt}"


def run(case):
    k, late, loop, opt = case
    dest = directory(case)
    dest.mkdir(exist_ok=True, parents=True)
    generate(k, late, loop, opt, dest)
    (dest/"abc.constr").write_text("set_driving_cell BUF_X1\nset_load 5\n")
    (dest/"map.ys").write_text(f"""read_verilog -DSYNTHESIS rams.v path.v
synth -top predict_path -flatten -noabc
dfflibmap -liberty {LIB}
abc -exe yosys-abc -script {ROOT.parent}/booth/prefix.abc -liberty {LIB} -constr abc.constr -D 1000
clean
write_json mapped.json
""")
    (dest/"size.ys").write_text(f"""read_json sized.json
stat -liberty {LIB}
write_verilog -noattr -noexpr -nodec -simple-lhs gates.v
""")
    for name, cmd in [('synth', ['yosys','-Q','-s','map.ys']),
                      ('sizes', ['python3','../../size_cells.py',str(LIB)]),
                      ('area', ['yosys','-Q','-s','size.ys']),
                      ('sta', ['sta','-no_init','-exit','../../timing.tcl'])]:
        with (dest/f'{name}.log').open("w") as f:
            subprocess.run(cmd, cwd=dest, env=dict(os.environ, VENDOR=str(VENDOR)),
                           stdout=f, stderr=subprocess.STDOUT, check=True)
        if 'Error:' in (dest/f'{name}.log').read_text():
            raise ValueError(dest)
    print(dest.name, flush=True)


cases = [(k, s, l, opt) for k in (4,1,8) for s in (0,1) for l in (0,1) for opt in (0,1)]

if __name__ == "__main__":
    os.chdir(ROOT)
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(run,cases))
