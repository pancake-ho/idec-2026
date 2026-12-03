"""Fixed-parent, paired-sampler QAT and exact arithmetic checks."""
import copy
from pathlib import Path
import numpy as np
import torch
from torch.nn import functional as F
from checks import metrics, require
from common import save_torch, write_json, assert_exact
from cnn.model import V28DASH
from cnn.integer import infer, range_report


def model_from_parent(path, config, calibration):
    # Candidate evaluation must not consume the PPO sampling RNG, including cache hits.
    with torch.random.fork_rng():
        checkpoint = torch.load(path, map_location='cpu', weights_only=True)
        m = V28DASH(config)
        m.load_state_dict(checkpoint['state_dict'])
        m.eval()
        m.calibrate(torch.from_numpy(calibration.copy()).float()[:, None] / 256)
    return m


def save_model(path, model, seed, step):
    save_torch(path, dict(config=model.config, quant=copy.deepcopy(model.quant), seed=seed, step=step,
                          state_dict={k: v.detach().cpu() for k, v in model.state_dict().items()}))


def load_model(path):
    saved = torch.load(path, map_location='cpu', weights_only=True)
    with torch.random.fork_rng():
        m = V28DASH(saved['config'])
    m.load_state_dict(saved['state_dict'])
    m.quant = copy.deepcopy(saved['quant'])
    m.eval()
    return m, saved


def scores_for(p, data, batch=64):
    scores = []
    for start in range(0, len(data['y']), batch):
        scores.append(infer(data['x'][start:start + batch], p, check=False)['scores'])
    return np.concatenate(scores)


@torch.no_grad()
def parity(model, x):
    p = model.export_integer()
    a, b = infer(x, p, 'mul'), infer(x, p, 'shift')
    assert_exact(a, b, 'MUL versus parallel shift/add')
    scores, p1, p2 = model(torch.from_numpy(x.copy()).float()[:, None] / 256, maps=True)
    q = model.quant
    c = dict(scores=(scores / 2.**(q['ea2'] + q['ewfc'])).numpy(),
             pool1=(p1 / 2.**q['ea1']).numpy(), pool2=(p2 / 2.**q['ea2']).numpy(),
             decision=scores.argmax(1).numpy())
    assert_exact(a, c, 'Torch QAT versus exact integer')
    return dict(status='PASS_TORCH_INTEGER_MUL_PARALLEL_SHIFT', n=len(x), full_U8_bounds=range_report(p)['status'])


def qat(ctx, config, seed, cfg, folder, identity):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    tr, va = ctx['data']['train'], ctx['data']['selection']
    model = model_from_parent(ctx['parents'][seed], config, ctx['calibration'])
    optimizer = torch.optim.Adam(model.parameters(), lr=cfg['qat_lr'])
    gen = torch.Generator().manual_seed(seed + 100000)
    weights = torch.from_numpy(1. / np.bincount(tr['y'], minlength=4)[tr['y']])
    x = torch.from_numpy(tr['x'].copy()).float()[:, None] / 256
    y = torch.from_numpy(tr['y'].astype(np.int64))
    history, best, first = [], -1., 0
    resume = folder / 'resume.pt'
    if resume.exists():
        saved = torch.load(resume, map_location='cpu', weights_only=True)
        require(saved['identity'] == identity and saved['config'] == config, 'QAT resume identity differs')
        model.load_state_dict(saved['state_dict'])
        model.quant = saved['quant']
        optimizer.load_state_dict(saved['optimizer'])
        gen.set_state(saved['sampler_rng'])
        history, best, first = saved['history'], saved['best'], saved['step'] + 1
    for step in range(first, cfg['qat_steps'] + 1):
        if step:
            ids = torch.multinomial(weights, cfg['batch_size'], replacement=True, generator=gen)
            optimizer.zero_grad(set_to_none=True)
            loss = F.cross_entropy(model(x[ids]), y[ids])
            require(bool(torch.isfinite(loss)), 'Nonfinite QAT loss')
            loss.backward()
            optimizer.step()
        if step == 0 or step % cfg['qat_eval_every'] == 0 or step == cfg['qat_steps']:
            model.eval()
            p = model.export_integer()
            m = metrics(va['y'], scores_for(p, va, cfg['batch_size']).argmax(1))
            history.append(dict(step=step, selection_macro_f1=m['macro_f1'], selection_poor_as_excellent=m['poor_as_excellent_rate']))
            if m['macro_f1'] > best:
                best = m['macro_f1']
                save_model(folder / 'weights.pt', model, seed, step)
            save_torch(resume, dict(identity=identity, config=config, step=step, state_dict=model.state_dict(),
                quant=copy.deepcopy(model.quant), optimizer=optimizer.state_dict(), sampler_rng=gen.get_state(),
                history=history, best=best))
            write_json(folder / 'history.json', history)
            print('QAT', folder.name, 'step', step, 'selection_F1', round(m['macro_f1'], 6), flush=True)
    chosen, saved = load_model(folder / 'weights.pt')
    p = chosen.export_integer()
    np.savez_compressed(folder / 'weights_int.npz', **p)
    results = {}
    for split in ('train', 'search', 'selection', 'validation'):
        d = ctx['data'][split]
        s = scores_for(p, d, cfg['batch_size'])
        results[split] = metrics(d['y'], s.argmax(1))
        np.savez_compressed(folder / (split + '_outputs.npz'), sample_id=d['sample_id'], y=d['y'], scores=s)
    rng = np.random.default_rng(seed)
    # Random held validation positions, plus all-zero/all-255/checkerboard boundary patterns.
    va_x = ctx['data']['validation']['x']
    examples = va_x[rng.choice(len(va_x), min(32, len(va_x)), replace=False)]
    edge = np.stack([np.zeros((28, 28), np.uint8), np.full((28, 28), 255, np.uint8),
                     (np.indices((28, 28)).sum(0) % 2 * 255).astype(np.uint8)])
    check = parity(chosen, np.concatenate([examples, edge]))
    return dict(config=config, seed=seed, selected_step=saved['step'], metrics=results, history=history,
                numeric_parity=check, test_used_for_selection=False, ppa='NOT_MEASURED')
