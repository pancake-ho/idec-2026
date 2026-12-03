"""Dataset and metric checks for frozen V25 train/validation diagnostics."""
import csv
import hashlib
import json
from pathlib import Path
import numpy as np

CLASSES = ('excellent', 'great', 'good', 'poor')


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()


def read(path):
    return json.loads(Path(path).read_text())


def save(path, obj):
    Path(path).write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False)+'\n')


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def metrics(y, pred):
    y, pred = np.asarray(y), np.asarray(pred)
    require(y.ndim == 1 and len(y) and y.shape == pred.shape, 'Invalid metric shapes')
    require(np.issubdtype(y.dtype, np.integer) and np.issubdtype(pred.dtype, np.integer), 'Integer labels required')
    require(bool(np.all((y >= 0) & (y < 4) & (pred >= 0) & (pred < 4))), 'Class index outside 0..3')
    cm = np.bincount(4*y.astype(np.int64)+pred, minlength=16).reshape(4,4)
    support, predicted, tp = cm.sum(1), cm.sum(0), np.diag(cm)
    def div(a, b):
        return np.divide(a, b, out=np.zeros_like(a, dtype=float), where=b != 0)
    recall, precision = div(tp, support), div(tp, predicted)
    uniform_f1 = None
    if np.all(support):
        normalized = cm/support[:,None]/4
        uniform_f1 = float(div(2*np.diag(normalized), normalized.sum(1)+normalized.sum(0)).mean())
    return dict(n=len(y), accuracy=float(tp.sum()/len(y)), macro_f1=float(div(2*tp,support+predicted).mean()),
        class_names=list(CLASSES), class_support=support.tolist(), predicted_counts=predicted.tolist(),
        class_recall=recall.tolist(), class_precision=precision.tolist(), confusion=cm.tolist(),
        balanced_accuracy=float(recall.mean()), uniform_prior_macro_f1=uniform_f1,
        poor_as_excellent_count=int(cm[3,0]), poor_recall=float(recall[3]),
        poor_as_excellent_rate=float(cm[3,0]/support[3]) if support[3] else None,
        grade_mae=float(np.abs(pred.astype(np.int64)-y).mean()))


def validate_dataset(data):
    require(all(k in data for k in ('x','y','video_id','group_id','sample_id')), 'Required dataset keys missing')
    x,y = data['x'],data['y'];n=len(y)
    require(x.dtype == np.uint8 and x.shape == (n,28,28) and n > 0, 'Expected nonempty uint8 [N,28,28]')
    require(y.shape == (n,) and np.issubdtype(y.dtype,np.integer), 'Expected integer labels [N]')
    require(bool(np.all((y>=0)&(y<4))), 'Labels must be 0..3')
    for key in ('video_id','group_id','sample_id'):
        require(data[key].shape == (n,) and data[key].dtype.kind in 'US', key+' must be a string vector')
    require(len(set(data['sample_id'].tolist())) == n, 'Duplicate sample_id within split')
    require(bool(np.all(np.bincount(y,minlength=4)>0)), 'All four classes required in this diagnostic cohort')
    if 'synthetic_smoke' in data:
        require(not bool(np.asarray(data['synthetic_smoke']).item()), 'Synthetic dataset rejected')
    return n


def load_dataset(path):
    path=Path(path)
    require(path.name in ('train.npz','validation.npz'), 'Only train.npz and validation.npz may be loaded')
    with np.load(path,allow_pickle=False) as z:
        data={k:z[k] for k in ('x','y','video_id','group_id','sample_id')}
        if 'synthetic_smoke' in z: data['synthetic_smoke']=z['synthetic_smoke']
        extras={}
        for k in z.files:
            if k in data: continue
            try:
                a=z[k];item=dict(shape=list(a.shape),dtype=str(a.dtype))
                if a.ndim==0 and a.dtype.kind in 'biufUS':
                    value=a.item()
                    item['value']=str(value) if isinstance(value,float) and not np.isfinite(value) else value
                if a.shape==data['y'].shape and a.dtype.kind in 'iuf' and any(t in k.lower() for t in ('psnr','ssim','vmaf','score','degrad')):
                    item['by_class']={}
                    for c in range(4):
                        selected=a[data['y']==c];finite=selected[np.isfinite(selected)]
                        item['by_class'][str(c)]=dict(n=len(selected),nonfinite=int((~np.isfinite(selected)).sum()),
                            min=float(finite.min()) if len(finite) else None,
                            median=float(np.median(finite)) if len(finite) else None,
                            max=float(finite.max()) if len(finite) else None)
                extras[k]=item
            except ValueError:
                extras[k]=dict(note='Object metadata skipped; pickle is disabled')
    validate_dataset(data)
    return data,extras


def group_keys(data):
    return [str(v)+'|'+str(g) for v,g in zip(data['video_id'],data['group_id'])]


def split_check(train,validation):
    sample_overlap=set(train['sample_id'].tolist()) & set(validation['sample_id'].tolist())
    group_overlap=set(group_keys(train)) & set(group_keys(validation))
    require(not sample_overlap,'Train/validation sample IDs overlap')
    require(not group_overlap,'Train/validation temporal groups overlap')
    return dict(sample_ids_disjoint=True,segment_groups_disjoint=True,
        exact_guard_recomputed=False,
        note='Group disjointness checked here. Temporal-guard arithmetic requires the original split configuration.')


def patch_hashes(x):
    return [hashlib.sha256(np.ascontiguousarray(p).tobytes()).hexdigest() for p in x]


def duplicate_summary(hashes,y,ids,groups):
    buckets={}
    for i,h in enumerate(hashes): buckets.setdefault(h,[]).append(i)
    correct_ceiling=0;conflicts=[];duplicate_rows=0
    for h,idx in buckets.items():
        counts=np.bincount(y[idx],minlength=4)
        correct_ceiling+=int(counts.max())
        if len(idx)>1: duplicate_rows+=len(idx)
        if np.count_nonzero(counts)>1:
            conflicts.append(dict(hash=h,n=len(idx),class_counts=counts.tolist(),
                groups=len({groups[i] for i in idx}),sample_ids=[str(ids[i]) for i in idx[:8]]))
    return dict(unique_inputs=len(buckets),rows_in_duplicate_buckets=duplicate_rows,
        conflicting_input_buckets=len(conflicts),rows_in_conflicting_buckets=sum(c['n'] for c in conflicts),
        empirical_deterministic_top1_ceiling=correct_ceiling/len(y),examples=sorted(conflicts,key=lambda d:-d['n'])[:20],
        note='Same bytes with different grades can expose missing local information. This is not proof of a label error or a generalization ceiling.')


def dataset_summary(data,hashes):
    x,y=data['x'],data['y'];groups=group_keys(data)
    std=np.empty(len(x));mean=np.empty(len(x));edge=np.empty(len(x));zero=np.empty(len(x))
    for i in range(0,len(x),512):
        a=x[i:i+512].astype(np.float32)
        std[i:i+len(a)]=a.std((1,2));mean[i:i+len(a)]=a.mean((1,2))
        edge[i:i+len(a)]=(np.abs(np.diff(a,axis=1)).mean((1,2))+np.abs(np.diff(a,axis=2)).mean((1,2)))/2
        zero[i:i+len(a)]=(a==0).mean((1,2))
    def stats(a):
        return dict(min=float(a.min()),median=float(np.median(a)),max=float(a.max()))
    classes={}
    for c in range(4):
        m=y==c
        classes[CLASSES[c]]=dict(n=int(m.sum()),groups=len({g for g,keep in zip(groups,m) if keep}),
            patch_std=stats(std[m]),patch_mean=stats(mean[m]),mean_absolute_neighbor_difference=stats(edge[m]),
            constant_patches=int((std[m]==0).sum()),std_le_one_patches=int((std[m]<=1).sum()),
            zero_pixel_fraction=stats(zero[m]))
    return dict(n=len(y),class_counts=np.bincount(y,minlength=4).tolist(),groups=len(set(groups)),
        videos={str(v):dict(n=int((data['video_id']==v).sum()),groups=len({groups[i] for i in np.flatnonzero(data['video_id']==v)}),
            class_counts=np.bincount(y[data['video_id']==v],minlength=4).tolist()) for v in np.unique(data['video_id'])},
        by_class=classes,duplicates=duplicate_summary(hashes,y,data['sample_id'],groups))


def existing_evidence(root):
    models={}
    for name in ('int8','floor_v25h','rne_v25h'):
        folder=Path(root)/'evidence/models'/name;report=read(folder/'training_report.json')
        with (folder/'history.csv').open() as f: rows=list(csv.DictReader(f))
        scores=[float(r['val_macro_f1']) for r in rows];best=int(np.argmax(scores))
        require(int(rows[best]['epoch'])==report['best_epoch'],'History selected epoch mismatch: '+name)
        require(abs(scores[best]-report['best_validation']['macro_f1'])<1e-12,'History F1 mismatch: '+name)
        models[name]=dict(best_epoch=report['best_epoch'],epoch_zero_validation_f1=scores[0],
            best_validation_f1=scores[best],last_validation_f1=scores[-1],quant=report['quant'],
            sampler=report['config']['sampling'],history=rows,
            parent_checkpoint_sha256=report['parent_checkpoint_sha256'])
    floor,rne=models['floor_v25h'],models['rne_v25h']
    differences={k:dict(floor=floor['quant'].get(k),rne=rne['quant'].get(k)) for k in sorted(set(floor['quant'])|set(rne['quant'])) if floor['quant'].get(k)!=rne['quant'].get(k)}
    return dict(status='EXISTING_EVIDENCE_REVIEWED_NO_NEW_TRAINING',models=models,
        floor_rne_quant_differences=differences,
        interpretation=[
            'Inverse-frequency replacement sampling already used; natural class imbalance is not an untreated training condition.',
            'Coded epoch-zero validation falls relative to the selected INT8 parent; coding/calibration warrants investigation.',
            'Floor/RNE selected models have different activation exponents; not an isolated rounding-only comparison.',
            'No train classification metrics or data-size learning curve are available in these histories.',
            'Sampled online training loss is not the same as deterministic full-train evaluation.'])
