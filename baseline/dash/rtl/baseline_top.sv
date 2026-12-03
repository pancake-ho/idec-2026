`timescale 1ns/1ps
// Dense C1=4/C2=8 W8/A11 baseline. Runtime-programmable SPATIAL parameters.
module baseline_top(
 input wire clk,input wire rst_n,input wire cfg_valid,input wire [3:0] cfg_kind,
 input wire [9:0] cfg_addr,input wire [31:0] cfg_data,output wire cfg_ready,
 input wire start,input wire in_valid,input wire [7:0] pixel_in,output wire in_ready,
 output wire busy,output reg out_valid,input wire out_ready,
 output reg [1:0] class_id,output wire [95:0] logits,output reg config_error);
 localparam IDLE=0,LOAD=1,ISSUE=2,WAIT_RESULT=3,OUTPUT=4;
 reg [2:0] state;reg [1:0] phase,cls,chunk;reg [9:0] index_in;
 reg [3:0] oc,pr,pc;reg [2:0] ic;reg [4:0] s1,s2;
 reg [7:0] input_mem[0:783];reg [10:0] pool1_mem[0:575],pool2_mem[0:127];
 reg signed [7:0] q1[0:99],q2[0:799],qfc[0:383];
 reg signed [31:0] b1[0:3],b2[0:7],bfc[0:2],accum[0:3],facc,scores[0:2];
 assign cfg_ready=state==IDLE;assign in_ready=state==LOAD;assign busy=state!=IDLE;
 assign logits={scores[2],scores[1],scores[0]};
 reg [395:0] tile;reg [199:0] kernel;reg [527:0] fca;reg [383:0] fcw;
 wire rv,rf;wire [15:0] rt;wire [127:0] result_tile;wire signed [31:0] result_sum;
 baseline_engine49 eng(clk,rst_n,state==ISSUE,phase==2,16'd0,tile,kernel,fca,fcw,rv,rf,rt,result_tile,result_sum);
 integer r,c,k,ix,wi;
 always @*begin
  tile=0;kernel=0;fca=0;fcw=0;ix=0;wi=0;
  if(phase==0)begin
   for(r=0;r<6;r=r+1)for(c=0;c<6;c=c+1)tile[(r*6+c)*11+:11]={3'b0,input_mem[(2*pr+r)*28+2*pc+c]};
   for(r=0;r<25;r=r+1)kernel[r*8+:8]=q1[oc*25+r];
  end else if(phase==1)begin
   for(r=0;r<6;r=r+1)for(c=0;c<6;c=c+1)tile[(r*6+c)*11+:11]=pool1_mem[ic*144+(2*pr+r)*12+2*pc+c];
   for(r=0;r<25;r=r+1)kernel[r*8+:8]=q2[(oc*4+ic)*25+r];
  end else if(phase==2)begin
   for(k=0;k<48;k=k+1)begin
    ix=chunk*48+k;wi=cls*128+ix;
    if(ix<128)begin fca[k*11+:11]=pool2_mem[ix];fcw[k*8+:8]=qfc[wi];end
   end
  end
 end
 function automatic [10:0] quant_positive(input signed [31:0] x,input integer shift);
  reg [32:0] base,rem,half;
  begin
   base=0;rem=0;half=0;
   if(x>0)begin
    base={1'b0,x}>>shift;
    if(shift>0)begin
     rem={1'b0,x}-(base<<shift);half=33'd1<<(shift-1);
     if(rem>half || (rem==half && base[0]))base=base+1;
    end
   end
   if(base>2047)base=2047;quant_positive=base[10:0];
  end
 endfunction
 integer j;reg signed [31:0] sums[0:3],qs[0:3],mx,final_score,best;reg [1:0] winner;
 always @(posedge clk)begin
  if(!rst_n)begin
   state<=IDLE;phase<=0;out_valid<=0;class_id<=0;config_error<=0;s1<=0;s2<=0;
   index_in<=0;oc<=0;pr<=0;pc<=0;ic<=0;chunk<=0;cls<=0;facc<=0;
   for(j=0;j<4;j=j+1)accum[j]<=0;
   for(j=0;j<3;j=j+1)scores[j]<=0;
  end else case(state)
   IDLE:if(cfg_valid)begin
    case(cfg_kind)
     0:if(cfg_addr<100)q1[cfg_addr]<=cfg_data[7:0];else config_error<=1;
     1:if(cfg_addr<800)q2[cfg_addr]<=cfg_data[7:0];else config_error<=1;
     2:if(cfg_addr<384)qfc[cfg_addr]<=cfg_data[7:0];else config_error<=1;
     3:if(cfg_addr<4)b1[cfg_addr]<=cfg_data;else config_error<=1;
     4:if(cfg_addr<8)b2[cfg_addr]<=cfg_data;else config_error<=1;
     5:if(cfg_addr<3)bfc[cfg_addr]<=cfg_data;else config_error<=1;
     6:if(cfg_addr==0 && cfg_data<=31)s1<=cfg_data[4:0];else config_error<=1;
     7:if(cfg_addr==0 && cfg_data<=31)s2<=cfg_data[4:0];else config_error<=1;
     default:config_error<=1;
    endcase
   end else if(start)begin
    state<=LOAD;index_in<=0;phase<=0;oc<=0;pr<=0;pc<=0;ic<=0;chunk<=0;cls<=0;facc<=0;
    for(j=0;j<4;j=j+1)accum[j]<=0;
   end
   LOAD:if(in_valid)begin
    input_mem[index_in]<=pixel_in;if(index_in==783)state<=ISSUE;else index_in<=index_in+1;
   end
   ISSUE:state<=WAIT_RESULT;
   WAIT_RESULT:if(rv)begin
    state<=ISSUE;
    if(phase<2)begin
     for(j=0;j<4;j=j+1)sums[j]=accum[j]+$signed(result_tile[j*32+:32]);
     if(phase==0 || ic==3)begin
      // Baseline quantizes all four spatial outputs BEFORE max pool.
      // No pool-before-quant fusion or reduced-width score formulation.
      for(j=0;j<4;j=j+1)qs[j]=quant_positive(sums[j]+(phase==0?b1[oc]:b2[oc]),phase==0?s1:s2);
      mx=qs[0];for(j=1;j<4;j=j+1)if(qs[j]>mx)mx=qs[j];
      if(phase==0)pool1_mem[oc*144+pr*12+pc]<=mx[10:0];else pool2_mem[oc*16+pr*4+pc]<=mx[10:0];
      for(j=0;j<4;j=j+1)accum[j]<=0;ic<=0;
      if(pc==(phase==0?11:3))begin
       pc<=0;
       if(pr==(phase==0?11:3))begin
        pr<=0;if(oc==(phase==0?3:7))begin oc<=0;phase<=phase+1;end else oc<=oc+1;
       end else pr<=pr+1;
      end else pc<=pc+1;
     end else begin for(j=0;j<4;j=j+1)accum[j]<=sums[j];ic<=ic+1;end
    end else begin
     if(chunk==2)begin
      final_score=facc+result_sum+bfc[cls];scores[cls]<=final_score;facc<=0;chunk<=0;
      if(cls==2)begin
       best=scores[0];winner=0;
       if(scores[1]>best)begin best=scores[1];winner=1;end
       if(final_score>best)winner=2;class_id<=winner;out_valid<=1;state<=OUTPUT;
      end else cls<=cls+1;
     end else begin facc<=facc+result_sum;chunk<=chunk+1;end
    end
   end
   OUTPUT:if(out_ready)begin out_valid<=0;state<=IDLE;end
   default:state<=IDLE;
  endcase
 end
endmodule
