// Test-only backdoor writes set up the data for each synchronous read.
// Only the address expected by the independent reference gets that data.
module tb;
    reg clk, redirect, exp_valid, exp_taken;
    reg [29:0] restart_pc, exp_pc;
    reg [31:0] restart_hist, exp_hist, base_d;
    reg [63:0] btb_d, loop_d, d0, d1, d2, d3;
    integer a0, a1, a2, a3, i, n, file;
    reg [2:0] exp_provider;
    wire valid, taken;
    wire [2:0] provider;
    wire [29:0] pc;
    wire [31:0] hist;
    predict_path dut(clk,redirect,restart_pc,restart_hist,valid,pc,hist,taken,provider);
    initial begin
        clk = 0;
        file = $fopen("vectors.txt","r");
        for (i = 0; i < `LENGTH; i = i + 1) begin
            n = $fscanf(file, "%h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h\n",
                redirect, exp_pc, exp_hist, exp_valid, exp_taken, exp_provider,
                btb_d, base_d, loop_d, a0, d0, a1, d1, a2, d2, a3, d3);
            if (n != 17) $fatal(1,"short vector %d", i);
            restart_pc = redirect ? exp_pc : ~exp_pc;
            restart_hist = redirect ? exp_hist : ~exp_hist;
            dut.btb_ram.mem[exp_pc[8:0]] = btb_d;
            dut.base_ram.mem[exp_pc[`TOP:4]] = base_d;
            dut.bank0_ram.mem[a0] = d0;
            dut.bank1_ram.mem[a1] = d1;
            dut.bank2_ram.mem[a2] = d2;
            dut.bank3_ram.mem[a3] = d3;
`ifdef LP
            dut.loop_ram.mem[exp_pc[5:0]] = loop_d;
`endif
            #4;
            if ({pc,hist,valid} !== {exp_pc,exp_hist,exp_valid})
                $fatal(1,"feedback %d: %h %h %d expected %h %h %d",i,pc,hist,valid,exp_pc,exp_hist,exp_valid);
            clk = 1;
            #4;
            if (exp_valid && {taken,provider} !== {exp_taken,exp_provider})
                $fatal(1,"lookup %d: %d/%d expected %d/%d",i,taken,provider,exp_taken,exp_provider);
            clk = 0;
            #2;
        end
        $display("PASS %0d clocks",i);
        $finish;
    end
endmodule
