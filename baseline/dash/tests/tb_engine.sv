`timescale 1ns/1ps
module tb_engine;
 reg clk=0;always #5 clk=~clk;
 reg rst_n=0,valid=0,mode=0;reg [15:0] tag=0;reg [395:0] tile=0;reg [199:0] ker=0;
 reg [527:0] fca=0;reg [383:0] fcw=0;wire rv,rf;wire [15:0] rt;wire [127:0] ry;wire signed [31:0] rs;
 baseline_engine49 dut(clk,rst_n,valid,mode,tag,tile,ker,fca,fcw,rv,rf,rt,ry,rs);
 reg [127:0] wanted_tile[0:255];reg [31:0] wanted_sum[0:255];reg wanted_fc[0:255];integer accepted[0:255];
 integer f,n,rc,cycle=0,checked=0;reg [127:0] tmpy;reg [31:0] tmps;
 always @(posedge clk)begin
  cycle=cycle+1;
  if(rst_n && valid)accepted[tag]=cycle;
  #1;
  if(rst_n && rv)begin
   if(cycle-accepted[rt]!=6)$fatal(1,"latency");
   if(rf!==wanted_fc[rt])$fatal(1,"mode/tag");
   if(rf)begin if(rs!==wanted_sum[rt])$fatal(1,"FC tag %0d",rt);end
   else if(ry!==wanted_tile[rt])$fatal(1,"Conv tag %0d got %h expected %h",rt,ry,wanted_tile[rt]);
   checked=checked+1;
  end
 end
 initial begin
  repeat(3)@(negedge clk);rst_n=1;f=$fopen("engine_vectors.txt","r");if(!f)$fatal(1,"vectors missing");
  for(n=0;n<256;n=n+1)begin
   rc=$fscanf(f,"%h %h %h %h %h %h %h %h\n",mode,tag,tile,ker,fca,fcw,tmpy,tmps);if(rc!=8)$fatal(1,"vector format");
   wanted_tile[tag]=tmpy;wanted_sum[tag]=tmps;wanted_fc[tag]=mode;valid=1;@(negedge clk);
   if(n%19==0)begin valid=0;@(negedge clk);end
  end
  valid=0;repeat(10)@(negedge clk);if(checked!=256)$fatal(1,"responses");
  $display("PASS baseline engine: 256 conv/FC cases, II1, edge offset6, bubbles");$finish;
 end
endmodule
