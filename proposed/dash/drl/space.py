"""Three layer decisions; actions stay inside the existing Proposed topology."""
import itertools
import numpy as np


class Space:
    def __init__(self, spec):
        self.options = [list(itertools.product(bits, thresholds)) for bits, thresholds in zip(spec['bits'], spec['prune'])]
        if len(self.options) != 3 or len(set(map(len, self.options))) != 1:
            raise ValueError('Three equal-sized action lists required')
        self.action_count = len(self.options[0])
        self.size = int(np.prod(list(map(len, self.options))))
        self.obs_size = 13

    def config(self, actions):
        if len(actions) != 3:
            raise ValueError('Complete three-layer trajectory required')
        values = [self.options[i][int(a)] for i, a in enumerate(actions)]
        return dict(weight_bits=[b for b, _ in values], prune=[p for _, p in values])

    def state(self, actions, stats):
        layer = len(actions)
        if layer >= 3:
            raise ValueError('Terminal state has no action')
        obs = np.zeros(self.obs_size, np.float32)
        obs[layer] = 1
        for i, action in enumerate(actions):
            bits, prune = self.options[i][action]
            obs[3 + 2 * i:5 + 2 * i] = [bits / 8, prune / 32]
        obs[9:] = stats[layer]
        return obs
