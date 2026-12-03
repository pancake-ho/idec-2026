"""Ordinary dense spatial CNN. Baseline forward never applies V25H transforms."""
import math
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

def fake(x,lo,hi):
    z=torch.clamp(x,min=lo,max=hi);return z+(torch.round(z)-z).detach()

class BaselineCNN(nn.Module):
    def __init__(self):
        super().__init__();self.c1=nn.Conv2d(1,4,5);self.c2=nn.Conv2d(4,8,5);self.fc=nn.Linear(128,3)
        self.quant=None
    def qw(self,w,e):return fake(w/2.**e,-128,127)*2.**e
    def qb(self,b,e):return fake(b/2.**e,-2**31,2**31-1)*2.**e
    def qa(self,x,e):return fake(x/2.**e,0,2047)*2.**e
    def forward(self,x,maps=False):
        if x.ndim!=4 or tuple(x.shape[1:])!=(1,28,28):raise ValueError('N1x28x28 input')
        if self.quant is None:
            a=F.max_pool2d(F.relu(self.c1(x)),2);b=F.max_pool2d(F.relu(self.c2(a)),2);s=self.fc(b.flatten(1))
        else:
            q=self.quant
            a=F.conv2d(x,self.qw(self.c1.weight,q['ew1']),self.qb(self.c1.bias,-8+q['ew1']))
            a=F.max_pool2d(self.qa(a,q['ea1']),2)
            b=F.conv2d(a,self.qw(self.c2.weight,q['ew2']),self.qb(self.c2.bias,q['ea1']+q['ew2']))
            b=F.max_pool2d(self.qa(b,q['ea2']),2)
            s=F.linear(b.flatten(1),self.qw(self.fc.weight,q['ewfc']),self.qb(self.fc.bias,q['ea2']+q['ewfc']))
        return (s,a,b) if maps else s
    @torch.no_grad()
    def calibrate(self,x):
        exp=lambda v:math.ceil(math.log2(max(float(v),1e-12)))
        e1=exp(self.c1.weight.abs().max()/127);e2=exp(self.c2.weight.abs().max()/127);ef=exp(self.fc.weight.abs().max()/127)
        y=F.conv2d(x,self.qw(self.c1.weight,e1),self.qb(self.c1.bias,-8+e1))
        a1=max(exp(y.clamp(min=0).max()/2047),-8+e1);a=F.max_pool2d(self.qa(y,a1),2)
        y=F.conv2d(a,self.qw(self.c2.weight,e2),self.qb(self.c2.bias,a1+e2));a2=max(exp(y.clamp(min=0).max()/2047),a1+e2)
        self.quant=dict(ew1=e1,ew2=e2,ewfc=ef,ea1=a1,ea2=a2)
        if not 0<=a1+8-e1<=31 or not 0<=a2-a1-e2<=31:raise ValueError('unsupported shift')
    @torch.no_grad()
    def export_integer(self):
        if self.quant is None:raise ValueError('calibrate first')
        q=self.quant;arr=lambda v:v.detach().cpu().double().numpy()
        enc=lambda w,e:np.clip(np.rint(arr(w)/2.**e),-128,127).astype(np.int64)
        def bias(b,e):
            z=np.rint(arr(b)/2.**e)
            if z.min()<-2**31 or z.max()>2**31-1:raise OverflowError('bias overflow')
            return z.astype(np.int64)
        p=dict(q1=enc(self.c1.weight,q['ew1']),q2=enc(self.c2.weight,q['ew2']),qfc=enc(self.fc.weight,q['ewfc']),
               b1=bias(self.c1.bias,-8+q['ew1']),b2=bias(self.c2.bias,q['ea1']+q['ew2']),bfc=bias(self.fc.bias,q['ea2']+q['ewfc']),
               s1=np.array(q['ea1']+8-q['ew1']),s2=np.array(q['ea2']-q['ea1']-q['ew2']))
        from integer import validate
        validate(p);return p
