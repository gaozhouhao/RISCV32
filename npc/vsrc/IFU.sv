
`include "params.vh"

module IFU(
    input                   clk,
    input                   reset,
    AXI_IF.master           axi,

    input                   in_fencei_done,
    input       [31:0]      in_redirect_pc,
    input                   in_redirect_fire,
    input       [31:0]      in_predicted_next_pc,
    input       [ 7:0]      in_bp_meta,
    input                   in_ready,

    output reg  [31:0]      out_pc/* verilator public_flat_rd */,
    output reg  [31:0]      out_inst,
    output      [31:0]      out_bp_query_pc,
    output reg  [31:0]      out_predicted_next_pc,
    output reg  [ 7:0]      out_bp_meta,
    output reg              out_icache_flush,
    output reg              out_fencei_flush_done,

    output                  out_valid/* verilator public_flat_rd */,

    output reg              out_exception_valid,
    output reg  [31:0]      out_exception_cause
);

`ifdef VERILATOR
    import perf_pkg::*;
    import "DPI-C" function void get_inst(input int inst);
`endif

    typedef enum logic [1:0] {
        AXI_IDLE,
        AXI_SEND_AR,
        AXI_WAIT_R
    } axi_state_t;

    axi_state_t axi_state;

    typedef enum logic [1:0] {
        FENCEI_IDLE,
        FENCEI_WAIT,
        FENCEI_BUSY
    } fencei_state_t;

    fencei_state_t fencei_state;

    typedef enum logic {
        IFU_EMPTY,
        IFU_VALID
    } ifu_state_t;

    ifu_state_t ifu_state;

    reg [31:0]  fetch_pc;

    reg [31:0]  outstanding_pc;
    reg [31:0]  outstanding_predicted_next_pc;
    reg [ 7:0]  outstanding_bp_meta;
    reg         outstanding_stale;

    reg         exception_pending;

    wire fetch_pc_misaligned = |fetch_pc[1:0];

    wire ifu_ar_fire    = axi.arvalid && axi.arready;
    wire ifu_r_fire     = axi.rvalid && axi.rready;
    wire ifu_out_fire   = out_valid && in_ready;

    wire fetch_path_valid =
        !outstanding_stale &&
        !in_redirect_fire &&
        !in_fencei_done &&
        (fencei_state == FENCEI_IDLE);

    wire can_issue_next =
        fetch_path_valid &&
        !fetch_pc_misaligned &&
        !exception_pending;

`ifdef ARCH_NPC
    wire can_issue_on_r = 1'b0;
`else
    wire can_issue_on_r = can_issue_next;
`endif

    wire drop_response = ifu_r_fire && !fetch_path_valid;

`ifdef VERILATOR
    always @(posedge clk) begin
        if (!reset) begin
            perf_event(PERF_CYCLE);
            if (out_valid && !in_ready)
                perf_event(PERF_IFU_STALL);
            if (axi_state == AXI_WAIT_R && !axi.rvalid)
                perf_event(PERF_IFU_MEM_WAIT);
            if (ifu_r_fire)
                perf_event(PERF_IFU_FETCH);
            if (ifu_out_fire && !out_exception_valid)
                get_inst(out_inst);
        end
    end

    always @(posedge clk) begin
        if (!reset && ifu_out_fire) begin
            if (!out_exception_valid &&
                ((out_pc == 32'h00000000) ||
                 (out_inst == 32'h00000000))) begin
                $error(
                    "[PIPE ERROR] stage=IFU->IDU pc=%08x inst=%08x valid=%b ready=%b time=%0t",
                    out_pc, out_inst, out_valid, in_ready, $time
                );
                $fatal(1);
            end
        end
    end

    always @(posedge clk) begin
        if (!reset && ifu_r_fire && !drop_response) begin
            if ((outstanding_pc == 32'h00000000) ||
                (axi.rdata == 32'h00000000)) begin
                $warning(
                    "[PIPE WARN] stage=IFU-AXI-R pc=%08x inst=%08x valid=%b ready=%b time=%0t",
                    outstanding_pc, axi.rdata, axi.rvalid, axi.rready, $time
                );
            end
        end
    end
`endif

    assign out_bp_query_pc = fetch_pc;

    assign axi.araddr  = outstanding_pc;
    assign axi.arvalid = (axi_state == AXI_SEND_AR);
    assign axi.rready  = (axi_state == AXI_WAIT_R) && (!out_valid || in_ready);

    always @(posedge clk) begin
        if (reset) begin
            axi_state       <= AXI_IDLE;
            outstanding_pc  <= `RESET_PC;
            outstanding_predicted_next_pc   <= 32'b0;
            outstanding_bp_meta <= 8'b0;
            outstanding_stale <= 1'b0;
        end
        else begin
            case (axi_state)
                AXI_IDLE: begin
                    outstanding_stale <= 1'b0;
                    if (ifu_state == IFU_EMPTY && can_issue_next) begin
                        axi_state                       <= AXI_SEND_AR;
                        outstanding_pc                  <= fetch_pc;
                        outstanding_predicted_next_pc   <= in_predicted_next_pc;
                        outstanding_bp_meta             <= in_bp_meta;
                    end
                end

                AXI_SEND_AR: begin
                    if (in_redirect_fire) begin
                        outstanding_stale <= 1'b1;
                    end
                    if (ifu_ar_fire)
                        axi_state <= AXI_WAIT_R;
                end

                AXI_WAIT_R: begin
                    if (ifu_r_fire) begin
                        outstanding_stale <= 1'b0;

                        if (can_issue_on_r) begin
                            axi_state                       <= AXI_SEND_AR;
                            outstanding_pc                  <= fetch_pc;
                            outstanding_predicted_next_pc   <= in_predicted_next_pc;
                            outstanding_bp_meta             <= in_bp_meta;
                        end
                        else begin
                            axi_state <= AXI_IDLE;
                        end
                    end
                    else if (in_redirect_fire) begin
                        outstanding_stale <= 1'b1;
                    end
                end

                default: ;
            endcase
        end
    end

    // ============================================================
    // FENCE.I FSM - Modified
    // ============================================================

    always @(posedge clk) begin
        if (reset == 1'b1) begin
            fencei_state <= FENCEI_IDLE;
            out_icache_flush <= 1'b0;
            out_fencei_flush_done <= 1'b0;
        end
        else begin
            out_fencei_flush_done <= 1'b0;
            case (fencei_state)

                FENCEI_IDLE: begin
                    if (in_fencei_done) begin
                        fencei_state <= FENCEI_WAIT;
                    end
                end

                FENCEI_WAIT: begin
                    if (axi_state == AXI_IDLE) begin
                        fencei_state <= FENCEI_BUSY;
                        out_icache_flush <= 1'b1;
                    end
                end

                FENCEI_BUSY: begin
                    fencei_state <= FENCEI_IDLE;
                    out_icache_flush <= 1'b0;
                    out_fencei_flush_done <= 1'b1;
                end

                default: ;

            endcase
        end
    end

    // ============================================================
    // IFU FSM - Unchanged
    // ============================================================

    always @(posedge clk) begin
        if (reset == 1'b1) begin
            ifu_state <= IFU_EMPTY;

            fetch_pc <= `RESET_PC;
            out_pc <= 32'b0;
            out_inst <= 32'b0;
            out_predicted_next_pc <= 32'b0;
            out_bp_meta <= 8'b0;
            out_exception_valid <= 1'b0;
            out_exception_cause <= 32'b0;
            exception_pending <= 1'b0;
        end

        else if (in_redirect_fire) begin
            ifu_state <= IFU_EMPTY;
            fetch_pc <= in_redirect_pc;
            out_bp_meta <= 8'b0;
            out_exception_valid <= 1'b0;
            out_exception_cause <= 32'b0;
            exception_pending <= 1'b0;
        end

        else if (in_fencei_done) begin
            if (ifu_state == IFU_VALID)
                fetch_pc <= out_pc;
            else if (axi_state != AXI_IDLE && !outstanding_stale)
                fetch_pc <= outstanding_pc;
            ifu_state <= IFU_EMPTY;
            out_bp_meta <= 8'b0;
            out_exception_valid <= 1'b0;
            out_exception_cause <= 32'b0;
            exception_pending <= 1'b0;
        end

        else if (ifu_r_fire && !drop_response) begin
            ifu_state               <= IFU_VALID;
            out_inst                <= axi.rdata;
            out_pc                  <= outstanding_pc;
            out_predicted_next_pc   <= outstanding_predicted_next_pc;
            out_bp_meta             <= outstanding_bp_meta;
            out_exception_valid     <= 1'b0;
            out_exception_cause     <= 32'b0;
        end

        else begin
            if (ifu_ar_fire && fetch_path_valid)
                fetch_pc <= outstanding_predicted_next_pc;

            case (ifu_state)

                IFU_EMPTY: begin
                    if (axi_state == AXI_IDLE &&
                        fencei_state == FENCEI_IDLE &&
                        fetch_pc_misaligned &&
                        !exception_pending) begin

                        ifu_state           <= IFU_VALID;
                        out_pc              <= fetch_pc;
                        out_inst            <= 32'b0;
                        out_bp_meta         <= 8'b0;
                        out_exception_valid <= 1'b1;
                        out_exception_cause <= 32'd0;
                        exception_pending   <= 1'b1;
                    end
                end

                IFU_VALID: begin
                    if (ifu_out_fire) begin
                        ifu_state <= IFU_EMPTY;
                        out_exception_valid <= 1'b0;
                    end
                end

            endcase
        end
    end

    assign out_valid =
        (ifu_state == IFU_VALID) &&
        !in_redirect_fire &&
        !in_fencei_done;

    wire ifu_empty /* verilator public_flat_rd */;
    assign ifu_empty = (ifu_state == IFU_EMPTY);

endmodule
