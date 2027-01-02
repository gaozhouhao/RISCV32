// One register cut inside the ALU. Carry select on 16-bit slices and a 3+3
// barrel shifter leave the final selection and ROB writes in stage 2.
`ifdef PIPE
`define SEGMENT always @(posedge clk)
`define CAPTURE <=
`else
`define SEGMENT always @*
`define CAPTURE =
`endif
module split_alu(input clk, input [63:0] a, b, input [3:0] op, input sub, output [63:0] y);
    wire [63:0] rhs = b ^ {64{sub}};
    wire word = op >= 10;
    wire sign = (op == 7 && a[63]) || (op == 14 && a[31]);
    wire [63:0] src = word ? {{32{sign}},a[31:0]} : a;

    reg [16:0] low;
    reg [50:0] high0, high1;
    wire [3:0] carry;
    assign carry[0] = low[16];
    wire [63:0] total;
    assign total[15:0] = low[15:0];
    for (genvar j=0; j<3; j=j+1) begin: chunk
        wire [16:0] x = {1'b0, a[(j+1)*16+:16]};
        wire [16:0] z = {1'b0, rhs[(j+1)*16+:16]};
        `SEGMENT begin
            high0[j*17+:17] `CAPTURE x + z;
            high1[j*17+:17] `CAPTURE x + z + 1;
        end
        assign {carry[j+1],total[(j+1)*16+:16]} =
            carry[j] ? high1[j*17+:17] : high0[j*17+:17];
    end
    reg [63:0] left, right, logical;
    reg [2:0] amount;
    reg [3:0] code;
    reg extend, signs_differ, less_if_different;
    `SEGMENT begin
        low `CAPTURE {1'b0,a[15:0]} + {1'b0,rhs[15:0]} + sub;
        signs_differ `CAPTURE a[63] ^ b[63];
        less_if_different `CAPTURE (op == 8) ? a[63] : b[63];
        logical `CAPTURE op == 2 ? (a & b) : op == 3 ? (a | b) : (a ^ b);
        left `CAPTURE a << b[2:0];
        right `CAPTURE $signed({sign,src}) >>> b[2:0];
        extend `CAPTURE sign;
        amount `CAPTURE {b[5] && !word, b[4:3]};
        code `CAPTURE op;
    end

    wire [63:0] l = left << {amount,3'b0};
    wire [63:0] r = $signed({extend,right}) >>> {amount,3'b0};
    reg [63:0] wide;
    always @* begin
        case (code)
            0,1,10,11: wide = total;
            2,3,4: wide = logical;
            5,12: wide = l;
            6,7,13,14: wide = r;
            8,9: wide = {63'b0, signs_differ ? less_if_different : total[63]};
            default: wide = 64'hffff;
        endcase
    end
    assign y = code >= 10 ? {{32{wide[31]}},wide[31:0]} : wide;
endmodule
`undef SEGMENT
`undef CAPTURE
