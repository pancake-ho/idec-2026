`timescale 1ps/1ps
// Identical PPA interface, fixed trained constants, no debug-logit output ports.
module dash_chip(input wire clk,rst_n,input wire [7:0] data_in,output wire [1:0] decision,output wire valid_out_6);
wire [127:0] unused_logits;
v28_dash_top u_dut(clk,rst_n,data_in,decision,valid_out_6,unused_logits);endmodule
