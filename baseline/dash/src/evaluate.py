"""Read independent test ONLY after baseline/optimization choices are frozen."""
import argparse,json
import numpy as np
from pathlib import Path
from data import load,metrics,validate_splits
from integer import infer
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--model',required=True);ap.add_argument('--train',required=True)
    ap.add_argument('--validation',required=True);ap.add_argument('--test',required=True);ap.add_argument('--out',required=True);a=ap.parse_args()
    p=load(a.model);t=load(a.train);v=load(a.validation);s=load(a.test);audit=validate_splits(t,v,s)
    pred=np.asarray([infer(x,p)['decision'] for x in s['x']]);m=metrics(s['y'],pred,s['profile'])
    m['source_audit']=audit;out=Path(a.out);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(m,indent=2)+'\n')
if __name__=='__main__':main()
