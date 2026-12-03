`timescale 1ns/1ps
module tb_top;
 reg clk=0;always #5 clk=~clk;
 reg rst_n=0,cvalid=0,start=0,iv=0,oready=0;reg [3:0] kind=0;reg [9:0] addr=0;
 reg [31:0] data=0;reg [7:0] pixel=0;wire cr,ir,busy,ov,err;wire [1:0] cls;wire [95:0] logits;
 baseline_top dut(clk,rst_n,cvalid,kind,addr,data,cr,start,iv,pixel,ir,busy,ov,oready,cls,logits,err);
 reg [51:0] writes[0:1300];reg [7:0] pixels[0:783];reg [31:0] expected[0:2];
 integer model,n,i,j,waited,cycle=0,started,total=0;reg [95:0] held,prior;reg signed [31:0] best;reg [1:0] winner;
 always @(posedge clk)cycle=cycle+1;
 initial begin
  repeat(3)@(negedge clk);rst_n=1;
  for(model=0;model<2;model=model+1)begin
   $readmemh($sformatf("model%0d/config_writes.mem",model),writes);
   for(i=0;i<1301;i=i+1)begin
    if(!cr)$fatal(1,"cfg readiness");cvalid=1;kind=writes[i][51:48];addr=writes[i][41:32];data=writes[i][31:0];@(negedge clk);
   end
   cvalid=0;
   for(n=0;n<4;n=n+1)begin
    $readmemh($sformatf("input_%0d.mem",n),pixels);$readmemh($sformatf("expected_%0d_%0d.mem",model,n),expected);
    start=1;started=cycle;@(negedge clk);start=0;
    for(i=0;i<784;i=i+1)begin
     if(!ir)$fatal(1,"input readiness");if(i%37==0)begin iv=0;@(negedge clk);end
     iv=1;pixel=pixels[i];@(negedge clk);
    end
    iv=0;waited=0;while(!ov && waited<20000)begin @(negedge clk);waited=waited+1;end
    if(!ov || err)$fatal(1,"timeout/config error");
    if(logits!=={expected[2],expected[1],expected[0]})$fatal(1,"logit model%0d image%0d got %h expected %h",model,n,logits,{expected[2],expected[1],expected[0]});
    best=$signed(expected[0]);winner=0;for(j=1;j<3;j=j+1)if($signed(expected[j])>best)begin best=$signed(expected[j]);winner=j;end
    if(cls!==winner)$fatal(1,"argmax");
    if(n==2)begin
     if(model==0)prior=logits;else if(logits===prior)$fatal(1,"runtime weights inactive");
    end
    held=logits;repeat(4)begin @(negedge clk);if(!ov || logits!==held)$fatal(1,"output hold");end
    $display("PASS baseline top model=%0d image=%0d class=%0d cycles_including_stalls_hold=%0d",model,n,cls,cycle-started);
    total=total+1;oready=1;@(negedge clk);oready=0;
   end
  end
  if(total!=8)$fatal(1,"frame count");$display("PASS eight frames, runtime weight replacement, exact integer scores");$finish;
 end
endmodule
