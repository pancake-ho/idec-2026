`timescale 1ns/1ps
// Ordinary radix-4 Booth. General signed coefficients, no PoT/SP2 coding.
module baseline_booth #(parameter AW=14,BW=12)(
 input wire signed [AW-1:0] a,input wire signed [BW-1:0] b,
 output wire signed [AW+BW-1:0] p);
 localparam NG=(BW+1)/2,CW=AW+BW+2,NP=2**$clog2(NG);
 reg [2*NG:0] y;reg signed [CW-1:0] ae,pp[0:NG-1];integer i;
 always @* begin
  y=0;ae={{(CW-AW){a[AW-1]}},a};
  for(i=0;i<BW;i=i+1)y[i+1]=b[i];
  for(i=BW;i<2*NG;i=i+1)y[i+1]=b[BW-1];
  for(i=0;i<NG;i=i+1)begin
   case(y[2*i+:3])
    3'b001,3'b010:pp[i]=ae<<<(2*i);
    3'b011:pp[i]=ae<<<(2*i+1);
    3'b100:pp[i]=(-ae)<<<(2*i+1);
    3'b101,3'b110:pp[i]=(-ae)<<<(2*i);
    default:pp[i]=0;
   endcase
  end
 end
 wire signed [CW-1:0] tree[0:2*NP-2];genvar k;
 generate for(k=0;k<NP;k=k+1)begin
  if(k<NG)assign tree[NP-1+k]=pp[k];else assign tree[NP-1+k]=0;
 end
 for(k=0;k<NP-1;k=k+1)begin assign tree[k]=tree[2*k+1]+tree[2*k+2];end endgenerate
 assign p=tree[0][AW+BW-1:0];
endmodule
