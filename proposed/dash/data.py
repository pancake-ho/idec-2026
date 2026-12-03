"""Only saved DASH train/validation are visible to the design search."""
import numpy as np
from checks import read, sha, require
from contracts import load_split, audit_splits
from common import ROOT, write_json, subset


def prepare(adv, cfg, folder):
    manifest = read(ROOT / 'parents/manifest.json')
    inputs, datasets = {}, {}
    for split in ('train', 'validation'):
        path = adv / 'runs/avc4/data' / (split + '.npz')
        require(sha(path) == manifest['data_sha256'][split], 'Dataset identity changed: ' + str(path))
        inputs[str(path)] = sha(path)
        datasets[split] = load_split(path)
    audit = audit_splits(datasets['train'], datasets['validation'])
    parents = {}
    for seed in cfg['seeds']:
        folder_parent = ROOT / 'parents' / ('int8_seed' + str(seed))
        for file, field in [('weights.pt', 'checkpoint_sha256'), ('weights_int.npz', 'integer_sha256')]:
            path = folder_parent / file
            require(sha(path) == manifest['models'][str(seed)][field], 'Bundled parent changed')
            inputs[str(path)] = sha(path)
        parents[seed] = folder_parent / 'weights.pt'
    tr, va = datasets['train'], datasets['validation']
    rng = np.random.default_rng(cfg['calibration_seed'])
    calibration = np.sort(rng.choice(len(tr['y']), min(cfg['calibration_samples'], len(tr['y'])), replace=False))
    # Group by the source segment, retaining all representations/patches in one fold.
    keys = np.array([str(v) + '|' + str(g) for v, g in zip(va['video_id'], va['group_id'])])
    rng = np.random.default_rng(cfg['split_seed'])
    for attempt in range(10000):
        selected = set()
        for title in np.unique(va['video_id']):
            groups = sorted(set(keys[va['video_id'] == title].tolist()))
            require(len(groups) >= 2, 'Need at least two source groups per title')
            selected.update(rng.permutation(groups)[:len(groups) // 2].tolist())
        search = np.flatnonzero(np.isin(keys, list(selected)))
        selection = np.flatnonzero(~np.isin(keys, list(selected)))
        if all(np.all(np.bincount(va['y'][ids], minlength=4) > 0) for ids in (search, selection)):
            break
    else:
        raise ValueError('Could not form group-disjoint four-class validation folds')
    require(not set(keys[search]) & set(keys[selection]), 'Search/selection source overlap')
    report = dict(original_split_audit=audit, inputs_sha256=inputs,
                  calibration_train_sample_ids=tr['sample_id'][calibration].tolist(),
                  new_validation_folds={}, validation_was_previously_used_for_parent_selection=True,
                  fold_claim='Group-disjoint for this new search; not fresh independent holdout content', test_arrays_opened=False)
    for name, ids in [('search', search), ('selection', selection)]:
        report['new_validation_folds'][name] = dict(n=len(ids), class_counts=np.bincount(va['y'][ids], minlength=4).tolist(),
            groups=sorted(set(keys[ids])), sample_ids=va['sample_id'][ids].tolist())
    if (folder / 'input_audit.json').exists():
        require(read(folder / 'input_audit.json')['inputs_sha256'] == inputs, 'Resume input audit differs')
    else:
        write_json(folder / 'input_audit.json', report)
    return dict(data={'train': tr, 'search': subset(va, search), 'selection': subset(va, selection), 'validation': va},
                calibration=tr['x'][calibration], parents=parents, inputs=inputs,
                data_sha256=manifest['data_sha256'], audit=report)
