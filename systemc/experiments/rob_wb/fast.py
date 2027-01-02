"""Combine parallel prefix add/sub with shifts and one-hot result selection."""
import sys
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "booth/balance"))
from design import adder


def generate(path, arch):
    add = adder(arch)
    with path.open("w") as f, redirect_stdout(f):
        print("""module fast_alu(input [63:0] a,b, input [3:0] op, output [63:0] y);
    // Both LSBs are set, so bit 1 gets the carry-in for two's complement.
    wire [64:0] u = {a, 1'b1}, v = {~b, 1'b1};""")
        add("sum", "a", "b", 64)
        add("sub", "u", "v", 65)
        print("""    wire [63:0] diff = sub[64:1];
    wire [5:0] s = b[5:0];
    wire [4:0] w = b[4:0];
    wire [31:0] leftw = a[31:0] << w;
    wire [31:0] rightw = a[31:0] >> w;
    wire [31:0] arithw = $signed(a[31:0]) >>> w;
    wire signed_lt = (a[63] ^ b[63]) ? a[63] : diff[63];
    wire unsigned_lt = (a[63] ^ b[63]) ? b[63] : diff[63];
    wire [63:0] arith = $signed(a) >>> s;""")
        choices = ["sum", "diff", "a & b", "a | b", "a ^ b", "a << s", "a >> s",
                   "arith", "{63'b0,signed_lt}", "{63'b0,unsigned_lt}"]
        choices += ["{{32{" + name + "[31]}}, " + name + "[31:0]}" for name in
                    ("sum", "diff", "leftw", "rightw", "arithw")]
        choices.append("64'hffff")
        expressions = ["({64{op == 4'd%d}} & (%s))" % (i, expr)
                       for i, expr in enumerate(choices)]
        print("    assign y = " + " |\n        ".join(expressions) + ";\nendmodule")


if __name__ == "__main__":
    generate(Path("fast.v"), sys.argv[1])
