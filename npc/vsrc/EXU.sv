`include "params.vh"
module EXU (
    input                       clk,
    input                       reset,
    input                       in_flush,
    input           `NPC_WORD   in_pc,
    input           `NPC_WORD   in_predicted_next_pc,
    input           [31:0]      in_inst,
    input   wire    [ 1:0]      in_wb_sel,
    input   wire    [ 1:0]      in_alu_src1_sel,
    input   reg     [ 1:0]      in_alu_src2_sel,
    input   reg     [ 3:0]      in_alu_op,
    input   reg                 in_rf_we,

    input                       in_exception_valid,
    input           [31:0]      in_exception_cause,

    input   reg                 in_is_load,
    input   reg                 in_is_store,
    input   reg                 in_is_branch,
    input   reg                 in_is_jalr,
    input   reg                 in_is_jal,
    input                       in_is_mret,
    input                       in_is_fencei,

    input                       in_csr_wen,
    input                       in_csr_op_sel,
    input           [11:0]      in_csr_addr,
    input   wire    `NPC_WORD   in_src1_data,
    input   wire    `NPC_WORD   in_src2_data,
    input                       in_uses_rs1,
    input                       in_uses_rs2,
    input   wire    [4:0]       in_rd,
    input   wire                in_lsu_pending_valid,
    input   wire    [ 4:0]      in_lsu_rd,
    input   wire                in_lsu_rf_we,
    input   wire                in_lsu_exception_valid,
    input   wire                in_wbu_valid,
    input   wire                in_wbu_rf_we,
    input   wire    [ 4:0]      in_wbu_rd,
    input   wire    `NPC_WORD   in_wbu_wdata,
    input   wire    `NPC_WORD   in_imm,
    input           `NPC_WORD   in_shamt,
    input   reg     [2:0]       in_branch_op,
    input   reg     [ 2:0]      in_load_size,
    input   reg     [ 2:0]      in_store_size,
    input                       in_valid,
    input                       in_ready,

    output  reg                 out_exception_valid,
    output  reg     [31:0]      out_exception_cause,
    output                      out_redirect_fire,
    output          `NPC_WORD   out_redirect_fire_pc,

    output  reg                 out_bp_update_en,
    output  reg     `NPC_WORD   out_bp_pc,
    output  reg     `NPC_WORD   out_bp_target,
    output  reg                 out_bp_taken,

    output  reg                 out_is_load,
    output  reg                 out_is_store,
    output  reg                 out_is_fencei,
    output  reg                 out_is_mret,
    output  reg     [ 1:0]      out_wb_sel,
    output  reg                 out_csr_wen,
    output  reg                 out_csr_op_sel,
    output  reg     [11:0]      out_csr_addr,
    output  reg     `NPC_WORD   out_src1_data,
    output          [ 2:0]      out_load_size,
    output          [ 2:0]      out_store_size,
    output  reg     `NPC_WORD   out_wb_data,
    output  reg     `NPC_WORD   out_store_data,
    output  reg     `NPC_WORD   out_mem_addr,
    output  reg     [31:0]      out_inst,
    output  reg     `NPC_WORD   out_pc,
    output  reg     `NPC_WORD   out_npc,

    output                      out_rf_we,
    output          [ 4:0]      out_rd,
    output          [ 4:0]      out_rf_raddr1,
    output          [ 4:0]      out_rf_raddr2,
    output                      out_ready,
    output                      out_valid
);

`ifdef VERILATOR
import perf_pkg::*;

always @(posedge clk) begin
    if (in_valid && out_ready) begin
        perf_event(PERF_EXU_DONE);
        if (in_is_branch) begin
            perf_event(PERF_BRANCH);
            if (branch_taken)
                perf_event(PERF_BRANCH_TAKEN);
        end
    end
end

    always @(posedge clk) begin
        if (!reset && exu_out_fire) begin
            // $display(
            //     "[PIPE] stage=EXU->LSU pc=%08x inst=%08x valid=%b ready=%b time=%0t",
            //     out_pc, out_inst, out_valid, in_ready, $time
            // );

            if (!out_exception_valid && ((out_pc == '0) || (out_inst == '0))) begin
                $error(
                    "[PIPE ERROR] stage=EXU->LSU pc=%08x inst=%08x valid=%b ready=%b time=%0t",
                    out_pc, out_inst, out_valid, in_ready, $time
                );
                $fatal(1);
            end
        end
    end

`endif

// Reject accesses the 32-bit physical bus cannot represent before
// truncating the address. In particular, never issue half of a bad SD.
`ifdef NPC_RV64
wire [2:0] align_mask = (3'b001 << in_inst[13:12]) - 1'b1;
wire unaligned = |(alu_result[2:0] & align_mask);
wire mem_fault = (in_is_load || in_is_store) && (unaligned || |alu_result[63:32]);
wire [31:0] mem_cause = in_is_store ? (unaligned ? 32'd6 : 32'd7)
                                    : (unaligned ? 32'd4 : 32'd5);
`else
wire mem_fault = 1'b0;
wire [31:0] mem_cause = 0;
`endif

reg     `NPC_WORD   jalr_target;
reg     `NPC_WORD   jal_target;
reg     `NPC_WORD   branch_target;

always @(posedge clk) begin
        if (reset || in_flush) begin
            out_valid           <= 1'b0;
            out_pc              <= '0;
            out_inst            <= '0;
            out_npc             <= '0;

            out_is_mret         <= 1'b0;
            out_exception_valid <= 1'b0;
            out_exception_cause <= '0;
        end
        else begin
            if (exu_in_fire) begin
                out_valid <= 1'b1;
                out_is_load         <= in_is_load && !mem_fault;
                out_is_store        <= in_is_store && !mem_fault;
                out_is_fencei       <= in_is_fencei     ;
                out_is_mret         <= in_is_mret       ;
                out_wb_sel          <= in_wb_sel        ;
                out_csr_wen         <= in_csr_wen       ;
                out_csr_op_sel      <= in_csr_op_sel    ;
                out_csr_addr        <= in_csr_addr      ;
                out_src1_data       <= rs1_data         ;
                out_load_size       <= in_load_size     ;
                out_store_size      <= in_store_size    ;
                out_rf_we           <= in_rf_we && !mem_fault;
                out_rd              <= in_rd            ;
                out_mem_addr        <= alu_result       ;
                out_store_data      <= store_data       ;
                out_wb_data         <= wb_data          ;
                out_pc              <= in_pc            ;
                out_inst            <= in_inst          ;
                out_npc             <= resolved_npc;

                out_exception_valid <= in_exception_valid || mem_fault;
                out_exception_cause <= mem_fault ? mem_cause : in_exception_cause;
            end
            else if (out_valid & in_ready) begin
                out_valid <= 1'b0;
            end
        end
    end


wire    `NPC_WORD  redirect_pc;
wire            redirect_valid;
wire            branch_op_valid;
wire            valid_cond_branch;
wire    `NPC_WORD  actual_next_pc;
wire            branch_mispredict;
wire    `NPC_WORD  resolved_npc;
reg     `NPC_WORD  wb_data;
wire    `NPC_WORD  store_data;
wire    `NPC_WORD  alu_result;
wire    [ 4:0]  rs1_idx;
wire    [ 4:0]  rs2_idx;
wire            rs1_match_exu;
wire            rs1_match_lsu;
wire            rs1_match_wbu;
wire            rs2_match_exu;
wire            rs2_match_lsu;
wire            rs2_match_wbu;
wire            exu_data_ready;
wire    [ 1:0]  rs1_forward_sel;
wire    [ 1:0]  rs2_forward_sel;
wire            rs1_stall;
wire            rs2_stall;
wire            raw_stall;
reg     `NPC_WORD  rs1_data;
reg     `NPC_WORD  rs2_data;
reg             branch_taken;
reg     `NPC_WORD  alu_src1;
reg     `NPC_WORD  alu_src2;
reg     [ 3:0]  alu_flags;

localparam [1:0] FWD_ORIG = 2'b00;
localparam [1:0] FWD_EXU  = 2'b01;
localparam [1:0] FWD_WBU  = 2'b10;
localparam [1:0] FWD_WAIT = 2'b11;

always @(*) begin
    case (rs1_forward_sel)
        FWD_ORIG:   rs1_data = in_src1_data;
        FWD_EXU:    rs1_data = out_wb_data;
        FWD_WBU:    rs1_data = in_wbu_wdata;
        FWD_WAIT:   rs1_data = '0;
        default:    rs1_data = '0;
    endcase

    case (rs2_forward_sel)
        FWD_ORIG:   rs2_data = in_src2_data;
        FWD_EXU:    rs2_data = out_wb_data;
        FWD_WBU:    rs2_data = in_wbu_wdata;
        FWD_WAIT:   rs2_data = '0;
        default:    rs2_data = '0;
    endcase
end

always @(*) begin
    alu_src1 = rs1_data;
    alu_src2 = rs2_data;

    case (in_alu_src1_sel)
        `NPC_RS1_DATA: alu_src1 = rs1_data;
        `NPC_CUR_PC:  alu_src1 = in_pc;
        `NPC_ZERO:  alu_src1 = '0;
        default:;
    endcase
    
    case (in_alu_src2_sel)
        `NPC_RS2_DATA: alu_src2 = rs2_data;
        `NPC_IMM:   alu_src2 = in_imm;
        `NPC_SHAMT: alu_src2 = in_shamt;
        default:;
    endcase
end

ALU alu(
    .alu_src1(alu_src1),
    .alu_src2(alu_src2),
    .alu_op(in_alu_op),
    .src1_data(rs1_data),
    .src2_data(rs2_data),
    .alu_result(alu_result),
    .alu_flags(alu_flags)
);

    assign rs1_idx = in_inst[19:15];
    assign rs2_idx = in_inst[24:20];
    assign out_rf_raddr1 = rs1_idx;
    assign out_rf_raddr2 = rs2_idx;

    assign out_ready = (!out_valid || in_ready) && !raw_stall;
    assign store_data = in_is_store ? rs2_data : '0;
    assign rs1_match_exu = 
        in_valid &&
        out_valid &&
        out_rf_we &&
        !out_exception_valid &&
        (out_rd != 5'b0) &&
        out_rd == rs1_idx;

    assign rs1_match_lsu = 
        in_valid &&
        in_lsu_pending_valid &&
        in_lsu_rf_we &&
        !in_exception_valid &&
        !in_lsu_exception_valid &&
        (in_lsu_rd != 5'b0) &&
        in_lsu_rd == rs1_idx;
    
    assign rs1_match_wbu = 
        in_valid &&
        in_wbu_valid &&
        in_wbu_rf_we &&
        !in_exception_valid &&
        (in_wbu_rd != 5'b0) &&
        in_wbu_rd == rs1_idx;

    assign rs2_match_exu = 
        in_valid &&
        out_valid &&
        out_rf_we &&
        !out_exception_valid &&
        (out_rd != 5'b0) &&
        out_rd == rs2_idx;

    assign rs2_match_lsu = 
        in_valid &&
        in_lsu_pending_valid &&
        in_lsu_rf_we &&
        !in_exception_valid &&
        !in_lsu_exception_valid &&
        (in_lsu_rd != 5'b0) &&
        in_lsu_rd == rs2_idx;
    
    assign rs2_match_wbu = 
        in_valid &&
        in_wbu_valid &&
        in_wbu_rf_we &&
        !in_exception_valid &&
        (in_wbu_rd != 5'b0) &&
        in_wbu_rd == rs2_idx;

    assign exu_data_ready = 
        out_wb_sel == `NPC_ALU ||
        out_wb_sel == `NPC_PC4;

    assign rs1_forward_sel =
        rs1_match_exu ? (exu_data_ready ? FWD_EXU : FWD_WAIT) :
        rs1_match_lsu ? FWD_WAIT :
        rs1_match_wbu ? FWD_WBU  :
                        FWD_ORIG;

    assign rs2_forward_sel =
        rs2_match_exu ? (exu_data_ready ? FWD_EXU : FWD_WAIT) :
        rs2_match_lsu ? FWD_WAIT :
        rs2_match_wbu ? FWD_WBU  :
                        FWD_ORIG;

    assign rs1_stall = 
        !in_exception_valid &&
        in_uses_rs1 &&
        rs1_forward_sel == FWD_WAIT;

    assign rs2_stall = 
        !in_exception_valid &&
        in_uses_rs2 &&
        rs2_forward_sel == FWD_WAIT;

    assign raw_stall = 
        rs1_stall || rs2_stall;

    wire exu_in_fire;
    wire exu_out_fire;
    assign exu_in_fire = in_valid && out_ready;
    assign exu_out_fire = out_valid && in_ready;

    assign out_bp_update_en = 
        !reset &&
        exu_in_fire &&
        valid_cond_branch;

    assign out_bp_pc = in_pc;
    assign out_bp_target = branch_target;
    assign out_bp_taken = branch_taken;

`ifdef VERILATOR

import "DPI-C" function int unsigned pmem_read(input int unsigned raddr);
import "DPI-C" function void pmem_write(
    input int unsigned waddr, input int unsigned wdata, input byte wmask);

`endif

always @(*) begin
    case (in_branch_op)
        3'b000: branch_taken = alu_flags[`ALU_FLAG_ZERO];//beq
        3'b001: branch_taken = ~alu_flags[`ALU_FLAG_ZERO];//bne
        3'b100: branch_taken = alu_flags[`ALU_FLAG_NEGATIVE] ^ alu_flags[`ALU_FLAG_OVERFLOW];//blt
        3'b101: branch_taken = ~(alu_flags[`ALU_FLAG_NEGATIVE] ^ alu_flags[`ALU_FLAG_OVERFLOW]);//bge
        3'b110: branch_taken = ~alu_flags[`ALU_FLAG_NOBORROW];//bltu
        3'b111: branch_taken = alu_flags[`ALU_FLAG_NOBORROW];//bgeu
        default:branch_taken = 0;
    endcase
end

assign branch_op_valid =
    (in_branch_op == 3'b000) ||
    (in_branch_op == 3'b001) ||
    (in_branch_op == 3'b100) ||
    (in_branch_op == 3'b101) ||
    (in_branch_op == 3'b110) ||
    (in_branch_op == 3'b111);

assign valid_cond_branch = in_is_branch && branch_op_valid;

assign actual_next_pc =
    branch_taken ? branch_target : (in_pc + 4);

assign branch_mispredict =
    valid_cond_branch &&
    (actual_next_pc != in_predicted_next_pc);

always @(*) begin
    case (in_wb_sel)
        `NPC_ALU: wb_data = alu_result;
        `NPC_PC4: wb_data = in_pc + 4;
        `NPC_CSR: wb_data = '0;
        `NPC_MEM: wb_data = '0;
    endcase
end

assign redirect_valid =
            in_is_jal
        |   in_is_jalr
        |   branch_mispredict;


assign redirect_pc =
        in_is_jal           ? jal_target    :
        in_is_jalr          ? jalr_target   :
        branch_mispredict   ? actual_next_pc :
                            '0;

assign out_redirect_fire_pc = redirect_pc;
assign out_redirect_fire = !reset && exu_in_fire && redirect_valid;


always @(*) begin
    jal_target = in_imm + in_pc;
    jalr_target = (in_imm + rs1_data) & ~`NPC_XLEN'(1);
    branch_target = jal_target; 
end

assign resolved_npc =
    in_is_jal           ? jal_target    :
    in_is_jalr          ? jalr_target   :
    valid_cond_branch   ? actual_next_pc :
                        (in_pc + 4);

endmodule
