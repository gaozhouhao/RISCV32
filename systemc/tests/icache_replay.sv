// Drive the unmodified ICACHE.sv from RV64IM request/response traces.
// No simulated CPU logic here. Sample RTL outputs before each rising edge.
module icache_replay;
    bit clk, reset, flush;
    AXI_IF cpu();
    AXI_IF mem();
    ICACHE dut(clk, reset, flush, cpu, mem);
    string filename;
    integer fd, cycle, count;
    logic [2:0] expected_state;
    logic [31:0] expected_data, refill_base;
    logic expected_valid;

    initial begin
        if (!$value$plusargs("trace=%s", filename)) $fatal(1, "missing trace");
        fd = $fopen(filename, "r");
        if (fd == 0) $fatal(1, "cannot read %s", filename);
        reset = 1;
        #5 clk = 1;
        #5 clk = 0;
        reset = 0;
        while (!$feof(fd)) begin
            count = $fscanf(fd, "%d %d %b %b %h %b %b %h %b %b %h %b\n",
                cycle, expected_state, flush, cpu.arvalid, cpu.araddr, cpu.rready,
                expected_valid, expected_data, mem.arready, mem.rvalid, mem.rdata, mem.rlast);
            if (count != 12) $fatal(1, "invalid trace near %0d", cycle);
            #4;
            if (dut.state !== expected_state ||
                cpu.arready !== (expected_state == 0) || cpu.rvalid !== expected_valid ||
                mem.arvalid !== (expected_state == 3) || mem.rready !== (expected_state == 4))
                $fatal(1, "handshake mismatch at %0d", cycle);
            if (cpu.arvalid) begin
                if (!cpu.arready) $fatal(1, "request not accepted at %0d", cycle);
                refill_base = cpu.araddr & 32'hfffffff0;
            end
            if (cpu.rvalid && (cpu.rdata !== expected_data || cpu.rresp !== 0))
                $fatal(1, "response mismatch at %0d", cycle);
            if (mem.arvalid && (mem.araddr !== refill_base || mem.arsize !== 2 ||
                                mem.arlen !== 3 || mem.arburst !== 1))
                $fatal(1, "burst mismatch at %0d", cycle);
            #1 clk = 1;
            #5 clk = 0;
        end
        $fclose(fd);
        if (cycle == 0) $fatal(1, "empty trace");
        $display("PASS ICACHE.sv %s, %0d cycles", filename, cycle);
        $finish;
    end
endmodule
