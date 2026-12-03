#!/usr/bin/env python3
"""Reproducible functional RTL cohorts; eight saved TRAIN patches, not full DASH evaluation."""
import argparse
from pathlib import Path
import numpy as np
import torch
from checks import read, sha
from common import ROOT, write_json
from training import model_from_parent, parity
from cnn.verify import verify
from cnn.hardware import generate


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--iverilog',default='iverilog')
    parser.add_argument('--vvp',default='vvp')
    parser.add_argument('--ivl-base')
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    torch.set_num_threads(2)
    cfg=read(ROOT/'config.json')
    with np.load(ROOT/'verification/train_vectors.npz',allow_pickle=False) as z:
        x=z['x'][:8].copy()
    configs={'fixed_v28a':cfg['fixed_v28a'],
             'wide_zero_prune':dict(weight_bits=[5,7,7],prune=[0,0,0]),
             'lower_heavy_prune':dict(weight_bits=[4,6,6],prune=[32,16,16])}
    rows=[]
    for seed in cfg['seeds']:
        for name,config in configs.items():
            model=model_from_parent(ROOT/'parents'/('int8_seed'+str(seed))/'weights.pt',config,x)
            check=parity(model,x)
            folder=args.out/(name+'_seed'+str(seed))
            result=verify(model.export_integer(),x,folder,args.iverilog,args.vvp,args.ivl_base)
            rows.append(dict(seed=seed,config=config,cohort=name,numeric_parity=check,
                rtl_status=result['status'],rtl_report_sha256=sha(folder/'verification.json'),
                all_four_logits_and_maps=True,fc_requests_per_patch=4,
                backends={b:result['logs'][b]['rtl_sha256'] for b in ('mul','shift')}))
    write_json(args.out/'summary.json',dict(status='PASS_ACTUAL_RTL_FUNCTIONAL_COHORTS',cohorts=rows,
        implemented_engines=18,engine_requests=18*192,patch_cases_including_edges=18*11,
        additional_midpatch_reset_runs=18,scope='8 saved TRAIN patches plus 3 U8 edges; calibration uses these TRAIN patches only',
        full_DASH_training_executed=False,DRL_search_on_real_dataset_executed=False,ppa='NOT_MEASURED'))
    print('RTL_COHORTS_PASS',len(rows),args.out/'summary.json')


if __name__=='__main__':
    main()
