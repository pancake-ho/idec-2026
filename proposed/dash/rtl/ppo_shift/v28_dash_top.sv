`timescale 1ps/1ps
module v28_dash_top(input wire clk,rst_n,input wire [7:0] data_in,
 output wire [1:0] decision,output wire valid_out_6,output wire [127:0] logits);
 v28_dash_core u_core(clk,rst_n,data_in,decision,valid_out_6,logits);
endmodule
