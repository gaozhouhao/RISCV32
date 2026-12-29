`include "params.vh"
module ALU(
    input  `NPC_WORD alu_src1,
    input  `NPC_WORD alu_src2,
    input  [3:0]     alu_op,
    input  `NPC_WORD src1_data,
    input  `NPC_WORD src2_data,
    output reg `NPC_WORD alu_result,
    output [3:0]     alu_flags
);

localparam int MSB = `NPC_XLEN - 1;
localparam int SHAMT = $clog2(`NPC_XLEN);
wire [SHAMT-1:0] shift = alu_src2[SHAMT-1:0];

// Branch comparison uses the register operands even when the ALU adds PC+imm.
wire `NPC_WORD diff = src1_data - src2_data;
assign alu_flags[`ALU_FLAG_ZERO] = (diff == '0);
assign alu_flags[`ALU_FLAG_NEGATIVE] = diff[MSB];
assign alu_flags[`ALU_FLAG_NOBORROW] = (src1_data >= src2_data);
assign alu_flags[`ALU_FLAG_OVERFLOW] =
    (src1_data[MSB] ^ src2_data[MSB]) & (src1_data[MSB] ^ diff[MSB]);

`ifdef NPC_RV64
function automatic [63:0] sext32(input [31:0] value);
    sext32 = {{32{value[31]}}, value};
endfunction
`endif

always @(*) begin
    case (alu_op)
        `NPC_ALU_ADD:  alu_result = alu_src1 + alu_src2;
        `NPC_ALU_SUB:  alu_result = alu_src1 - alu_src2;
        `NPC_ALU_AND:  alu_result = alu_src1 & alu_src2;
        `NPC_ALU_OR:   alu_result = alu_src1 | alu_src2;
        `NPC_ALU_XOR:  alu_result = alu_src1 ^ alu_src2;
        `NPC_ALU_SLL:  alu_result = alu_src1 << shift;
        `NPC_ALU_SRL:  alu_result = alu_src1 >> shift;
        `NPC_ALU_SRA:  alu_result = $signed(alu_src1) >>> shift;
        `NPC_ALU_SLT:  alu_result = `NPC_XLEN'($signed(alu_src1) < $signed(alu_src2));
        `NPC_ALU_SLTU: alu_result = `NPC_XLEN'(alu_src1 < alu_src2);
`ifdef NPC_RV64
        // W operations truncate before shifting and sign extend before bypass.
        `NPC_ALU_ADDW: alu_result = sext32(alu_src1[31:0] + alu_src2[31:0]);
        `NPC_ALU_SUBW: alu_result = sext32(alu_src1[31:0] - alu_src2[31:0]);
        `NPC_ALU_SLLW: alu_result = sext32(alu_src1[31:0] << shift[4:0]);
        `NPC_ALU_SRLW: alu_result = sext32(alu_src1[31:0] >> shift[4:0]);
        `NPC_ALU_SRAW: alu_result = sext32($signed(alu_src1[31:0]) >>> shift[4:0]);
`endif
        default: alu_result = 'hffff;
    endcase
end
endmodule
