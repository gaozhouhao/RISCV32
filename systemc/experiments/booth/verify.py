"""Optional second check with Icarus, sampling vectors from check.py."""
import os
import random
from check import inputs
import subprocess
import sys
from pathlib import Path

latency = int(sys.argv[1])
vectors = []
for v in inputs():
    flags = 2*v["sa"] + v["sb"]
    vectors.append(f"{flags:x}{v['a']:016x}{v['b']:016x}{v['product']:032x}")
random.Random(0xB007).shuffle(vectors)
vectors = vectors[:32]  # large mapped netlists run slowly in event simulation
Path("vectors.hex").write_text("\n".join(vectors)+"\n")
Path("tb.v").write_text("""
module tb;
localparam N = %d, L = %d;
reg [257:0] vectors[0:N-1];
integer t;
reg clk=0, sa, sb;
reg [63:0] a, b;
wire [127:0] product;
booth dut(clk,a,b,sa,sb,product);
initial begin
    $readmemh("vectors.hex",vectors);
    for(t=0;t<N+L;t=t+1) begin
        if(t<N) {sa,sb,a,b}=vectors[t][257:128];
        #5 clk=1;
        #1;
        if (t>=L && product !== vectors[t-L][127:0])
            $fatal(1, "vector %%h got %%h",vectors[t-L],product);
        #4 clk=0;
    end
    $display("PASS %%0d products, latency=%%0d, II=1", N, L);
end
endmodule
""" % (len(vectors), latency))
ivl = os.environ.get("IVL_DIR")
# Splitting the wide internal nets avoids re-evaluating a whole packed
# bus on every bit transition. No cell mapping or logic optimization.
subprocess.run(["yosys", "-q", "-p", "read_verilog mapped.v; splitnets; "
                "write_verilog -noattr -noexpr -nodec scalar.v"], check=True)
subprocess.run(["iverilog", *(["-B", ivl] if ivl else []), "-g2012", "-s", "tb",
                "-o", "test.vvp", "../cells.v", "scalar.v", "tb.v"], check=True)
subprocess.run(["vvp", *(["-M", ivl] if ivl else []), "test.vvp"], check=True)
