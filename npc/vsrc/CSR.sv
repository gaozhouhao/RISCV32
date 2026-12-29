`include "params.vh"
module CSR(
    input               [11:0]  csr_addr,
    input                       csr_wen,
    input                       in_exception_valid,
    input               [31:0]  in_exception_cause,
    input                       in_mret_commit,
    input       reg     `NPC_WORD  pc,
    input                       clk,
    input                       reset,

    output      reg     `NPC_WORD  csr_rdata,
    input       reg     `NPC_WORD  csr_wdata,
    output      reg     `NPC_WORD  mtvec_data,
    output      reg     `NPC_WORD  mepc_data
);

reg     [31:0]      mcycle/* verilator public_flat_rd */;
reg     [31:0]      mcycleh/* verilator public_flat_rd */;

reg     `NPC_WORD   mstatus/* verilator public_flat_rd */; //0x300
reg     `NPC_WORD   mtvec/* verilator public_flat_rd */; //0x305
reg     `NPC_WORD   mepc/* verilator public_flat_rd */; //0x341
reg     `NPC_WORD   mcause/* verilator public_flat_rd */; //0x342


always @(*) begin
    mtvec_data = mtvec;
    mepc_data = mepc;
end


always @(*) begin
    case (csr_addr)
`ifdef NPC_RV64
        12'hB00: csr_rdata = {mcycleh, mcycle};
`else
        12'hB00: csr_rdata = mcycle;
        12'hB80: csr_rdata = mcycleh;
`endif
        12'hF11: csr_rdata = 'h79737978;
        12'hF12: csr_rdata = 'h17F4E2E;
        12'h300: csr_rdata = mstatus;
        12'h305: csr_rdata = mtvec;
        12'h341: csr_rdata = mepc;
        12'h342: csr_rdata = mcause;
        default: csr_rdata = '0;
    endcase
end


always @(posedge clk) begin
    if (reset) begin
        mstatus <= 'h1800;
        mtvec   <= '0;
        mepc    <= '0;
        mcause  <= '0;
    end
    else if(in_exception_valid) begin
        mepc <= pc;
        mcause <= `NPC_XLEN'(in_exception_cause);
        mstatus[7] <= mstatus[3];
        mstatus[3] <= 1'b0;
        mstatus[12:11] <= 2'b11;
    end
    else if (in_mret_commit) begin
        mstatus[3] <= mstatus[7];
        mstatus[7] <= 1'b1;
        mstatus[12:11] <= 2'b11;
    end
    else if(csr_wen) begin
        case (csr_addr)
`ifndef NPC_RV64
            12'hB00: mcycle <= csr_wdata;
            12'hB80: mcycleh <= csr_wdata;
`endif
            12'h300: mstatus <= csr_wdata;
            12'h305: mtvec <= csr_wdata;
            12'h341: mepc <= csr_wdata;
            12'h342: mcause <= csr_wdata;
            default: ;
        endcase
    end
`ifdef NPC_RV64
    if (reset)
        {mcycleh, mcycle} <= '0;
    else if (csr_wen && csr_addr == 12'hB00)
        {mcycleh, mcycle} <= csr_wdata;
    else
`endif
        {mcycleh, mcycle} <= {mcycleh, mcycle} + 1'b1;

end


endmodule
