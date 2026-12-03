"""Emit the UNOPTIMIZED 49-multiplier, runtime-G-transform engine.

All lanes share AW14/BW12/PW26. No constants from trained weights are embedded.
"""
from pathlib import Path
import json,math
from arithmetic import A,B,G,BLOCKS
from td import B49,G49
ROOT=Path(__file__).resolve().parents[1]
def add(ts):
    ts=list(ts)
    if not ts:return "32'sd0"
    if len(ts)==1:return ts[0]
    n=len(ts)//2;return '('+add(ts[:n])+' + '+add(ts[n:])+')'
def ext(t,b):return f'$signed({{{{{32-b}{{{t}[{b-1}]}}}}, {t}}})'
def lin(ts):
    v=[]
    for c,t in ts:
        if c:
            z=t if abs(c)==1 else f'({t} <<< {int(math.log2(abs(c)))})'
            v.append(z if c>0 else f'(-{z})')
    return add(v)
def main():
    decl=[];st={i:[] for i in range(1,7)};off=uo=ho=0;blocks=[]
    st[1].append('if(mode[0])begin for(i=0;i<49;i=i+1)begin xa1[i]<=ra[i];wb1[i]<=rb[i];end end else begin')
    st[2].append('if(mode[1])begin for(i=0;i<49;i=i+1)begin a2[i]<=xa1[i];b2[i]<=wb1[i];end end else begin')
    for r,c,kr,kc in BLOCKS:
        ar,ac=kr+1,kc+1;blocks.append((off,uo,ho,kr,kc))
        for x in range(ar):
            for y in range(ac):st[1].append(f'xa1[{off+x*ac+y}]<={lin((int(B[kc][y,j]),ext(f"ra[{(r+x)*6+c+j}]",14)) for j in range(ac))};')
        for x in range(kr):
            for y in range(ac):st[1].append(f'wb1[{uo+x*ac+y}]<={lin((int(G[kc][y,j]),ext(f"rb[{(r+x)*5+c+j}]",8)) for j in range(kc))};')
        for x in range(ar):
            for y in range(ac):
                lane=off+x*ac+y
                st[2].append(f'a2[{lane}]<={lin((int(B[kr][x,j]),ext(f"xa1[{off+j*ac+y}]",14)) for j in range(ar))};')
                st[2].append(f'b2[{lane}]<={lin((int(G[kr][x,j]),ext(f"wb1[{uo+j*ac+y}]",12)) for j in range(kr))};')
        off+=ar*ac;uo+=kr*ac;ho+=ar*2
    st[1]+=[f'wb1[{j}]<=0;' for j in range(uo,49)];st[1].append('end');st[2].append('end')
    st[3].append('for(i=0;i<49;i=i+1)p3[i]<=prod[i];')
    st[4].append('if(!mode[3])begin');st[5].append('if(!mode[4])begin')
    for block,(off,uo,ho,kr,kc) in enumerate(blocks):
        ar,ac=kr+1,kc+1
        for x in range(ar):
            for y in range(2):st[4].append(f'h4[{ho+x*2+y}]<={lin((int(A[kc][y,j]),ext(f"p3[{off+x*ac+j}]",26)) for j in range(ac))};')
        for x in range(2):
            for y in range(2):st[5].append(f'b5[{block*4+x*2+y}]<={lin((int(A[kr][x,j]),f"h4[{ho+j*2+y}]") for j in range(ar))};')
    st[4].append('end else begin')
    for j in range(12):st[4].append(f'f4[{j}]<={add(ext(f"p3[{k}]",26) for k in range(j*4,j*4+4))};')
    st[4].append('end');st[5].append('end else begin')
    for j in range(2):st[5].append(f'f5[{j}]<={add(f"f4[{k}]" for k in range(j*6,j*6+6))};')
    st[5].append('end')
    st[6].append('if(mode[5])fc6<=f5[0]+f5[1];else begin')
    for k in range(4):st[6].append(f'cv6[{k}]<=(b5[{k}] >>> 2)+(b5[{4+k}] >>> 1)+(b5[{8+k}] >>> 1)+b5[{12+k}];')
    st[6].append('end')
    pre='''`timescale 1ns/1ps
// GENERATED. Baseline includes all 49 unrestricted multipliers and runtime G.
module baseline_engine49(
 input wire clk,input wire rst_n,input wire req_valid,input wire req_fc,
 input wire [15:0] req_tag,input wire [395:0] req_tile,input wire [199:0] req_kernel,
 input wire [527:0] req_fca,input wire [383:0] req_fcw,
 output wire rsp_valid,output wire rsp_fc,output wire [15:0] rsp_tag,
 output wire [127:0] rsp_tile,output wire signed [31:0] rsp_sum);
 reg [6:0] v,mode;reg [15:0] tag[0:6];
 reg signed [13:0] ra[0:48],xa1[0:48],a2[0:48];
 reg signed [7:0] rb[0:48];reg signed [11:0] wb1[0:48],b2[0:48];
 wire signed [25:0] prod[0:48];reg signed [25:0] p3[0:48];
 reg signed [31:0] h4[0:27],b5[0:15],f4[0:11],f5[0:1],cv6[0:3],fc6;
 integer i;genvar g;
 generate for(g=0;g<49;g=g+1)begin baseline_booth #(.AW(14),.BW(12)) mul(a2[g],b2[g],prod[g]);end endgenerate
 assign rsp_valid=v[6];assign rsp_fc=mode[6];assign rsp_tag=tag[6];assign rsp_sum=fc6;
 generate for(g=0;g<4;g=g+1)begin assign rsp_tile[g*32+:32]=cv6[g];end endgenerate
 always @(posedge clk)begin
  if(!rst_n)begin v<=0;mode<=0;fc6<=0;for(i=0;i<4;i=i+1)cv6[i]<=0;end
  else begin
   v<={v[5:0],req_valid};mode<={mode[5:0],req_fc};tag[0]<=req_tag;
   for(i=1;i<7;i=i+1)tag[i]<=tag[i-1];
   if(req_valid)begin
    if(req_fc)begin
     for(i=0;i<48;i=i+1)begin ra[i]<=$signed({3'b0,req_fca[i*11+:11]});rb[i]<=$signed(req_fcw[i*8+:8]);end
     ra[48]<=0;rb[48]<=0;
    end else begin
     for(i=0;i<36;i=i+1)ra[i]<=$signed({3'b0,req_tile[i*11+:11]});
     for(i=36;i<49;i=i+1)ra[i]<=0;
     for(i=0;i<25;i=i+1)rb[i]<=$signed(req_kernel[i*8+:8]);
     for(i=25;i<49;i=i+1)rb[i]<=0;
    end
   end
'''
    body='\n'.join(f'if(v[{i-1}])begin\n'+'\n'.join(st[i])+'\nend' for i in range(1,7))
    (ROOT/'rtl/baseline_engine49.sv').write_text(pre+body+'\nend\nend\nendmodule\n')
    bounds=[]
    for i in range(49):
        b=B49[i];g=G49[i];alo=int((b.clip(max=0)*2047).sum());ahi=int((b.clip(0)*2047).sum())
        wlo=int((g.clip(0)*-128+g.clip(max=0)*127).sum());whi=int((g.clip(0)*127+g.clip(max=0)*-128).sum())
        assert -8192<=alo<=ahi<8192 and -2048<=wlo<=whi<2048
        bounds.append(dict(lane=i,activation_min=alo,activation_max=ahi,coefficient_min=wlo,coefficient_max=whi,baseline_aw=14,baseline_bw=12,baseline_pw=26))
    (ROOT/'results/baseline_lane_bounds.json').write_text(json.dumps(bounds,indent=2)+'\n')
if __name__=='__main__':main()
