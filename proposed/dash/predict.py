#!/usr/bin/env python3
"""Run the frozen PPO-selected integer application; no DRL policy at inference."""
import argparse
from pathlib import Path
import numpy as np
from checks import read, sha, require
from common import write_json
from cnn.integer import load, infer


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model-dir',required=True,type=Path)
    parser.add_argument('--input',required=True,type=Path)
    parser.add_argument('--out',required=True,type=Path)
    args=parser.parse_args()
    require(args.out.suffix=='.npz','Output filename must end with .npz')
    require(args.input.resolve()!=args.out.resolve(),'Output overlaps input')
    require(not args.out.with_suffix('.json').exists(),'Output metadata exists; choose a new filename')
    require(not args.out.exists(),'Output exists; choose a new output filename')
    info=read(args.model_dir/'application.json')
    require(sha(args.model_dir/'weights_int.npz')==info['integer_sha256'],'Frozen application parameters changed')
    p=load(args.model_dir/'weights_int.npz')
    with np.load(args.input,allow_pickle=False) as z:
        x=z['x'].copy()
    require(x.dtype==np.uint8 and x.ndim==3 and tuple(x.shape[1:])==(28,28) and len(x)>0,'Expected nonempty uint8 N,28,28 input')
    scores=[]
    for start in range(0,len(x),64):
        scores.append(infer(x[start:start+64],p,'shift')['scores'])
    scores=np.concatenate(scores)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    np.savez_compressed(args.out,prediction=scores.argmax(1),integer_scores=scores,
        real_scores=scores.astype(float)*2.**int(p['score_exponent']))
    write_json(args.out.with_suffix('.json'),dict(n=len(x),freeze_id=info['freeze_id'],classes=info['classes'],
        scope='Patch SSIM grade proxy; no runtime DRL or ABR decisions; logits are not calibrated probabilities'))
    print('PREDICTIONS',args.out)


if __name__=='__main__':
    main()
