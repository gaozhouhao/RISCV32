"""Four-state zero-delay cross-check of a stream of mixed requests."""
import os
import random
import subprocess
from pathlib import Path

from vectors import MASK, patterns, reference

case = Path.cwd().name
data = [(MASK, 2, 0, 0), (1 << 63, MASK, 0, 1), (100, 7, 0, 1),
        (MASK-4, 0, 0, 1), (0x80000000, 0xffffffff, 1, 1),
        (0xff00ffff80000000, 1, 1, 0), (7, 10, 0, 0), (MASK, 3, 1, 0)]
data.extend(random.Random(45).sample(list(patterns()), 40))
rows = []
for a, b, word, signed in data:
    q, r, cycles = reference(case, a, b, word, signed)
    rows.append(f"{word*2+signed:x}{a:016x}{b:016x}{q:016x}{r:016x}{cycles:02x}")
Path("vectors.hex").write_text("\n".join(rows)+"\n")
Path("tb.v").write_text("""
module tb;
localparam N = %d;
reg [265:0] vectors[0:N-1];
integer i, t, due;
reg clk=0, reset=1, start=0, w, s;
reg [63:0] a, b, q, r;
reg [7:0] latency;
wire ready, valid;
wire [63:0] quotient, remainder;
divider dut(clk, reset, start, w, s, a, b, ready, valid, quotient, remainder);
initial begin
    $readmemh("vectors.hex", vectors);
    #5 clk=1;
    #5 clk=0;
    reset=0;
    i=0;
    due=0;
    for(t=0; t<=68*N+1; t=t+1) begin
        start=(i<N);
        if (start) {w,s,a,b} = vectors[i][265:136];
        #4;
        if (ready !== (t>=due)) $fatal(1,"ready edge %%0d",t);
        #1 clk=1;
        #1;
        if (valid !== (t==due && t!=0)) $fatal(1,"valid edge %%0d",t);
        if (valid && {quotient,remainder} !== {q,r})
            $fatal(1,"vector %%h got %%h %%h",vectors[i-1],quotient,remainder);
        if(t==due) begin
            if(i==N) begin
                #4 clk=0;
                #5 clk=1;
                #1;
                if(valid !== 0 || ready !== 1) $fatal(1,"idle");
                $display("PASS %%0d back-to-back requests",N);
                $finish;
            end
            {q,r,latency}=vectors[i][135:0];
            due=t+latency;
            i=i+1;
        end
        #4 clk=0;
    end
    $fatal(1,"timeout");
end
endmodule
""" % len(rows))
ivl = os.environ.get("IVL_DIR")
subprocess.run(["yosys", "-q", "-p", "read_verilog mapped.v; splitnets; "
                "write_verilog -noattr -noexpr -nodec scalar.v"], check=True)
subprocess.run(["iverilog", *(["-B", ivl] if ivl else []), "-g2012", "-s", "tb",
                "-o", "test.vvp", "../cells.v", "scalar.v", "tb.v"], check=True)
subprocess.run(["vvp", *(["-M", ivl] if ivl else []), "test.vvp"], check=True)
