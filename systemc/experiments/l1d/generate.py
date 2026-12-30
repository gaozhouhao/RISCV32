"""Emit a concrete synchronous SRAM topology, plus identical-port RAM models."""
from pathlib import Path
from math import log2
import sys

TAGS = {32: (32, 32), 64: (64, 25), 128: (128, 32), 256: (256, 32), 512: (256, 32)}


def ram_name(depth, width):
    return f"fakeram45_{depth}x{width}"


def model(depth, width):
    name = ram_name(depth, width)
    return f"""\x60ifdef SYNTHESIS
(* blackbox *)
\x60endif
module {name}(input clk, ce_in, we_in, input [{int(log2(depth))-1}:0] addr_in,
    input [{width-1}:0] wd_in, w_mask_in, output reg [{width-1}:0] rd_out);
\x60ifndef SYNTHESIS
    reg [{width-1}:0] mem[0:{depth-1}];
    always @(posedge clk) begin
        if (ce_in && we_in)
            mem[addr_in] <= (mem[addr_in] & ~w_mask_in) | (wd_in & w_mask_in);
        if (ce_in && !we_in) rd_out <= mem[addr_in];
        else rd_out <= 'bx;
    end
\x60endif
endmodule
"""


def generate(kib, ways, out):
    sets = 1024*kib//64//ways
    assert ways in (2, 4, 8) and kib in (16, 32, 64)
    idx = int(log2(sets))
    td, tw = TAGS[sets]
    dd, dw = (256, 32) if sets == 32 else (512, 64)
    banks = sets*8//dd
    constants = dict(W=ways, S=idx, T=26-idx, TB=sets//td, TW=tw, TA=int(log2(td)),
                     DB=banks, DA=int(log2(dd)), DW=dw, TAG_RAM=ram_name(td, tw),
                     DATA_RAM=ram_name(dd, dw))
    top = Path("hit.v.in").read_text()
    for key, value in constants.items():
        top = top.replace("@"+key+"@", str(value))
    assert "@" not in top.replace("@(posedge clk)", "").replace("@*", "")
    out.mkdir(parents=True, exist_ok=True)
    (out/"hit.v").write_text(top)
    (out/"rams.v").write_text(model(td, tw)+model(dd, dw))
    return {ram_name(td, tw): (ways+1)*(sets//td),
            ram_name(dd, dw): ways*banks*(64//dw)}


if __name__ == "__main__":
    print(generate(int(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])))
