import sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from arithmetic import conv_direct
def packed(x,bits):return sum((int(v)&((1<<bits)-1))<<(bits*k) for k,v in enumerate(x.ravel()))
def main():
    r=np.random.default_rng(261014);lines=[]
    for j in range(256):
        mode=j%2;x=r.integers(0,2048,(6,6));w=r.integers(-128,128,(5,5));a=r.integers(0,2048,48);b=r.integers(-128,128,48)
        if j<8:x.fill(0 if j<2 else 2047);w.fill(-128 if j%4<2 else 127)
        y=conv_direct(x[None],w[None,None])[0];s=int(a@b)
        lines.append(f'{mode:x} {j:04x} {packed(x,11):099x} {packed(w,8):050x} {packed(a,11):132x} {packed(b,8):096x} {packed(y,32):032x} {s&0xffffffff:08x}\n')
    (ROOT/'tests/fixtures/engine_vectors.txt').write_text(''.join(lines))
if __name__=='__main__':main()
