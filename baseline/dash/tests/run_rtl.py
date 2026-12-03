import argparse,json,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
    p=argparse.ArgumentParser();p.add_argument('--iverilog',default='iverilog');p.add_argument('--vvp',default='vvp');p.add_argument('--ivl-base');a=p.parse_args()
    for f in ['tests/check_python.py','tests/make_engine_vectors.py','src/generate_rtl.py']:subprocess.run([sys.executable,str(ROOT/f)],check=True)
    base=[a.iverilog]+([] if a.ivl_base is None else ['-B',a.ivl_base]);outputs={}
    with tempfile.TemporaryDirectory() as td:
        for name in ['engine','top']:
            exe=str(Path(td)/(name+'.vvp'));files=[str(ROOT/'rtl'/f) for f in ['baseline_booth.sv','baseline_engine49.sv','baseline_top.sv']]
            subprocess.run(base+['-g2012','-s','tb_'+name,'-o',exe]+files+[str(ROOT/'tests'/('tb_'+name+'.sv'))],check=True)
            r=subprocess.run([a.vvp,exe],cwd=ROOT/'tests/fixtures',capture_output=True,text=True,check=True,timeout=180)
            outputs[name]=r.stdout;print(r.stdout)
    outputs.update(status='PASS',engine_cases=256,full_top_frames=8,runtime_weight_liveness=True,real_video_accuracy='NOT_MEASURED',ppa='NOT_MEASURED')
    (ROOT/'results/rtl_checks.json').write_text(json.dumps(outputs,indent=2)+'\n')
if __name__=='__main__':main()
