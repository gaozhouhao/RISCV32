`include "params.vh"
module IDU(
    input                   clk,
    input                   reset,
    input   reg     [31:0]  in_inst,
    input           `NPC_WORD  in_pc,
    input           `NPC_WORD  in_predicted_next_pc,
    input                   in_exception_valid,
    input           [31:0]  in_exception_cause,
    input                   in_exu_redirect_fire,
    input           `NPC_WORD  in_exu_redirect_pc,
    input                   in_wbu_redirect_fire,
    input           `NPC_WORD  in_wbu_redirect_pc,
    input                   in_fencei_flush_done,
    input                   in_valid,
    input                   in_ready,

    input                   in_exu_valid,
    input                   in_exu_csr_wen,

    input                   in_wbu_valid,
    input                   in_wbu_csr_wen,

    output                  out_ready,
    output                  out_valid,
    output                  out_redirect_fire,
    output          `NPC_WORD  out_redirect_pc,
    
    output  reg             out_rf_we,
    output  reg             out_csr_wen,
    output  reg     [ 1:0]  out_wb_sel,
    output  reg             out_csr_op_sel,
    
    output  reg             out_is_mret,
    output  reg             out_is_jalr,
    output  reg             out_is_jal,
    output  reg             out_is_branch,
    output  reg             out_is_load,
    output  reg             out_is_store,
    output  reg             out_is_fencei,

    output          [ 2:0]  out_branch_op,
    output          [ 2:0]  out_load_size,
    output          [ 2:0]  out_store_size,

    output  reg     [ 1:0]  out_alu_src2_sel,
    output  reg     [ 1:0]  out_alu_src1_sel,
    output  reg     `NPC_WORD  out_pc,
    output  reg     `NPC_WORD  out_predicted_next_pc,
    output  reg     [31:0]  out_inst,
    output  reg     [ 3:0]  out_alu_op,
    output          [ 4:0]  out_rd,
    output          `NPC_WORD  out_imm,
    output          `NPC_WORD  out_shamt,
    output          [11:0]  out_csr_addr,

    output  reg             out_uses_rs1,
    output  reg             out_uses_rs2,
    output  reg             out_exception_valid,
    output  reg     [31:0]  out_exception_cause
);

`ifdef VERILATOR
    import perf_pkg::*;
`endif
wire    `NPC_WORD  immI, immS, immB, immU, immJ;

wire    [6:0]   opcode;
wire    [6:0]   funct7;
wire    [2:0]   funct3;

assign opcode = in_inst[6:0];
assign funct3 = in_inst[14:12];
assign funct7 = in_inst[31:25];

assign rs1_idx = in_inst[19:15];

assign rd   = in_inst[11:7];

assign immI = {{(`NPC_XLEN-12){in_inst[31]}},in_inst[31:20]};
assign immU = `NPC_XLEN'($signed({in_inst[31:12], 12'b0}));
assign immS = {{(`NPC_XLEN-12){in_inst[31]}},in_inst[31:25],in_inst[11:7]};
assign immB = {{(`NPC_XLEN-12){in_inst[31]}}, in_inst[7], in_inst[30:25] ,in_inst[11:8] ,1'b0};
assign immJ = {{(`NPC_XLEN-20){in_inst[31]}}, in_inst[19:12], in_inst[20], in_inst[30:21], 1'b0};//out_imm[20|10:1|11|19:12]
assign shamt = `NPC_XLEN'(in_inst[20 +: $clog2(`NPC_XLEN)]);
assign csr_addr = in_inst[31:20];

assign branch_op = funct3;
assign load_size = funct3;
assign store_size = funct3;


wire redirect_fire;

assign redirect_fire =
    in_wbu_redirect_fire || in_exu_redirect_fire;

assign out_redirect_fire = redirect_fire;

assign out_redirect_pc =
    in_wbu_redirect_fire ? in_wbu_redirect_pc :
    in_exu_redirect_fire ? in_exu_redirect_pc :
                           '0;

assign out_ready =
    !redirect_fire &&
    !trap_pending &&
    (!out_valid || in_ready) &&
    !csr_redirect_hazard &&
    !fence_pending;


reg             rf_we       ;
reg             csr_wen     ;
reg     [ 1:0]  wb_sel      ;
reg             csr_op_sel  ;
reg             is_mret     ;

reg             is_jalr     ;
reg             is_jal      ;
reg             is_branch   ;
reg             is_load     ;
reg             is_store    ;
reg             is_fencei;
reg             fence_pending;
reg             trap_pending;
reg     [ 2:0]  branch_op   ;
reg     [ 2:0]  load_size   ;
reg     [ 2:0]  store_size  ;
reg     [ 1:0]  alu_src2_sel;
reg     [ 1:0]  alu_src1_sel;
reg     [ 3:0]  alu_op      ;
reg     [ 4:0]  rs1_idx     ;
reg     [ 4:0]  rd          ;
reg     `NPC_WORD  imm         ;
reg     `NPC_WORD  shamt       ;
reg     [11:0]  csr_addr    ;
reg             exception_valid;
reg     [31:0]  exception_cause;

`ifdef VERILATOR
always @(posedge clk) begin
    if (out_valid && !in_ready) perf_event(PERF_IDU_STALL);

    
    if (out_valid && in_ready) begin
        if (out_is_jal || out_is_jalr) perf_event(PERF_JUMP);
    end
end

always @(posedge clk) begin
    if (!reset && idu_out_fire) begin
        // $display(
        //     "[PIPE] stage=IDU->EXU pc=%08x inst=%08x valid=%b ready=%b time=%0t",
        //     out_pc, out_inst, out_valid, in_ready, $time
        // );

        if (!out_exception_valid &&
            ((out_pc == '0) ||
             (out_inst == '0))) begin
            $error(
                "[PIPE ERROR] stage=IDU->EXU pc=%08x inst=%08x valid=%b ready=%b time=%0t",
                out_pc, out_inst, out_valid, in_ready, $time
            );
            $fatal(1);
        end
    end
end
`endif

    
    wire idu_in_fire;
    wire idu_out_fire;
    assign idu_in_fire = in_valid && out_ready;
    assign idu_out_fire = out_valid && in_ready;

always @(posedge clk) begin
    if (reset == 1'b1) begin
        fence_pending <= 1'b0;
    end
    else if (redirect_fire) begin
        fence_pending <= 1'b0;
    end
    else if (idu_in_fire && is_fencei) begin
        fence_pending <= 1'b1;
    end
    else if (in_fencei_flush_done) begin
        fence_pending <= 1'b0;
    end
end

always @(posedge clk) begin
    if (reset == 1'b1) begin
        trap_pending <= 1'b0;
    end
    else if (redirect_fire) begin
        trap_pending <= 1'b0;
    end
    else if (idu_in_fire &&
             (exception_valid || is_mret)) begin
        trap_pending <= 1'b1;
    end
end

always @(posedge clk) begin
    if (reset == 1'b1) begin
        out_valid <= 1'b0;
        out_exception_valid <= 1'b0;
        out_exception_cause <= '0;
    end
    else if (redirect_fire) begin
        out_valid <= 1'b0;
        out_exception_valid <= 1'b0;
        out_exception_cause <= '0;
    end
    else if (idu_in_fire) begin
        out_valid           <=  1'b1            ;
        out_rf_we           <=  rf_we           ;
        out_csr_wen         <=  csr_wen         ;
        out_wb_sel          <=  wb_sel          ;
        out_csr_op_sel      <=  csr_op_sel      ;
        out_is_mret         <=  is_mret         ;
        out_is_jalr         <=  is_jalr         ;
        out_is_jal          <=  is_jal          ;
        out_is_branch       <=  is_branch       ;
        out_is_load         <=  is_load         ;
        out_is_store        <=  is_store        ;
        out_is_fencei       <=  is_fencei       ;

        out_branch_op       <=  branch_op       ;
        out_load_size       <=  load_size       ;
        out_store_size      <=  store_size      ;
        out_alu_src2_sel    <=  alu_src2_sel    ;
        out_alu_src1_sel    <=  alu_src1_sel    ;
        out_alu_op          <=  alu_op          ;
        out_rd              <=  rd              ;
        out_imm             <=  imm             ;
        out_shamt           <=  shamt           ;
        out_csr_addr        <=  csr_addr        ;
        out_uses_rs1        <=  uses_rs1        ;
        out_uses_rs2        <=  uses_rs2        ;
        out_pc              <=  in_pc           ;
        out_predicted_next_pc <=  in_predicted_next_pc;
        out_inst            <=  in_inst         ;
        out_exception_valid <=  exception_valid;
        out_exception_cause <=  exception_cause;

    end
    else if (idu_out_fire) begin
        out_valid <= 1'b0;
    end
end


always @(*) begin
    case (opcode)
        7'b0010011, 7'b0011011: imm = immI;
        7'b1100111: imm = immI;
        7'b0000011: imm = immI;
        7'b0110111: imm = immU;
        7'b0010111: imm = immU;
        7'b0100011: imm = immS;
        7'b1100011: imm = immB;
        7'b1101111: imm = immJ;
        default:    imm = '0;
    endcase
end


always @(*) begin
    exception_valid = in_exception_valid;
    exception_cause = in_exception_cause;

    is_mret = 1'b0;
    alu_op = `NPC_ALU_ADD;
    csr_op_sel = `CSR_WRITE;
    alu_src1_sel = `NPC_RS1_DATA;
    alu_src2_sel = 0;
    is_jalr = 0;
    is_jal = 0;
    is_load = 0;
    is_store = 0;
    is_branch = 0;

    csr_wen = 0;
    rf_we = 0;
    wb_sel = `NPC_ALU;
    is_fencei = 0;
    if(in_valid && out_ready && !in_exception_valid) begin
        case (opcode)
`ifdef NPC_RV64
            7'b0011011, 7'b0111011: begin // OP-IMM-32 and OP-32
                rf_we = 1;
                alu_src2_sel = opcode[5] ? `NPC_RS2_DATA : `NPC_IMM;
                case (funct3)
                    3'b000: begin
                        if (!opcode[5] || funct7 == 0) alu_op = `NPC_ALU_ADDW;
                        else if (funct7 == 7'h20) alu_op = `NPC_ALU_SUBW;
                        else exception_valid = 1;
                    end
                    3'b001: begin
                        if (funct7 == 0) alu_op = `NPC_ALU_SLLW;
                        else exception_valid = 1;
                    end
                    3'b101: begin
                        if (funct7 == 0) alu_op = `NPC_ALU_SRLW;
                        else if (funct7 == 7'h20) alu_op = `NPC_ALU_SRAW;
                        else exception_valid = 1;
                    end
                    default: exception_valid = 1;
                endcase
                if (exception_valid) begin
                    exception_cause = 32'd2;
                    rf_we = 0;
                end
            end
`endif
            7'b0110011: begin
                rf_we = 1;
                wb_sel = `NPC_ALU;
                alu_src1_sel = `NPC_RS1_DATA;
                alu_src2_sel = `NPC_RS2_DATA;
                case (funct3)
                3'b000: begin
                    if(funct7 == 7'b0000000) alu_op = `NPC_ALU_ADD;
                    if(funct7 == 7'b0100000) alu_op = `NPC_ALU_SUB;
                end
                3'b001: alu_op = `NPC_ALU_SLL;
                3'b010: alu_op = `NPC_ALU_SLT;
                3'b011: alu_op = `NPC_ALU_SLTU;
                3'b100: alu_op = `NPC_ALU_XOR;
                3'b110: alu_op = `NPC_ALU_OR;
                3'b101: begin
                    if(funct7 == 7'b0000000) alu_op = `NPC_ALU_SRL;
                    if(funct7 == 7'b0100000) alu_op = `NPC_ALU_SRA;
                end
                3'b111: alu_op = `NPC_ALU_AND;
                endcase
            end
            7'b0010011: begin
                rf_we = 1;
                wb_sel = `NPC_ALU;
                alu_src1_sel = `NPC_RS1_DATA;
                alu_src2_sel = `NPC_IMM;
                case (funct3)
                    3'b000: alu_op = `NPC_ALU_ADD; //addi
                    3'b001: alu_op = `NPC_ALU_SLL; //slli
                    3'b010: alu_op = `NPC_ALU_SLT;
                    3'b011: alu_op = `NPC_ALU_SLTU; //sltiu
                    3'b100: alu_op = `NPC_ALU_XOR;//xori
                    3'b110: alu_op = `NPC_ALU_OR;//ori
                    3'b101: begin
                        alu_src2_sel = `NPC_SHAMT;
                        if (funct7[6:1] == 0 && (`NPC_XLEN == 64 || !funct7[0])) alu_op = `NPC_ALU_SRL; // srli
                        if (funct7[6:1] == 6'b010000 && (`NPC_XLEN == 64 || !funct7[0])) alu_op = `NPC_ALU_SRA; // srai
                    end
                    3'b111: alu_op = `NPC_ALU_AND;
                endcase
            end
            7'b1101111: begin // jal
                rf_we = 1;
                wb_sel = `NPC_PC4;
                alu_src1_sel = `NPC_CUR_PC;
                alu_src2_sel = `NPC_IMM;
                alu_op = `NPC_ALU_ADD;
                is_jal = 1;
            end
            7'b1100111: begin//jalr
                rf_we = 1;
                wb_sel = `NPC_PC4;
                alu_src1_sel = `NPC_RS1_DATA;
                alu_src2_sel = `NPC_IMM;
                alu_op = `NPC_ALU_ADD;
                is_jalr = 1;
            end
            7'b1100011: begin // branch
                rf_we = 0;
                alu_src1_sel = `NPC_CUR_PC;
                alu_src2_sel = `NPC_IMM;
                is_branch = 1;
            end

            7'b0110111: begin//lui
                rf_we = 1;
                wb_sel = `NPC_ALU;
                alu_src1_sel = `NPC_ZERO;
                alu_src2_sel = `NPC_IMM;
                alu_op = `NPC_ALU_ADD;
            end
            7'b0010111: begin //auipc
                rf_we = 1;
                wb_sel = `NPC_ALU;
                alu_src1_sel = `NPC_CUR_PC;
                alu_src2_sel = `NPC_IMM;
                alu_op = `NPC_ALU_ADD;
            end
            7'b0000011: begin // Loads, including LD and LWU in RV64
                rf_we = 1;
                wb_sel = `NPC_MEM;
                is_load = 1'b1;
                alu_src1_sel = `NPC_RS1_DATA;
                alu_src2_sel = `NPC_IMM;
                alu_op = `NPC_ALU_ADD;
            end
            7'b0100011: begin // Stores, including SD in RV64
                alu_src1_sel = `NPC_RS1_DATA;
                alu_src2_sel = `NPC_IMM;
                alu_op = `NPC_ALU_ADD;
                is_store = 1;
            end
            
            7'b1110011: begin
                case (funct3)
                    3'b000: begin
                        if (in_inst == 32'h0000_0073) begin //ecall
                            exception_valid = 1'b1;
                            exception_cause = 32'd11;
                        end
                        if (in_inst == 32'h0010_0073) begin //ebreak
                            exception_valid = 1'b1;
                            exception_cause = 32'd3;
                        end
                        if (in_inst == 32'h3020_0073) begin //mret
                            is_mret = 1'b1;
                        end
                    end
                    3'b001: begin //CSRRW
                        if(rd != 0) rf_we = 1;
                        wb_sel = `NPC_CSR;
                        csr_wen = 1;
                        csr_op_sel = `CSR_WRITE;
                    end
                    3'b010: begin //CSRRS
                        csr_wen = 1;
                        if(rd != 0) rf_we = 1;
                        wb_sel = `NPC_CSR;
                        if(rs1_idx == 0) csr_wen = 0;
                        csr_op_sel = `CSR_SET;
                    end
                    default: begin
                        exception_valid = 1'b1;
                        exception_cause = 32'd2;
                    end
                endcase

            end

            7'b0001111: begin // Fence.i
                if (funct3 == 3'b001) is_fencei = 1;
            end

            default: begin
                exception_valid = 1'b1;
                exception_cause = 32'd2;
            end
        endcase
`ifdef NPC_RV64
        // Do not execute reserved widths or unsupported ALU extensions as
        // integer additions, shifts, or partial memory transactions.
        if ((is_load && funct3 == 7) || (is_store && funct3[2]) ||
            (opcode == 7'b0110011 && funct7 != 0 &&
             !(funct7 == 7'h20 && (funct3 == 0 || funct3 == 5))) ||
            (opcode == 7'b0010011 && funct7[6:1] != 0 &&
             (funct3 == 1 || (funct3 == 5 && funct7[6:1] != 6'b010000)))) begin
            exception_valid = 1;
            exception_cause = 32'd2;
            rf_we = 0;
            is_load = 0;
            is_store = 0;
        end
`endif
    end
end

reg uses_rs1;
reg uses_rs2;

always @(*) begin
    uses_rs1 = 1'b0;
    uses_rs2 = 1'b0;

    case (opcode)
`ifdef NPC_RV64
        7'b0111011, // OP-32
`endif
        7'b0110011: begin // OP
            uses_rs1 = 1'b1;
            uses_rs2 = 1'b1;
        end
`ifdef NPC_RV64
        7'b0011011, // OP-IMM-32
`endif
        7'b0010011: begin // OP-IMM
            uses_rs1 = 1'b1;
        end
        7'b0000011: begin       // LOAD
            uses_rs1 = 1'b1;
        end
        7'b0100011: begin       // STORE
            uses_rs1 = 1'b1;    // address base
            uses_rs2 = 1'b1;    // store data
        end
        7'b1100011: begin       // BRANCH
            uses_rs1 = 1'b1;
            uses_rs2 = 1'b1;
        end
        7'b1100111: begin       // JALR
            if (funct3 == 3'b000)
                uses_rs1 = 1'b1;
        end
        7'b1110011: begin
            if ((funct3 == 3'b001) ||   // CSRRW
                (funct3 == 3'b010))     // CSRRS
                uses_rs1 = 1'b1;
        end
        default: begin
            uses_rs1 = 1'b0;
            uses_rs2 = 1'b0;
        end
    endcase
end

wire csr_redirect_consumer;
wire csr_redirect_hazard;

assign csr_redirect_consumer =
    in_valid &&
    ((in_inst == 32'h0000_0073) ||
     (in_inst == 32'h3020_0073));

assign csr_redirect_hazard =
    csr_redirect_consumer &&
    ((out_valid && out_csr_wen) ||
     (in_exu_valid && in_exu_csr_wen) ||
     (in_wbu_valid && in_wbu_csr_wen));



endmodule
