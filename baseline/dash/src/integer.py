"""Dense W8/A11 baseline reference. No V25H coding, pruning or fixed TD ROM."""
import json
from pathlib import Path
import numpy as np
from arithmetic import conv_direct,assert_i32
from td import conv as conv_pfdw
from spec import BASELINE,DISABLED,NAME

def rne_shift(x,s):
    x=np.asarray(x,np.int64);s=int(s)
    if not 0<=s<=31:raise ValueError('shift 0..31 required')
    if s==0:return x.copy()
    b=x>>s;r=x-(b<<s);half=1<<(s-1)
    return b+((r>half)|((r==half)&((b&1)!=0)))

def pool(raw,b,shift,bits=11):
    raw=raw+np.asarray(b)[:,None,None];assert_i32(raw)
    z=np.clip(rne_shift(raw,shift),0,(1<<bits)-1);ch,h,w=z.shape
    return z.reshape(ch,h//2,2,w//2,2).max((2,4))

def validate(p):
    shapes=dict(q1=(4,1,5,5),q2=(8,4,5,5),qfc=(3,128),b1=(4,),b2=(8,),bfc=(3,))
    for k,sh in shapes.items():
        z=np.asarray(p[k])
        if z.shape!=sh or not np.issubdtype(z.dtype,np.integer):raise ValueError(k+' shape/dtype')
        if k.startswith('q') and (z.min()<-128 or z.max()>127):raise ValueError(k+' W8 range')
        if k.startswith('b'):assert_i32(z)
    for k in ['s1','s2']:
        z=np.asarray(p[k])
        if z.ndim or not np.issubdtype(z.dtype,np.integer) or not 0<=int(z)<=31:raise ValueError(k+' shift')
    for w,b,mx in [(p['q1'],p['b1'],255),(p['q2'],p['b2'],2047),(p['qfc'],p['bfc'],2047)]:
        w=w.reshape(len(b),-1)
        assert_i32(mx*np.minimum(w,0).sum(1)+b);assert_i32(mx*np.maximum(w,0).sum(1)+b)

def infer(x,p,method='direct'):
    validate(p);x=np.asarray(x)
    if x.shape!=(28,28) or not np.issubdtype(x.dtype,np.integer) or x.min()<0 or x.max()>255:raise ValueError('input range/shape')
    fn={'direct':conv_direct,'pfdw':conv_pfdw}[method]
    a=pool(fn(x[None],p['q1']),p['b1'],p['s1']);b=pool(fn(a,p['q2']),p['b2'],p['s2'])
    scores=p['qfc']@b.ravel()+p['bfc'];assert_i32(scores)
    return dict(pool1=a,pool2=b,scores=scores,decision=int(np.argmax(scores)))

def load(path):
    with np.load(path,allow_pickle=False) as f:return {k:f[k] for k in f.files}

def export(p,out,provenance='UNSPECIFIED'):
    validate(p);d=Path(out);d.mkdir(parents=True,exist_ok=True);np.savez_compressed(d/'weights_int.npz',**p)
    for k in ['q1','q2','qfc','b1','b2','bfc']:
        bits=8 if k.startswith('q') else 32
        (d/(k+'.mem')).write_text(''.join(f'{int(v)&((1<<bits)-1):0{bits//4}x}\n' for v in p[k].ravel()))
    # Ordered runtime writes, not an inference-time hard-wired weight ROM.
    writes=[]
    for kind,k in enumerate(['q1','q2','qfc','b1','b2','bfc','s1','s2']):
        for addr,v in enumerate(np.asarray(p[k]).ravel()):writes.append((kind<<48)|(addr<<32)|(int(v)&0xffffffff))
    (d/'config_writes.mem').write_text(''.join(f'{v:013x}\n' for v in writes))
    (d/'manifest.json').write_text(json.dumps(dict(model=NAME,baseline=BASELINE,optimization_applied=DISABLED,
        provenance=provenance,s1=int(p['s1']),s2=int(p['s2']),configuration_writes=len(writes),
        flatten='CHW',weight_layout='OIHW',weight_storage='runtime-programmable spatial registers'),indent=2)+'\n')
