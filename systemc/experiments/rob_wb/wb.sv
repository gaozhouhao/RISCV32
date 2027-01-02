// Timing fixture, not a replacement for the CPU. All sources launch from DFFs.
// Define PIPE to put a register between the ALU and the write arbiter.
module wb (
    input clk, reset,
    input [63:0] a, b,
    input [3:0] op, alu_tag,
    input alu_valid,
    // Oldest first: load/CSR, then four existing EX positions.
    input [4:0] old_valid,
    input [19:0] old_tag,
    input [319:0] old_data,
    input allocate, issue, retire,
    input [104:0] meta,        // PC, instruction, rd, op
    input [3:0] issue_tag,
    input [127:0] issue_meta,  // next PC, cause
    input [15:0] status_only,
    output reg [5:0] grant,
    output reg collision,
    output reg retry,
    output reg [3:0] retry_tag,
    output reg [63:0] retry_data,
    output reg [15:0] live, issued, done,
    output reg [3:0] head, tail,
    output reg [4:0] count,
    output reg popped,
    output reg [63:0] head_result,
    output reg [232:0] head_meta
);
    reg [63:0] a_q, b_q;
    reg [3:0] op_q, alu_tag_q;
    reg alu_valid_q;
    reg [4:0] old_valid_q;
    reg [19:0] old_tag_q;
    reg [319:0] old_data_q;
    reg reset_q, allocate_q, issue_q, retire_q;
    reg [104:0] meta_q;
    reg [3:0] issue_tag_q;
    reg [127:0] issue_meta_q;
    reg [15:0] status_only_q;
    always @(posedge clk) begin
        a_q <= a;
        b_q <= b;
        op_q <= op;
        alu_tag_q <= alu_tag;
        alu_valid_q <= alu_valid;
        old_valid_q <= old_valid;
        old_tag_q <= old_tag;
        old_data_q <= old_data;
        reset_q <= reset;
        allocate_q <= allocate;
        issue_q <= issue;
        retire_q <= retire;
        meta_q <= meta;
        issue_tag_q <= issue_tag;
        issue_meta_q <= issue_meta;
        status_only_q <= status_only;
    end

    wire [63:0] alu;
`ifdef SPLIT
    reg sub_q;
    always @(posedge clk) sub_q <= op == 1 || op == 8 || op == 9 || op == 11;
    split_alu calc(clk, a_q, b_q, op_q, sub_q, alu);
`elsif PREFIX
    fast_alu calc(a_q, b_q, op_q, alu);
`else
    ALU calc(a_q, b_q, op_q, a_q, b_q, alu, );
`endif
`ifdef PIPE
`ifndef SPLIT
    reg [63:0] pipe_data_q;
    always @(posedge clk) pipe_data_q <= alu;
`endif
    reg [3:0] pipe_tag_q;
    reg pipe_valid_q;
    always @(posedge clk) begin
        pipe_tag_q <= alu_tag_q;
        pipe_valid_q <= alu_valid_q;
    end
`ifdef SPLIT
    wire [63:0] value = alu;
`else
    wire [63:0] value = pipe_data_q;
`endif
    wire [3:0] tag = pipe_tag_q;
    wire request = pipe_valid_q;
`else
    wire [63:0] value = alu;
    wire [3:0] tag = alu_tag_q;
    wire request = alu_valid_q;
`endif

    // Oldest goes to port 0, second oldest to port 1. A fresh ALU can
    // always use port 1 when granted, even when port 0 is otherwise idle.
    wire [5:0] any_old, two_old;
    assign any_old[0] = 0;
    assign two_old[0] = 0;
    wire [4:0] p0, p1;
    wire [63:0] data0 [0:5], data1 [0:5];
    wire [15:0] rows0 [0:5], rows1 [0:5];
    assign data0[0] = 0;
    assign data1[0] = 0;
    assign rows0[0] = 0;
    assign rows1[0] = 0;
    for (genvar i=0; i<5; i=i+1) begin: select_old
        wire [63:0] payload = old_data_q[i*64+:64];
        wire [15:0] row = 16'b1 << old_tag_q[i*4+:4];
        assign p0[i] = old_valid_q[i] && !any_old[i];
        assign p1[i] = old_valid_q[i] && any_old[i] && !two_old[i];
        assign any_old[i+1] = any_old[i] || old_valid_q[i];
        assign two_old[i+1] = two_old[i] || (any_old[i] && old_valid_q[i]);
        assign data0[i+1] = data0[i] | ({64{p0[i]}} & payload);
        assign data1[i+1] = data1[i] | ({64{p1[i]}} & payload);
        assign rows0[i+1] = rows0[i] | ({16{p0[i]}} & row);
        assign rows1[i+1] = rows1[i] | ({16{p1[i]}} & row);
    end
    wire take_alu = request && !two_old[5];
    wire [63:0] bus0 = data0[5];
    wire [63:0] bus1 = data1[5] | ({64{take_alu}} & value);
    wire [15:0] we0 = rows0[5];
    wire [15:0] we1 = rows1[5] | ({16{take_alu}} & (16'b1 << tag));
    wire clash = |(we0 & we1);
    always @(posedge clk) begin
        // Duplicate tags are a protocol error. Only the older port writes.
        collision <= !reset_q && clash;
        grant <= reset_q ? 0 : {take_alu && !clash, p0 | (p1 & {5{!clash}})};
        // Return denied results to the existing EX reservations for retry.
        retry <= !reset_q && request && (!take_alu || clash);
        retry_data <= value;
        retry_tag <= tag;
    end

    wire pop = retire_q && live[head] && done[head];
    wire push = allocate_q && (count != 16 || pop);
    wire [15:0] insert = {16{push}} & (16'b1 << tail);
    wire [15:0] remove_row = {16{pop}} & (16'b1 << head);
    wire [15:0] issuing = {16{issue_q}} & (16'b1 << issue_tag_q);
    always @(posedge clk) begin
        head <= reset_q ? 0 : head + pop;
        tail <= reset_q ? 0 : tail + push;
        count <= reset_q ? 0 : count + push - pop;
        live <= reset_q ? 0 : (live & ~remove_row) | insert;
        issued <= reset_q ? 0 : (issued | issuing) & ~(insert | remove_row);
        done <= reset_q ? 0 : (done | we0 | we1 | status_only_q) & ~(insert | remove_row);
        popped <= !reset_q && pop;
    end

    // One read, two real write muxes per row including feedback for hold.
    // Dead rows need no reset. Old values are invisible until Done.
    reg [16*64-1:0] result_q;
    reg [16*105-1:0] alloc_q;
    reg [16*128-1:0] extra_q;
    for (genvar r=0; r<16; r=r+1) begin: slot
        always @(posedge clk) begin
            if (we0[r]) result_q[r*64+:64] <= bus0;
            else if (we1[r]) result_q[r*64+:64] <= bus1;
            if (insert[r]) alloc_q[r*105+:105] <= meta_q;
            if (issuing[r]) extra_q[r*128+:128] <= issue_meta_q;
        end
    end
    always @(posedge clk) begin
        head_result <= result_q[head*64+:64];
        head_meta <= {extra_q[head*128+:128], alloc_q[head*105+:105]};
    end
endmodule
