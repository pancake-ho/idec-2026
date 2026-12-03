"""Reward uses validation_search only and a named arithmetic payload proxy."""
from pathlib import Path
import numpy as np
import torch
from checks import metrics, read, sha, require
from common import digest, write_json
from cnn.integer import load as load_integer
from cnn.hardware import complexity
from training import model_from_parent, scores_for


class Environment:
    def __init__(self, ctx, cfg, folder, identity):
        self.ctx, self.cfg = ctx, cfg
        self.folder, self.identity = Path(folder), identity
        self.folder.mkdir(parents=True, exist_ok=True)
        self.normalizers = {}
        self.stats = np.zeros((3, 4), np.float32)
        for seed, path in ctx['parents'].items():
            model = model_from_parent(path, cfg['fixed_v28a'], ctx['calibration'])
            self.normalizers[seed] = complexity(model.export_integer())['product_register_payload_bits']
            checkpoint = torch.load(path, map_location='cpu', weights_only=True)
            for layer, name in enumerate(('w1', 'w2', 'wfc')):
                values = checkpoint['state_dict'][name].numpy()
                q = np.rint(np.clip(values / 2.**model.quant['ew8'][layer], -128, 127))
                self.stats[layer] += np.array([np.std(q) / 128, np.mean(abs(q) < 8), np.mean(abs(q) < 32),
                                              cfg['fixed_v28a']['weight_bits'][layer] / 8], np.float32)
        self.stats /= len(ctx['parents'])

    def __call__(self, config):
        key = digest(config)[:20]
        folder = self.folder / key
        result_path = folder / 'result.json'
        if result_path.exists():
            result = read(result_path)
            require(result['identity'] == self.identity and result['config'] == config, 'Candidate cache identity differs')
            for name, value in result['artifact_sha256'].items():
                require(sha(folder / name) == value, 'Candidate cache changed: ' + name)
            return result
        folder.mkdir(parents=True, exist_ok=True)
        per_seed, files = {}, {}
        for seed, parent in self.ctx['parents'].items():
            model = model_from_parent(parent, config, self.ctx['calibration'])
            p = model.export_integer()
            d = self.ctx['data']['search']
            scores = scores_for(p, d, self.cfg['batch_size'])
            m = metrics(d['y'], scores.argmax(1))
            cost = complexity(p)
            per_seed[str(seed)] = dict(metrics=m, complexity=cost,
                complexity_ratio=cost['product_register_payload_bits'] / self.normalizers[seed])
            path = folder / ('seed' + str(seed) + '_integer.npz')
            np.savez_compressed(path, **p)
            files[path.name] = sha(path)
        mean_f1 = float(np.mean([v['metrics']['macro_f1'] for v in per_seed.values()]))
        risk = float(np.mean([v['metrics']['poor_as_excellent_rate'] for v in per_seed.values()]))
        cost = float(np.mean([v['complexity_ratio'] for v in per_seed.values()]))
        reward = mean_f1 - self.cfg['reward']['complexity_weight'] * cost - self.cfg['reward']['poor_as_excellent_weight'] * risk
        result = dict(id=key, identity=self.identity, config=config, per_seed=per_seed, mean_macro_f1=mean_f1,
                      mean_poor_as_excellent=risk, mean_complexity_ratio=cost, reward=reward, artifact_sha256=files,
                      reward_dataset='validation_search', test_opened=False, ppa='NOT_MEASURED')
        write_json(result_path, result)
        print('EVALUATED_DESIGN', key, 'mean_search_F1', round(mean_f1, 6), 'reward', round(reward, 6), flush=True)
        return result

    def evaluate_selection(self, result):
        d = self.ctx['data']['selection']
        return {str(seed): metrics(d['y'], scores_for(load_integer(self.folder / result['id'] / ('seed' + str(seed) + '_integer.npz')), d).argmax(1))
                for seed in self.ctx['parents']}
