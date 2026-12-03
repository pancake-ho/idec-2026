"""Fixed four-grade task, train-only features, and split identity checks."""
from pathlib import Path
import numpy as np
from checks import validate_dataset, require, split_check


def load_split(path, allow_test=False):
    path=Path(path)
    require(path.name in (('train.npz','validation.npz','test.npz') if allow_test else ('train.npz','validation.npz')),
            'Test access requires the frozen evaluation phase')
    with np.load(path,allow_pickle=False) as z:
        d={k:z[k] for k in z.files}
    validate_dataset(d)
    n=len(d['y'])
    for key,shape in [('metadata',(n,3)),('handcrafted',(n,9))]:
        require(key in d and d[key].shape==shape and np.isfinite(d[key]).all(),key+' contract failed')
    require(np.allclose(d['handcrafted'][:,:3],d['metadata'],rtol=0,atol=1e-10),'Control metadata mismatch')
    # Recompute observable spatial features. Neither reference pixels nor SSIM enter them.
    spatial=[]
    for start in range(0,n,256):
        x=d['x'][start:start+256].astype(float)/255
        spatial.append(np.stack([x.mean((1,2)),x.std((1,2)),np.abs(np.diff(x,axis=1)).mean((1,2)),
            np.abs(np.diff(x,axis=2)).mean((1,2)),(np.diff(x,2,axis=1)**2).mean((1,2)),
            (np.diff(x,2,axis=2)**2).mean((1,2))],axis=1))
    require(np.allclose(np.concatenate(spatial),d['handcrafted'][:,3:],rtol=0,atol=1e-10),'Observable spatial feature mismatch')
    for key in ('ssim','video_id','source_sha256','segment_start','segment_duration','guard_seconds','representation_index'):
        require(key in d and d[key].shape==(n,),'Missing temporal/target field: '+key)
    s=d['ssim'];require(np.isfinite(s).all() and np.all((s>=-1)&(s<=1)),'Invalid saved SSIM')
    expected=np.where(s>=.95,0,np.where(s>=.90,1,np.where(s>.80,2,3)))
    require(np.array_equal(expected,d['y']),'Saved SSIM-to-label mapping mismatch')
    for key in ('segment_start','segment_duration','guard_seconds'):
        require(np.isfinite(d[key]).all(),'Nonfinite '+key)
    require(np.all(d['segment_duration']>0) and np.all(d['guard_seconds']>=0),'Invalid source spans')
    return d


def audit_splits(*datasets):
    spans=[];pairs=0
    for d in datasets:
        spans.append(set(zip(*(d[k].tolist() for k in ['video_id','source_sha256','segment_start','segment_duration','guard_seconds']))))
    for i in range(len(datasets)):
        for j in range(i):
            split_check(datasets[i],datasets[j])
            for vi,hi,si,di,gi in spans[i]:
                for vj,hj,sj,dj,gj in spans[j]:
                    if vi!=vj and hi!=hj:continue
                    pairs+=1
                    require(max(si,sj)-min(si+di,sj+dj)>=max(gi,gj)-1e-6,'Temporal guard violated')
    return dict(sample_ids_disjoint=True,segment_groups_disjoint=True,temporal_guard_recomputed=True,
        saved_ssim_to_label_mapping_checked=True,reference_pixel_ssim_recomputed=False,
        compared_source_span_pairs=pairs,content_disjoint=False,
        class_counts=[np.bincount(d['y'],minlength=4).tolist() for d in datasets])
