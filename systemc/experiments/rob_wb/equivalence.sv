// Compare all operands and opcodes at the ALU boundary. Arbitration is
// exercised separately against the cycle scoreboard on RTL and gates.
module equivalence(input clk, input [63:0] a,b, input [3:0] op, output mismatch);
    wire [63:0] gold, candidate;
    ALU reference(a,b,op,a,b,gold,);
`ifdef SPLIT
    wire sub = op == 1 || op == 8 || op == 9 || op == 11;
    split_alu trial(clk,a,b,op,sub,candidate);
`ifdef PIPE
    reg [63:0] prior;
    always @(posedge clk) prior <= gold;
    assign mismatch = prior != candidate;
`else
    assign mismatch = gold != candidate;
`endif
`else
    fast_alu trial(a,b,op,candidate);
    assign mismatch = gold != candidate;
`endif
endmodule
