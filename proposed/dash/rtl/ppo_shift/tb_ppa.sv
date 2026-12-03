`timescale 1ps/1ps
module tb_ppa;
parameter HALF_PERIOD_PS=375;
reg clk=0,rst_n=0;reg [7:0] data_in=0;wire [1:0] decision;wire valid_out_6;
dash_chip dut(clk,rst_n,data_in,decision,valid_out_6);
always #(HALF_PERIOD_PS)clk=~clk;
reg [7:0] pixels[0:8623];reg [1:0] expected[0:10];integer n,j,cycles;
initial begin
$readmemh("pixels.hex",pixels);$readmemh("decision.hex",expected);
for(n=0;n<11;n=n+1)begin
rst_n=0;data_in=0;repeat(3)@(negedge clk);rst_n=1;@(negedge clk);
for(j=0;j<784;j=j+1)begin data_in=pixels[n*784+j];@(negedge clk);end
data_in=0;cycles=784;while(!valid_out_6&&cycles<3000)begin @(negedge clk);cycles=cycles+1;end
if(!valid_out_6||decision!==expected[n])$fatal(1,"FAIL PPA-interface case=%0d decision=%0d expected=%0d",n,decision,expected[n]);
$display("PASS PPA-interface case=%0d cycles=%0d",n,cycles);
repeat(4)@(negedge clk);
end
$display("PASS PPA interface all cases");$finish;end endmodule
