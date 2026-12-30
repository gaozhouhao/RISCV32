// All stimulus comes from the Python reference, aligned to acceptance edges.
// Check output after rising edge i against request at edge i-2.
module tb;
  localparam W = `WAYS;
  localparam N = `LENGTH;
  reg clk, valid;
  reg [1:0] op;
  reg [31:0] addr;
  reg [2:0] f3;
  reg [63:0] wdata;
  reg [W-1:0] install_way;
  wire response, hit;
  wire [63:0] result;
  wire [W-1:0] dirty_out;
  l1hit dut(.*);
  reg [191:0] v[0:N-1];
  integer i;
  initial begin
    $readmemh("vectors.hex",v);
    clk = 0;
    for (i=0; i<N; i=i+1) begin
      valid = v[i][191];
      op = v[i][190:189];
      addr = v[i][188:157];
      f3 = v[i][156:154];
      wdata = v[i][153:90];
      install_way = v[i][82+:W];
      #5 clk = 1;
      #4;
      if (i>=2) begin
        if (response !== v[i-2][81])
          $fatal(1, "valid mismatch at %0d", i);
        if (response && hit !== v[i-2][80])
          $fatal(1, "hit mismatch at %0d", i);
        if (response && v[i-2][190:189]==0) begin
          if (dirty_out !== v[i-2][72+:W])
            $fatal(1, "dirty mismatch at %0d, got %h want %h", i,dirty_out,v[i-2][72+:W]);
          if (hit && result !== v[i-2][63:0])
            $fatal(1, "result mismatch at %0d, got %h want %h", i,result,v[i-2][63:0]);
        end
      end
      #1 clk = 0;
    end
    $display("PASS %0d cycles, latency=2", N);
    $finish;
  end
endmodule
