module tb;
    reg clk = 0;
    reg reset, alu_valid, allocate, issue, retire;
    reg [63:0] a,b;
    reg [3:0] op, alu_tag, issue_tag;
    reg [4:0] old_valid;
    reg [19:0] old_tag;
    reg [319:0] old_data;
    reg [104:0] meta;
    reg [127:0] issue_meta;
    reg [15:0] status_only;
    wire [5:0] grant;
    wire collision, retry, popped;
    wire [3:0] retry_tag, head, tail;
    wire [63:0] retry_data, head_result;
    wire [232:0] head_meta;
    wire [15:0] live, issued, done;
    wire [4:0] count;
    wb dut(.*);
    wire [69:0] state = {grant,collision,retry,popped,head,tail,count,live,issued,done};
    reg [69:0] expected;
    reg [67:0] wanted_retry;
    reg [296:0] wanted_head;
    reg check_result;
    reg [136:0] calc;
    reg [601:0] controls;
    integer fd, n, cycle = 0;
    initial begin
        fd = $fopen("vectors.hex", "r");
        if (fd == 0) $fatal(1,"no vectors");
        while (!$feof(fd)) begin
            n = $fscanf(fd,"%h %h %h %h %h %h\n",
                calc, controls, expected, wanted_retry, check_result, wanted_head);
            {alu_valid,alu_tag,op,a,b} = calc;
            {reset,allocate,issue,retire,meta,issue_tag,issue_meta,status_only,old_valid,old_tag,old_data} = controls;
            if (n != 6) $fatal(1,"bad vector %d", cycle);
            #5 clk = 1;
            #5 clk = 0;
            if (cycle >= 2) begin
                if (state !== expected) $fatal(1,"state %d %h != %h",cycle,state,expected);
                if (retry && {retry_tag,retry_data} !== wanted_retry) $fatal(1,"retry %d",cycle);
                if (popped && head_meta !== wanted_head[296:64]) $fatal(1,"metadata %d",cycle);
                if (check_result && head_result !== wanted_head[63:0]) $fatal(1,"result %d",cycle);
            end
            cycle = cycle + 1;
        end
        $display("PASS %0d checks",cycle-2);
        $finish;
    end
endmodule
