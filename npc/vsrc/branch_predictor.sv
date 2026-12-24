// ============================================================
// Branch Predictor Configuration
// ============================================================
// 0: Original BTB + 2-bit Saturating Counter
// 1: Gselect Predictor
`define BP_USE_GSELECT       1

// BTB Configuration
`define BP_BTB_INDEX_WIDTH   5

// Gselect Configuration (PC bits + history bits, up to 8 in total)
`define BP_PHT_INDEX_WIDTH   5
`define BP_GHR_WIDTH         4
// ============================================================

module branch_predictor (
    input                    clk,
    input                    reset,

    input  [ADDR_WIDTH-1:0]  ifu_pc_i,
    output [ADDR_WIDTH-1:0]  ifu_pred_pc_o,
    output [META_WIDTH-1:0]  ifu_bp_meta_o,

    input                    exu_update_en_i,
    input  [ADDR_WIDTH-1:0]  exu_target_i,
    input                    exu_taken_i,
    // Ignore the PC byte offset and any unused metadata bits.
    /* verilator lint_off UNUSEDSIGNAL */
    input  [ADDR_WIDTH-1:0]  exu_pc_i,
    input  [META_WIDTH-1:0]  exu_bp_meta_i
    /* verilator lint_on UNUSEDSIGNAL */
);

    localparam int USE_GSELECT     = `BP_USE_GSELECT;
    localparam int BTB_INDEX_WIDTH = `BP_BTB_INDEX_WIDTH;
    localparam int PHT_INDEX_WIDTH = `BP_PHT_INDEX_WIDTH;
    localparam int GHR_WIDTH       = `BP_GHR_WIDTH;

    localparam int BTB_NUM_ENTRIES = 1 << BTB_INDEX_WIDTH;
    localparam int PHT_NUM_ENTRIES = 1 << PHT_INDEX_WIDTH;
    localparam int PC_INDEX_WIDTH  = PHT_INDEX_WIDTH - GHR_WIDTH;
    localparam int META_WIDTH      = 8;
    localparam int ADDR_WIDTH      = 32;
    localparam int OFFSET_WIDTH    = 2;
    localparam int TAG_WIDTH       = ADDR_WIDTH - OFFSET_WIDTH - BTB_INDEX_WIDTH;

    function automatic [1:0] train_counter(input [1:0] counter, input taken);
        if (taken)
            train_counter = (counter == 2'b11) ? counter : counter + 1'b1;
        else
            train_counter = (counter == 2'b00) ? counter : counter - 1'b1;
    endfunction

    // Both predictors allocate a BTB entry only on a taken miss.
    wire [BTB_INDEX_WIDTH-1:0] ifu_index = ifu_pc_i[OFFSET_WIDTH +: BTB_INDEX_WIDTH];
    wire [BTB_INDEX_WIDTH-1:0] exu_index = exu_pc_i[OFFSET_WIDTH +: BTB_INDEX_WIDTH];
    wire [TAG_WIDTH-1:0] ifu_tag = ifu_pc_i[ADDR_WIDTH-1 -: TAG_WIDTH];
    wire [TAG_WIDTH-1:0] exu_tag = exu_pc_i[ADDR_WIDTH-1 -: TAG_WIDTH];

    reg [TAG_WIDTH-1:0]       tag_array    [0:BTB_NUM_ENTRIES-1];
    reg [ADDR_WIDTH-1:0]      target_array [0:BTB_NUM_ENTRIES-1];
    reg [BTB_NUM_ENTRIES-1:0] valid_array;

    wire ifu_hit = valid_array[ifu_index] && tag_array[ifu_index] == ifu_tag;
    wire exu_hit = valid_array[exu_index] && tag_array[exu_index] == exu_tag;
    wire allocate = exu_update_en_i && !exu_hit && exu_taken_i;
    wire predict_taken;

    assign ifu_pred_pc_o = (ifu_hit && predict_taken)
                         ? target_array[ifu_index] : ifu_pc_i + 32'd4;

    always @(posedge clk) begin
        if (reset) begin
            valid_array <= '0;
        end
        else if (allocate) begin
            valid_array[exu_index]  <= 1'b1;
            tag_array[exu_index]    <= exu_tag;
            target_array[exu_index] <= exu_target_i;
        end
    end

    generate
        if (BTB_INDEX_WIDTH < 1 || TAG_WIDTH < 1) begin : gen_invalid_btb
            initial $fatal(1, "BTB index and tag must both have positive widths");
        end

        if (USE_GSELECT != 0 && USE_GSELECT != 1) begin : gen_invalid_mode
            initial $fatal(1, "BP_USE_GSELECT must be 0 or 1");
        end
        else if (USE_GSELECT == 1) begin : gen_gselect
            if (GHR_WIDTH < 1 || PC_INDEX_WIDTH < 1 || PHT_INDEX_WIDTH > META_WIDTH) begin : gen_invalid_index
                initial $fatal(1, "Require 0 < BP_GHR_WIDTH < BP_PHT_INDEX_WIDTH <= metadata width");
            end
            else begin : gen_valid_index
                reg [GHR_WIDTH-1:0] ghr;
                reg [PHT_NUM_ENTRIES-1:0][1:0] pht;

                wire [PHT_INDEX_WIDTH-1:0] ifu_pht_index =
                    {ifu_pc_i[OFFSET_WIDTH +: PC_INDEX_WIDTH], ghr};
                // An older branch may have changed the GHR since this fetch.
                wire [PHT_INDEX_WIDTH-1:0] exu_pht_index = exu_bp_meta_i[PHT_INDEX_WIDTH-1:0];

                assign ifu_bp_meta_o = META_WIDTH'(ifu_pht_index);
                assign predict_taken = pht[ifu_pht_index] >= 2'b10;

                always @(posedge clk) begin
                    if (reset) begin
                        ghr <= '0;
                        pht <= '0;  // Strongly not taken, as in branchsim.
                    end
                    else if (exu_update_en_i) begin
                        // Every resolved conditional branch trains, even on a BTB miss.
                        pht[exu_pht_index] <= train_counter(pht[exu_pht_index], exu_taken_i);
                        ghr <= (ghr << 1) | GHR_WIDTH'(exu_taken_i);
                    end
                end
            end
        end
        else begin : gen_original
            reg [1:0] counter_array [0:BTB_NUM_ENTRIES-1];

            assign ifu_bp_meta_o = '0;
            assign predict_taken = counter_array[ifu_index][1];

            // The valid bit guards uninitialized counters until allocation.
            always @(posedge clk) begin
                if (!reset && exu_update_en_i) begin
                    if (exu_hit)
                        counter_array[exu_index] <= train_counter(counter_array[exu_index], exu_taken_i);
                    else if (exu_taken_i)
                        counter_array[exu_index] <= 2'b10;
                end
            end
        end
    endgenerate
endmodule

`undef BP_USE_GSELECT
`undef BP_BTB_INDEX_WIDTH
`undef BP_PHT_INDEX_WIDTH
`undef BP_GHR_WIDTH
