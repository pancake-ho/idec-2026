"""Exact inference for the exported 2/3-channel model, with floor inverse and RNE activations."""
import json
from pathlib import Path
import numpy as np
from .spec import SHAPES,LANE_BW8
from .transforms import BM,GM,INVERSE,DIVISIONS,tiles,inverse,direct_conv
from .coding import quantize,shift_products,single_terms

def i32(x):
    x=np.asarray(x,np.int64)
    if x.size and (x.min()<-(1<<31) or x.max()>=(1<<31)):
        raise OverflowError('signed32 arithmetic contract exceeded')
    return x

def rne(x,shift):
    x=np.asarray(x,np.int64);s=int(shift)
    if not 0<=s<=31:raise ValueError('shift must be 0..31')
    if s==0:return x.copy()
    base=x>>s;rem=x-(base<<s);half=1<<(s-1)
    return base+((rem>half)|((rem==half)&((base&1)!=0)))

def mode(p):return str(np.asarray(p['mode']).item())

def validate(p):
    name=mode(p)
    if name != 'v28a_dash':raise ValueError('unknown exported mode')
    wb=np.asarray(p['weight_bits'])
    if wb.shape!=(3,) or not np.issubdtype(wb.dtype,np.integer) or not np.all((wb>=2)&(wb<=8)):raise ValueError('weight bit contract')
    for k,shape in SHAPES.items():
        a=np.asarray(p[k])
        if a.shape!=shape or not np.issubdtype(a.dtype,np.integer):raise ValueError(k+' shape/type')
    for k in ('s1','s2'):
        a=np.asarray(p[k])
        if a.ndim or not np.issubdtype(a.dtype,np.integer) or not 0<=int(a)<=31:raise ValueError(k+' shift')
    for k,b in zip(('q1_sp','q2_sp','qfc'),p['weight_bits']):
        if np.min(p[k])<-(1<<(b-1)) or np.max(p[k])>=(1<<(b-1)):raise ValueError(k+' coefficient range')
    for td,bits in (('q1_td',int(wb[0])),('q2_td',int(wb[1]))):
        q,_=quantize(p[td],np.array(LANE_BW8)-(8-bits),'pot1')
        if not np.array_equal(q,p[td]):raise ValueError('invalid transformed PoT codes')
    terms=np.asarray(p['fc_terms'])
    if terms.shape!=(4,48,2) or not np.issubdtype(terms.dtype,np.integer):raise ValueError('SP2 term shape/type')
    single_terms(terms)
    if not np.array_equal(terms.sum(-1),p['qfc']):raise ValueError('SP2 reconstruction mismatch')
    q,t=quantize(p['qfc'],int(wb[2]),'sp2')
    if not np.array_equal(q,p['qfc']) or not np.array_equal(t,terms):raise ValueError('invalid SP2 codes/decomposition')
    for k in ('b1','b2','bfc'):i32(p[k])
    return name

def transformed_conv(x,q,method='mul'):
    bt=tiles(x);n,ic,h,w,_=bt.shape;oc=q.shape[0]
    out=np.zeros((n,oc,h,w,4),np.int64)
    for o in range(oc):
        for i in range(ic):
            if method=='mul':p=bt[:,i]*q[o,i]
            elif method=='shift':p=shift_products(bt[:,i],q[o,i])
            else:raise ValueError('mul or shift arithmetic required')
            out[:,o]+=inverse(p)
    return i32(out)

def pool_codes(raw,b,shift):
    raw=i32(raw+np.asarray(b)[None,:,None,None,None])
    return np.clip(rne(raw,shift),0,255).max(-1).astype(np.int64)

def infer(x,p,method='mul',check=True):
    name=validate(p) if check else mode(p)
    x=np.asarray(x)
    single=x.ndim==2
    if single:x=x[None]
    if x.ndim!=3 or x.shape[1:]!=(28,28) or not np.issubdtype(x.dtype,np.integer) or x.min()<0 or x.max()>255:
        raise ValueError('N,28,28 unsigned-byte input required')
    if method not in ('mul','shift'):raise ValueError('mul/shift backend required')
    p1=pool_codes(transformed_conv(x[:,None],p['q1_td'],method),p['b1'],p['s1'])
    p2=pool_codes(transformed_conv(p1,p['q2_td'],method),p['b2'],p['s2'])
    flat=p2.reshape(len(x),48)
    if method=='mul':scores=flat@p['qfc'].T
    else:
        scores=np.zeros((len(x),4),np.int64)
        for cls in range(4):
            for term in range(2):scores[:,cls]+=shift_products(flat,p['fc_terms'][cls,:,term]).sum(-1)
    scores=i32(scores+p['bfc']);decisions=scores.argmax(1)
    result=dict(pool1=p1,pool2=p2,scores=scores,decision=decisions)
    return {k:v[0] for k,v in result.items()} if single else result

def bits_for(lo,hi):
    for b in range(1,64):
        if lo>=-(1<<(b-1)) and hi<(1<<(b-1)):return b
    raise OverflowError('range beyond int64')

def interval_scale(lo,hi,c):
    return min(lo*c,hi*c),max(lo*c,hi*c)

def range_report(p):
    """Conservative full-U8 proofs, not bounds observed on the training samples."""
    name=validate(p)
    bmin=(np.minimum(BM,0)*255).sum(1);bmax=(np.maximum(BM,0)*255).sum(1)
    conv=np.concatenate((p['q1_td'].reshape(2,49),p['q2_td'].reshape(6,49)))
    bounds=[]; layer_bounds=[]
    for co in conv:
        products=np.array([interval_scale(int(lo),int(hi),int(c)) for lo,hi,c in zip(bmin,bmax,co)])
        bounds.append(products)
        ylo=np.zeros(4,np.int64);yhi=np.zeros(4,np.int64)
        for mat,div in zip(INVERSE,DIVISIONS):
            lo=np.minimum(mat,0)@products[:,1]+np.maximum(mat,0)@products[:,0]
            hi=np.minimum(mat,0)@products[:,0]+np.maximum(mat,0)@products[:,1]
            ylo+=lo//div;yhi+=hi//div
        layer_bounds.append((ylo,yhi))
    for o in range(2):
        lo,hi=layer_bounds[o];i32(lo+p['b1'][o]);i32(hi+p['b1'][o])
    for o in range(3):
        lo=sum(layer_bounds[2+2*o+i][0] for i in range(2))
        hi=sum(layer_bounds[2+2*o+i][1] for i in range(2))
        i32(lo+p['b2'][o]);i32(hi+p['b2'][o])
    flo=(np.minimum(p['qfc'],0)*255).sum(1)+p['bfc']
    fhi=(np.maximum(p['qfc'],0)*255).sum(1)+p['bfc'];i32(flo);i32(fhi)
    for t in range(p['fc_terms'].shape[-1]):
        i32((np.minimum(p['fc_terms'][...,t],0)*255).sum(1))
        i32((np.maximum(p['fc_terms'][...,t],0)*255).sum(1))
    return dict(status='PASS_FULL_U8_INTERVAL_BOUNDS',activation_code_range=[0,255],
                conv_coefficients=conv.tolist(),conv_product_bounds=np.asarray(bounds).tolist(),
                B_bounds=np.stack((bmin,bmax),-1).tolist(),
                fc_score_bounds=np.stack((flo,fhi),-1).tolist(),
                note='Recomputed for these DASH coefficients; legacy MNIST lane widths are not reused.')

def load(path):
    with np.load(path,allow_pickle=False) as f:return {k:f[k] for k in f.files}
