import sys,json
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from arithmetic import conv_direct
from td import tile
from integer import rne_shift,infer,export,load
from data import ssim_local,grade
from spec import counts,DISABLED

def fixture(seed):
    r=np.random.default_rng(seed)
    return dict(q1=r.integers(-128,128,(4,1,5,5),dtype=np.int64),q2=r.integers(-128,128,(8,4,5,5),dtype=np.int64),
                qfc=r.integers(-128,128,(3,128),dtype=np.int64),b1=r.integers(-500,500,4,dtype=np.int64),
                b2=r.integers(-500,500,8,dtype=np.int64),bfc=r.integers(-500,500,3,dtype=np.int64),s1=np.array(6),s2=np.array(11))
def main():
    r=np.random.default_rng(2026);p=fixture(2026);q=fixture(2027)
    for j in range(1000):
        x=r.integers(0,2048,(6,6));w=r.integers(-128,128,(5,5))
        if j<4:x.fill(0 if j%2==0 else 2047)
        assert np.array_equal(tile(x,w),conv_direct(x[None],w[None,None])[0])
    # The block removed by the old AdaptCNN MUST contribute in this baseline.
    x=np.zeros((6,6),np.int64);w=np.zeros((5,5),np.int64);x[4,4]=17;w[4,4]=3
    assert tile(x,w)[0,0]==51
    vals=np.arange(-4096,4097,dtype=np.int64)
    for s in range(32):assert np.array_equal(rne_shift(vals,s),np.rint(vals/2.**s).astype(np.int64))
    images=[np.zeros((28,28),np.uint8),np.full((28,28),255,np.uint8),r.integers(0,256,(28,28),dtype=np.uint8),((np.indices((28,28)).sum(0)%2)*255).astype(np.uint8)]
    for weights in [p,q]:
        for x in images:
            a=infer(x,weights);b=infer(x,weights,'pfdw')
            for k in a:assert np.array_equal(a[k],b[k])
    assert not np.array_equal(infer(images[2],p)['scores'],infer(images[2],q)['scores'])
    assert abs(ssim_local(images[2],images[2])-1)<1e-12
    assert grade(.97)==0 and grade(.9)==1 and grade(.899)==2
    assert not any(DISABLED.values())
    dst=ROOT/'tests/fixtures'
    for n,weights in enumerate([p,q]):
        export(weights,dst/f'model{n}','SYNTHETIC_RANDOM_FIXTURE')
        for k in weights:assert np.array_equal(weights[k],load(dst/f'model{n}/weights_int.npz')[k])
    (dst/'NOTICE.txt').write_text('Random synthetic weights for arithmetic/liveness checks only. Not trained video-quality models.\n')
    for i,x in enumerate(images):
        (dst/f'input_{i}.mem').write_text(''.join(f'{int(v):02x}\n' for v in x.ravel()))
    for n,weights in enumerate([p,q]):
        for i,x in enumerate(images):
            z=infer(x,weights)['scores'];(dst/f'expected_{n}_{i}.mem').write_text(''.join(f'{int(v)&0xffffffff:08x}\n' for v in z))
    report=dict(status='PASS',tile_cases=1000,network_cases=8,rounding_values=len(vals)*32,
        bottom_right_block_live=True,changing_weights_changes_logits=True,all_v25h_flags_disabled=True,
        label_identity_boundaries=True,export_roundtrip=True,counts=counts(),real_video_accuracy='NOT_MEASURED',ppa='NOT_MEASURED')
    (ROOT/'results/python_checks.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
if __name__=='__main__':main()
