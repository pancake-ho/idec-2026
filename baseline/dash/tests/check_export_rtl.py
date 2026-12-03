"""Run a freshly trained baseline in the runtime-configurable full RTL."""
import argparse,json,subprocess,sys,tempfile
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from integer import load,export,infer
from data import sha256
def main():
    p=argparse.ArgumentParser();p.add_argument('--weights',required=True);p.add_argument('--data',required=True);p.add_argument('--out',required=True)
    p.add_argument('--iverilog',default='iverilog');p.add_argument('--vvp',default='vvp');p.add_argument('--ivl-base');a=p.parse_args()
    w=Path(a.weights);m=json.loads((w/'manifest.json').read_text());params=load(w/'weights_int.npz');d=load(a.data)
    if any(m['optimization_applied'].values()):raise ValueError('baseline weights only')
    if len(d['x'])<4:raise ValueError('four patches required')
    ids=np.linspace(0,len(d['x'])-1,4,dtype=int)
    with tempfile.TemporaryDirectory() as td:
        t=Path(td)
        for n in range(2):export(params,t/f'model{n}',m['provenance'])
        for i,j in enumerate(ids):
            x=d['x'][j];(t/f'input_{i}.mem').write_text(''.join(f'{int(v):02x}\n' for v in x.ravel()))
            s=infer(x,params)['scores']
            for n in range(2):(t/f'expected_{n}_{i}.mem').write_text(''.join(f'{int(v)&0xffffffff:08x}\n' for v in s))
        # The same model is loaded twice; random-weight liveness is checked by run_rtl.py.
        tb=(ROOT/'tests/tb_top.sv').read_text().replace('else if(logits===prior)$fatal(1,"runtime weights inactive");','else prior=logits;')
        (t/'tb_top.sv').write_text(tb);exe=str(t/'check.vvp')
        base=[a.iverilog]+([] if a.ivl_base is None else ['-B',a.ivl_base])
        files=[str(ROOT/'rtl'/f) for f in ['baseline_booth.sv','baseline_engine49.sv','baseline_top.sv']]
        subprocess.run(base+['-g2012','-s','tb_top','-o',exe]+files+[str(t/'tb_top.sv')],check=True)
        r=subprocess.run([a.vvp,exe],cwd=td,capture_output=True,text=True,check=True,timeout=180)
    out=Path(a.out);out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(dict(status='PASS',provenance=m['provenance'],weights_sha256=sha256(w/'weights_int.npz'),
        data_sha256=sha256(a.data),sample_indices=ids.tolist(),unique_patch_checks=4,transactions=8,stdout=r.stdout),indent=2)+'\n');print(r.stdout)
if __name__=='__main__':main()
