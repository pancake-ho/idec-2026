"""Train ONLY the baseline: FP32 then ordinary dense W8/A11 QAT; no V25H."""
import argparse,copy,json,random
from pathlib import Path
import numpy as np
import torch
from torch.nn import functional as F
from model import BaselineCNN
from data import load,validate_splits,metrics,sha256
from integer import infer,export

@torch.no_grad()
def evaluate(m,d):
    dev=next(m.parameters()).device;dtype=next(m.parameters()).dtype;m.eval();pred=[]
    for i in range(0,len(d['x']),128):
        x=torch.from_numpy(d['x'][i:i+128])[:,None].to(dev,dtype)/256;pred.extend(m(x).argmax(1).cpu().numpy())
    return metrics(d['y'],np.asarray(pred),d['profile'])

def fit(m,t,v,epochs,lr,seed):
    opt=torch.optim.AdamW(m.parameters(),lr=lr,weight_decay=1e-4);rng=np.random.default_rng(seed)
    pair=t['profile']*3+t['y'];cnt=np.bincount(pair,minlength=9)
    if np.any(cnt[3:9]==0):raise ValueError('Each codec needs all three training classes')
    prob=1/cnt[pair];prob/=prob.sum();best=-1;state=copy.deepcopy(m.state_dict());hist=[];dev=next(m.parameters()).device
    for ep in range(epochs):
        ids=rng.choice(len(pair),len(pair),replace=True,p=prob);losses=[];m.train()
        for i in range(0,len(ids),64):
            ix=ids[i:i+64];x=torch.from_numpy(t['x'][ix])[:,None].to(dev).float()/256;y=torch.from_numpy(t['y'][ix]).to(dev).long()
            opt.zero_grad();loss=F.cross_entropy(m(x),y);loss.backward();opt.step();losses.append(float(loss))
        met=evaluate(m,v);f1=met['overall']['macro_f1'];hist.append(dict(epoch=ep+1,loss=float(np.mean(losses)),metrics=met))
        print(ep+1,round(f1,4),flush=True)
        if f1>best:best=f1;state=copy.deepcopy(m.state_dict())
    m.load_state_dict(state);return hist

def audit(m,d,p):
    m=m.cpu().double().eval();q=m.quant;count=0
    for j in np.linspace(0,len(d['x'])-1,min(8,len(d['x'])),dtype=int):
        ref=infer(d['x'][j],p);pf=infer(d['x'][j],p,'pfdw')
        for k in ref:assert np.array_equal(ref[k],pf[k])
        with torch.no_grad():z,a,b=m(torch.tensor(d['x'][j],dtype=torch.float64)[None,None]/256,True)
        for key,t,e in [('pool1',a,q['ea1']),('pool2',b,q['ea2']),('scores',z,q['ea2']+q['ewfc'])]:
            assert np.array_equal(np.rint(t[0].numpy()/2.**e).astype(np.int64),ref[key]),key
        count+=1
    return count

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--train',required=True);ap.add_argument('--validation',required=True);ap.add_argument('--out',required=True)
    ap.add_argument('--seed',type=int,default=2026);ap.add_argument('--fp-epochs',type=int,default=40);ap.add_argument('--qat-epochs',type=int,default=15)
    ap.add_argument('--device',default='cpu');ap.add_argument('--synthetic-smoke',action='store_true');a=ap.parse_args()
    if min(a.fp_epochs,a.qat_epochs)<=0:raise ValueError('positive epoch count required')
    random.seed(a.seed);np.random.seed(a.seed);torch.manual_seed(a.seed);torch.set_num_threads(2)
    t=load(a.train);v=load(a.validation);split=validate_splits(t,v);m=BaselineCNN().to(a.device);hist={}
    hist['fp32']=fit(m,t,v,a.fp_epochs,1e-3,a.seed)
    ix=np.random.default_rng(a.seed).choice(len(t['x']),min(1024,len(t['x'])),replace=False)
    m.calibrate(torch.from_numpy(t['x'][ix])[:,None].to(a.device).float()/256)
    hist['qat_w8_a11']=fit(m,t,v,a.qat_epochs,2e-4,a.seed+1);p=m.export_integer();checked=audit(m,v,p)
    provenance='SYNTHETIC_SMOKE_ONLY' if a.synthetic_smoke else 'TRAINED_BASELINE_TEST_AND_PPA_PENDING'
    out=Path(a.out);export(p,out,provenance)
    pred=np.asarray([infer(x,p)['decision'] for x in v['x']]);manifest=json.loads((out/'manifest.json').read_text())
    manifest.update(train_sha256=sha256(a.train),validation_sha256=sha256(a.validation),seed=a.seed);(out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    torch.save(dict(state=m.state_dict(),quant=m.quant),out/'model.pt')
    (out/'training_report.json').write_text(json.dumps(dict(status=provenance,torch_version=torch.__version__,split_audit=split,
        history=hist,quant=m.quant,integer_validation=metrics(v['y'],pred,v['profile']),crosschecks=checked,
        test='NOT_READ',ppa='NOT_MEASURED'),indent=2)+'\n');print(provenance)
if __name__=='__main__':main()
