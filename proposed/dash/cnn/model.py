"""DASH QAT model: V28A Conv PoT1 and parallel two-term SP2 FC."""
import copy
import math
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
from .coding import table, quantize
from .spec import LANE_BW8
from .transforms import BM, GM, INVERSE, DIVISIONS


def ste(x, value):
    return x + (value - x).detach()


def rounded(x):
    return ste(x, torch.round(x))


def floored(x):
    return ste(x, torch.floor(x))


def coded(x, bits, scheme):
    values, _ = table(int(bits), scheme)
    values = torch.tensor(values, dtype=x.dtype, device=x.device)
    return ste(x, values[(x.detach()[..., None] - values).abs().argmin(-1)])


class V28DASH(nn.Module):
    def __init__(self, config):
        super().__init__()
        self.config = copy.deepcopy(config)
        self.quant = None
        bits, prune = config['weight_bits'], config['prune']
        if len(bits) != 3 or len(prune) != 3 or any(not 2 <= int(b) <= 8 for b in bits):
            raise ValueError('Three supported weight widths required')
        if any(int(t) != t or not 0 <= t <= 127 for t in prune):
            raise ValueError('Pruning threshold is in signed INT8 code units')
        self.w1 = nn.Parameter(torch.empty(2, 1, 5, 5))
        self.b1 = nn.Parameter(torch.zeros(2))
        self.w2 = nn.Parameter(torch.empty(3, 2, 5, 5))
        self.b2 = nn.Parameter(torch.zeros(3))
        self.wfc = nn.Parameter(torch.empty(4, 48))
        self.bfc = nn.Parameter(torch.zeros(4))
        for w in (self.w1, self.w2, self.wfc):
            nn.init.kaiming_uniform_(w, a=math.sqrt(5))
        self.register_buffer('bm', torch.tensor(BM, dtype=torch.float64))
        self.register_buffer('gm', torch.tensor(GM, dtype=torch.float64))
        for i, mat in enumerate(INVERSE):
            self.register_buffer('im' + str(i), torch.tensor(mat, dtype=torch.float64))

    def weight_codes(self):
        if self.quant is None:
            raise ValueError('Train-only calibration required')
        spatial, transformed = [], []
        for layer, w in enumerate((self.w1, self.w2)):
            bits, threshold = self.config['weight_bits'][layer], self.config['prune'][layer]
            q8 = rounded(torch.clamp(w.double() / 2.**self.quant['ew8'][layer], -128, 127))
            q8 = ste(q8, torch.where(q8.abs() < threshold, torch.zeros_like(q8), q8))
            kernel = floored(q8 / 2.**(8 - bits))
            spatial.append(kernel)
            values = kernel.flatten(2) @ self.gm.T
            widths = np.array(LANE_BW8) - (8 - bits)
            out = torch.zeros_like(values)
            for width in sorted(set(widths.tolist())):
                ids = np.flatnonzero(widths == width).tolist()
                out[..., ids] = coded(values[..., ids], width, 'pot1')
            transformed.append(out)
        bits, threshold = self.config['weight_bits'][2], self.config['prune'][2]
        q8 = rounded(torch.clamp(self.wfc.double() / 2.**self.quant['ew8'][2], -128, 127))
        q8 = ste(q8, torch.where(q8.abs() < threshold, torch.zeros_like(q8), q8))
        fc = coded(floored(q8 / 2.**(8 - bits)), bits, 'sp2')
        return spatial, transformed, fc

    def _raw(self, x, td):
        tiles = x.unfold(2, 6, 2).unfold(3, 6, 2).flatten(-2) @ self.bm.T
        products = tiles[:, None] * td[None, :, :, None, None, :]
        return sum(floored((products @ getattr(self, 'im' + str(i)).T) / div)
                   for i, div in enumerate(DIVISIONS)).sum(2)

    @staticmethod
    def _bias(bias, exponent):
        return rounded(torch.clamp(bias.double() / 2.**exponent, -(1 << 31), (1 << 31) - 1))

    def _pool(self, raw, bias, exponent, activation_exponent):
        values = raw + self._bias(bias, exponent)[None, :, None, None, None]
        return torch.clamp(rounded(values / 2.**(activation_exponent - exponent)), 0, 255).max(-1).values

    def forward(self, x, maps=False):
        if x.ndim != 4 or tuple(x.shape[1:]) != (1, 28, 28):
            raise ValueError('N,1,28,28 input required')
        _, td, fc = self.weight_codes()
        q = self.quant
        p1 = self._pool(self._raw(rounded(x.double() * 256), td[0]), self.b1, -8 + q['ew1'], q['ea1'])
        p2 = self._pool(self._raw(p1, td[1]), self.b2, q['ea1'] + q['ew2'], q['ea2'])
        exponent = q['ea2'] + q['ewfc']
        scores = (p2.flatten(1) @ fc.T + self._bias(self.bfc, exponent)) * 2.**exponent
        return (scores, p1 * 2.**q['ea1'], p2 * 2.**q['ea2']) if maps else scores

    @torch.no_grad()
    def calibrate(self, x):
        def exponent(v):
            return math.ceil(math.log2(max(float(v), 1e-12)))
        ew8 = [exponent(w.abs().max() / 127) for w in (self.w1, self.w2, self.wfc)]
        bits = self.config['weight_bits']
        self.quant = dict(ew8=ew8, ew1=ew8[0] + 8 - bits[0], ew2=ew8[1] + 8 - bits[1], ewfc=ew8[2] + 8 - bits[2])
        q = self.quant
        _, td, _ = self.weight_codes()
        raw_exp = -8 + q['ew1']
        raw = self._raw(x.double() * 256, td[0]) + self._bias(self.b1, raw_exp)[None, :, None, None, None]
        q['ea1'] = max(exponent(raw.clamp(min=0).max() * 2.**raw_exp / 255), raw_exp)
        p1 = self._pool(self._raw(x.double() * 256, td[0]), self.b1, raw_exp, q['ea1'])
        raw_exp = q['ea1'] + q['ew2']
        raw = self._raw(p1, td[1]) + self._bias(self.b2, raw_exp)[None, :, None, None, None]
        q['ea2'] = max(exponent(raw.clamp(min=0).max() * 2.**raw_exp / 255), raw_exp)
        for shift in (q['ea1'] + 8 - q['ew1'], q['ea2'] - q['ea1'] - q['ew2']):
            if not 0 <= shift <= 31:
                raise ValueError('Unsupported calibrated shift')
        return q

    @torch.no_grad()
    def export_integer(self):
        from .integer import validate, range_report
        q = self.quant
        sp, td, fc = self.weight_codes()
        def arr(x):
            return torch.round(x).detach().cpu().numpy().astype(np.int64)
        p = dict(mode=np.array('v28a_dash'), weight_bits=np.array(self.config['weight_bits'], np.int64),
                 prune=np.array(self.config['prune'], np.int64), q1_sp=arr(sp[0]), q2_sp=arr(sp[1]),
                 q1_td=arr(td[0]), q2_td=arr(td[1]), qfc=arr(fc),
                 b1=arr(self._bias(self.b1, -8 + q['ew1'])),
                 b2=arr(self._bias(self.b2, q['ea1'] + q['ew2'])),
                 bfc=arr(self._bias(self.bfc, q['ea2'] + q['ewfc'])),
                 s1=np.array(q['ea1'] + 8 - q['ew1'], np.int64),
                 s2=np.array(q['ea2'] - q['ea1'] - q['ew2'], np.int64),
                 score_exponent=np.array(q['ea2'] + q['ewfc'], np.int64))
        p['fc_terms'] = quantize(p['qfc'], self.config['weight_bits'][2], 'sp2')[1]
        validate(p)
        range_report(p)
        return p
