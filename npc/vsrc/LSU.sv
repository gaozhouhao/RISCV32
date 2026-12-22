`include "params.vh"
module LSU(
    input                               clk,
    input                               reset,
    AXI_IF.master                       axi,
    input               [31:0]          in_pc,
    input               [31:0]          in_inst,
    input               [31:0]          in_npc,

    input                               in_is_mret,
    input                               in_exception_valid,
    input               [31:0]          in_exception_cause,

    input                               in_rf_we,
    input               [ 1:0]          in_wb_sel,
    input                               in_csr_wen,
    input                               in_csr_op_sel,
    input               [11:0]          in_csr_addr,
    input               [31:0]          in_src1_data,
    input       reg                     in_is_load,
    input       reg                     in_is_store,
    input                               in_is_fencei,
    
    input               [ 4:0]          in_rd,
    input                               in_valid,
    input                               in_ready,

    input       reg     [ 2:0]          in_load_size,
    input       reg     [ 2:0]          in_store_size,
    input               [31:0]          in_mem_addr,
    input       wire    [31:0]          in_store_data,
    input       wire    [31:0]          in_wb_data,

    output      reg     [31:0]          out_pc,
    output      reg     [31:0]          out_inst,
    output      reg     [31:0]          out_npc,

    output      reg                     out_is_mret,
    output      reg                     out_exception_valid,
    output      reg     [31:0]          out_exception_cause,
    output      reg     [ 1:0]          out_wb_sel,
    output      reg                     out_csr_wen,
    output      reg                     out_csr_op_sel,
    output      reg     [11:0]          out_csr_addr,
    output      reg     [31:0]          out_src1_data,
    output      reg                     out_is_fencei,
    output      reg                     out_is_mmio,
    output              [ 4:0]          out_rd,
    output      reg     [31:0]          out_wb_data,
    output      reg                     out_rf_we,
    output                              out_pending_valid,
    output                              out_valid,
    output                              out_ready
);

`ifdef VERILATOR
    import perf_pkg::*;
`endif

    function automatic logic is_mmio_addr(input logic [31:0] addr);
    begin
        is_mmio_addr =
            ((addr >= `UART_BASE)  && (addr <= `UART_END)) ||
            ((addr >= `CLINT_BASE) && (addr <= `CLINT_END));

    `ifdef ARCH_YSYXSOC
        is_mmio_addr = is_mmio_addr ||
            ((addr >= `SOC_SPI_CTRL_BASE) && (addr <= `SOC_SPI_CTRL_END)) ||
            ((addr >= `SOC_GPIO_BASE)     && (addr <= `SOC_GPIO_END)) ||
            ((addr >= `SOC_PS2_BASE)      && (addr <= `SOC_PS2_END)) ||
            ((addr >= `SOC_VGA_BASE)      && (addr <= `SOC_VGA_END));
    `endif
    end
    endfunction

    wire    aw_fire, w_fire, ar_fire, b_fire, r_fire;
    wire    read_access_fault;

    assign  aw_fire = axi.awvalid && axi.awready;
    assign  w_fire = axi.wvalid && axi.wready;
    assign  ar_fire = axi.arvalid && axi.arready;
    assign  b_fire = axi.bvalid && axi.bready;
    assign  r_fire = axi.rvalid && axi.rready;
    assign  read_access_fault = r_fire && axi.rresp[1];

    wire in_fire  = in_valid && out_ready;
    wire out_fire = out_valid && in_ready;

    wire in_is_mem      = in_is_load || in_is_store;
    wire non_mem_fire   = in_fire && !in_is_mem;

    typedef enum logic [2:0] {
        LSU_IDLE,
        LSU_READ_ADDR,
        LSU_WAIT_R,
        LSU_WRITE_REQ,
        LSU_WAIT_B,
        LSU_DONE
    } lsu_state_t;
    lsu_state_t lsu_state;

    assign out_pending_valid = (lsu_state != LSU_IDLE) && !out_valid;

`ifdef VERILATOR
always @(posedge clk) begin
    if (reset == 1'b0) begin
        if (out_valid && !in_ready)
            perf_event(PERF_LSU_STALL);

        if (lsu_state == LSU_READ_ADDR && axi.arvalid && !ar_fire)
            perf_event(PERF_LSU_LOAD_WAIT);

        if (lsu_state == LSU_WAIT_R && !r_fire)
            perf_event(PERF_LSU_LOAD_WAIT);

        if (lsu_state == LSU_WRITE_REQ &&
            ((axi.awvalid && !aw_fire) ||
             (axi.wvalid  && !w_fire)))
            perf_event(PERF_LSU_STORE_WAIT);

        if (lsu_state == LSU_WAIT_B && !b_fire)
            perf_event(PERF_LSU_STORE_WAIT);
    end
end

always @(posedge clk) begin
    if (!reset && out_fire) begin
        // $display(
        //     "[PIPE] stage=LSU->WBU pc=%08x inst=%08x valid=%b ready=%b time=%0t",
        //     out_pc, out_inst, out_valid, in_ready, $time
        // );

        if ((out_pc == 32'h00000000) ||
            (out_inst == 32'h00000000)) begin
            $error(
                "[PIPE ERROR] stage=LSU->WBU pc=%08x inst=%08x valid=%b ready=%b time=%0t",
                out_pc, out_inst, out_valid, in_ready, $time
            );
            $fatal(1);
        end
    end
end
`endif

    wire in_is_special =
        in_exception_valid ||
        in_is_mret ||
        in_is_fencei ||
        (in_wb_sel == `NPC_CSR);

    wire out_is_special =
        out_exception_valid ||
        out_is_mret ||
        out_is_fencei ||
        (out_wb_sel == `NPC_CSR);

    assign out_ready =
        (lsu_state == LSU_IDLE) &&
        (!out_valid ||
         (out_fire && !out_is_special && !in_is_mem && !in_is_special));

    always @(posedge clk) begin
        if (reset == 1'b1) begin
            lsu_state <= LSU_IDLE;
        end
        else begin
            case (lsu_state)
                LSU_IDLE: begin
                    if (in_valid && out_ready && in_is_load)
                        lsu_state <= LSU_READ_ADDR;
                    else if (in_valid && out_ready && in_is_store)
                        lsu_state <= LSU_WRITE_REQ;
                end
                LSU_READ_ADDR: begin
                    if (ar_fire)    lsu_state <= LSU_WAIT_R;
                end
                LSU_WAIT_R: begin
                    if (r_fire) lsu_state <= LSU_DONE;
                end
                LSU_WRITE_REQ: begin
                    if ((!axi.awvalid   || aw_fire) &&
                        (!axi.wvalid    || w_fire))
                        lsu_state <= LSU_WAIT_B;
                end
                LSU_WAIT_B: begin
                    if (b_fire) lsu_state <= LSU_DONE;
                end
                LSU_DONE: begin
                    if (out_valid && in_ready)  lsu_state <= LSU_IDLE;
                end
                default:;
            endcase
        end
    end

    reg [31:0]  mem_addr;

    reg [ 2:0]  load_size;
    always @(posedge clk) begin
        if (in_fire)begin
            load_size <= in_load_size;
            mem_addr <= in_mem_addr;

            out_rd <= in_rd;
            out_rf_we <= in_rf_we;
            out_wb_sel <= in_wb_sel;
            out_csr_wen <= in_csr_wen;
            out_csr_op_sel <= in_csr_op_sel;
            out_csr_addr <= in_csr_addr;
            out_src1_data <= in_src1_data;
            out_is_fencei <= in_is_fencei;
            out_pc        <= in_pc;
            out_inst      <= in_inst;
            out_npc       <= in_npc;

            out_is_mret   <= in_is_mret;
            out_exception_valid <= in_exception_valid;
            out_exception_cause <= in_exception_cause;

            out_is_mmio <=
                (in_is_load || in_is_store) &&
                is_mmio_addr(in_mem_addr);
        end
        else if (read_access_fault) begin
            out_exception_valid <= 1'b1;
            out_exception_cause <= 32'd5; // load access fault
        end
    end



    always @(posedge clk) begin
        if (reset) begin
            out_valid <= 1'b0;
        end
        else if (r_fire || b_fire) begin
            out_valid <= 1'b1;
        end
        else if (non_mem_fire) begin
            out_valid <= 1'b1;
        end
        else if (out_fire) begin
            out_valid <= 1'b0;
        end
    end

    ///////////////////////////////////////
    // AR Channel
    ///////////////////////////////////////
    always @(posedge clk) begin
        if (reset) begin
            axi.arvalid <= 1'b0;
        end
        else begin
            if (lsu_state == LSU_IDLE && in_valid && out_ready && in_is_load) begin
                axi.araddr  <= in_mem_addr;
                axi.arvalid <= 1'b1;
            end
            else if (ar_fire) begin
                axi.arvalid <= 1'b0;
            end
        end
    end
    ///////////////////////////////////////
    // R Channel
    ///////////////////////////////////////
    assign axi.rready = (lsu_state == LSU_WAIT_R);

    wire [31:0] word;
    assign word = axi.rdata >> (mem_addr[1:0] * 8);
    always @(posedge clk) begin
        if (r_fire) begin
            `ifdef CONFIG_MTRACE
                $display("Read:\t0x%08x", axi.araddr);
            `endif
            `ifdef VERILATOR
                perf_event(PERF_LSU_LOAD);
            `endif
            
            if (read_access_fault) begin
                out_wb_data <= 32'b0;
            end
            else begin
                case (load_size)
                    3'b000: out_wb_data <= {{24{word[7]}}, word[7:0]}; //lb
                    3'b001: out_wb_data <= {{16{word[15]}}, word[15:0]};//lh
                    3'b010: out_wb_data <= word; //lw
                    3'b100: out_wb_data <= word & 32'hff;//lbu
                    3'b101: out_wb_data <= word & 32'hffff; //lhu
                    default:out_wb_data <= 32'b0;
                endcase
            end
        end
        else if (non_mem_fire) begin
            out_wb_data <= in_wb_data;
        end
    end

    ///////////////////////////////////////
    // AW Channel
    ///////////////////////////////////////
    always @(posedge clk) begin
        if (reset) begin
            axi.awvalid <= 1'b0;
        end
        else begin
            if (lsu_state == LSU_IDLE && in_valid && out_ready && in_is_store) begin
                axi.awaddr  <= in_mem_addr;
                axi.awvalid <= 1'b1;
            end
            else if (aw_fire) begin
                axi.awvalid <= 1'b0;
            end
        end
    end

    ///////////////////////////////////////
    // W Channel
    ///////////////////////////////////////
    always @(posedge clk) begin
        if (reset) begin
            axi.wvalid <= 1'b0;
        end
        else begin
            if (lsu_state == LSU_IDLE && in_valid && out_ready && in_is_store) begin
                axi.wvalid <= 1'b1;
                case (in_store_size)
                    3'b000: begin //sb
                        axi.wdata <= {4{in_store_data[7:0]}};
                        axi.wstrb <= 4'b0001 << in_mem_addr[1:0];
                    end
                    3'b001: begin //sh
                        axi.wdata <= {16'b0, in_store_data[15:0]} << (in_mem_addr[1:0] * 8);
                        axi.wstrb <= 4'b0011 << in_mem_addr[1:0];
                    end
                    3'b010: begin
                        axi.wdata <= in_store_data;
                        axi.wstrb <= 4'b1111;//sw
                    end
                    default: begin
                        axi.wstrb <= 4'b0;
                        axi.wdata <= in_store_data;
                    end
                endcase
            end
            else if (w_fire) begin
                axi.wvalid <= 1'b0;
                `ifdef CONFIG_MTRACE
                    $display("Write:\t0x%08x", axi.awaddr);
                `endif
            end
        end
    end

    ///////////////////////////////////////
    // B Channel
    ///////////////////////////////////////
   assign axi.bready = (lsu_state == LSU_WAIT_B);

`ifdef VERILATOR
    always @(posedge clk) begin
        if(b_fire) begin
            perf_event(PERF_LSU_STORE);
        end
    end
`endif


endmodule
