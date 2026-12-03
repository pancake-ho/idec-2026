"""SEPARATE migration probe; never modifies or exports the baseline weights.

Not an optimized RTL implementation, not a certified candidate, not a PPA tool.
Uses the baseline LSB for restored arithmetic; independent TD projection changes
outputs, so accuracy must be re-evaluated. No test data are read.
"""
import argparse,json
from pathlib import Path
import numpy as np
from td import kernels,conv_coeff,G49
from integer import load,infer,pool
from data import load as data_load,validate_splits,metrics,sha256

def codebook(bits,terms):
    vals={0:()};powers=[1<<i for i in range(bits)]
    for p in powers:
        vals[p]=(p,);vals[-p]=(-p,)
    if terms==2:
        for i,p in enumerate(powers):
            for q in powers[:i]:
                for a in [-p,p]:
                    for b in [-q,q]:vals.setdefault(a+b,(a,b))
    return {v:t for v,t in vals.items() if -(1<<(bits-1))<=v<(1<<(bits-1))}

def project(a,bits,terms):
    a=np.asarray(a,np.int64);tab=codebook(bits,terms);vals=sorted(tab)
    q=np.empty_like(a)
    for x in np.unique(a):
        v=min(vals,key=lambda v:(abs(v-int(x)),len(tab[v]),abs(v),v));q[a==x]=v
    return q,tab

def td_pot(q,spatial_bits):
    u=kernels(q);out=np.empty_like(u)
    for j,g in enumerate(G49):
        lo=int((g.clip(0)*-(1<<(spatial_bits-1))+g.clip(max=0)*((1<<(spatial_bits-1))-1)).sum())
        hi=int((g.clip(0)*((1<<(spatial_bits-1))-1)+g.clip(max=0)*-(1<<(spatial_bits-1))).sum())
        b=next(b for b in range(2,17) if -(1<<(b-1))<=lo and hi<(1<<(b-1)))
        out[...,j],_=project(u[...,j],b,1)
    return out

def candidate(p,prune_channels=False,thresholds=(0,0,0)):
    a=p['q1'].copy();b=p['q2'].copy();f=p['qfc'].copy()
    c1=np.arange(4);c2=np.arange(8)
    if prune_channels:
        c1=np.sort(np.argsort(np.abs(a).sum((1,2,3)))[-3:])
        c2=np.sort(np.argsort(np.abs(b[:,c1]).sum((1,2,3)))[-6:])
    a=a[c1];b=b[c2][:,c1];f=f.reshape(3,8,16)[:,c2].reshape(3,-1)
    for w,t in zip([a,b,f],thresholds):w[np.abs(w)<t]=0
    u1=td_pot(a>>3,5);u2=td_pot(b>>2,6);fc,tab=project(f>>2,6,2)
    for v in np.unique(fc):assert sum(tab[int(v)])==v and len(tab[int(v)])<=2
    return dict(u1=u1,u2=u2,qfc=fc,b1=p['b1'][c1],b2=p['b2'][c2],bfc=p['bfc'],
                s1=int(p['s1'])+3,s2=int(p['s2'])+3,c1=c1,c2=c2)

def infer_candidate(x,c):
    # W8->W5 shift3; Pool1 A11->A8 adds3. Restore coefficients to baseline LSB.
    a=pool(conv_coeff(x[None],c['u1'])*8,c['b1'],c['s1'],8)
    # Pool1 LSB grew8x and W8->W6 LSB grew4x: restore factor32.
    b=pool(conv_coeff(a,c['u2'])*32,c['b2'],c['s2'],8)
    s=(c['qfc']@b.ravel())*32+c['bfc'];return int(np.argmax(s))

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--weights',required=True);ap.add_argument('--train',required=True)
    ap.add_argument('--validation',required=True);ap.add_argument('--out',required=True);a=ap.parse_args()
    w=Path(a.weights);m=json.loads((w/'manifest.json').read_text());p=load(w/'weights_int.npz')
    t=data_load(a.train);v=data_load(a.validation);validate_splits(t,v)
    if int(p['s1'])+3>31 or int(p['s2'])+3>31:raise ValueError('candidate activation shift unsupported')
    if m.get('train_sha256') and m['train_sha256']!=sha256(a.train):raise ValueError('training set provenance mismatch')
    report=dict(status='MIGRATION_PROBE_ONLY_NOT_ACCEPTED',weight_provenance=m['provenance'],ppa='NOT_MEASURED',test='NOT_READ',candidates={})
    pred=np.asarray([infer(x,p)['decision'] for x in v['x']]);report['baseline_validation']=metrics(v['y'],pred,v['profile'])
    for name,prune,thr in [('full_PoT1_SP2_A8',False,(0,0,0)),('ch3_6_PoT1_SP2_A8',True,(0,0,0)),('ch3_6_T16_8_8',True,(16,8,8))]:
        c=candidate(p,prune,thr);pred=np.asarray([infer_candidate(x,c) for x in v['x']])
        report['candidates'][name]=dict(validation=metrics(v['y'],pred,v['profile']),
            kept_conv1=c['c1'].tolist(),kept_conv2=c['c2'].tolist(),
            coefficient_zero_fraction=[float((c[k]==0).mean()) for k in ['u1','u2','qfc']],
            conv_requests=len(c['c1'])*144+len(c['c2'])*len(c['c1'])*16,
            fc_temporal_requests=3*((len(c['c2'])*16+47)//48)*2,
            note='Post-training projection only. Requires QAT/fine-tuning, acceptance gate, new optimized RTL and PPA.')
    out=Path(a.out);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(report,indent=2)+'\n')
if __name__=='__main__':main()
