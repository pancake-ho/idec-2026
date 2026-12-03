"""49-lane B/G/A transforms compatible with the supplied V25H convention.

Baseline coefficients remain unrestricted G(q). Approximate TD coefficients are
only used by the SEPARATE applicability probe, never by the baseline forward.
"""
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from arithmetic import A,B,G,BLOCKS

def matrices():
    bm=np.zeros((49,36),np.int64);gm=np.zeros((49,25),np.int64);off=0
    for r,c,kr,kc in BLOCKS:
        for i in range(kr+1):
            for j in range(kc+1):
                lane=off+i*(kc+1)+j
                for u in range(kr+1):
                    for v in range(kc+1):bm[lane,(r+u)*6+c+v]=B[kr][i,u]*B[kc][j,v]
                for u in range(kr):
                    for v in range(kc):gm[lane,(r+u)*5+c+v]=G[kr][i,u]*G[kc][j,v]
        off+=(kr+1)*(kc+1)
    return bm,gm
B49,G49=matrices()

def inverse(products):
    p=np.asarray(products,np.int64);y=np.zeros(p.shape[:-1]+(2,2),np.int64);off=0
    for r,c,kr,kc in BLOCKS:
        n=(kr+1)*(kc+1);block=p[...,off:off+n].reshape(p.shape[:-1]+(kr+1,kc+1))
        z=np.einsum('ar,...rs,bs->...ab',A[kr],block,A[kc])
        # Arithmetic floor shift is intentional, including approximated TD codes.
        y+=z//((2 if kr==3 else 1)*(2 if kc==3 else 1));off+=n
    return y

def kernels(q):return np.asarray(q,np.int64).reshape(np.asarray(q).shape[:-2]+(25,))@G49.T

def tile(x,q):return inverse((np.asarray(x,np.int64).ravel()@B49.T)*kernels(q))

def conv_coeff(x,u):
    x=np.asarray(x,np.int64);u=np.asarray(u,np.int64);oc,ic=u.shape[:2]
    sw=sliding_window_view(x,(6,6),axis=(1,2))[:,::2,::2]
    h,w=sw.shape[1:3];b=sw.reshape(ic,h,w,36)@B49.T
    out=np.zeros((oc,h,w,2,2),np.int64)
    for o in range(oc):
        for i in range(ic):out[o]+=inverse(b[i]*u[o,i])
    return out.transpose(0,1,3,2,4).reshape(oc,h*2,w*2)

def conv(x,q):return conv_coeff(x,kernels(q))
