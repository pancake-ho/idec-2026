"""Atomic outputs and provenance; all original inputs are read only."""
import hashlib
import json
import os
from pathlib import Path
import numpy as np
import torch

ROOT = Path(__file__).resolve().parent


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + '\n')
    os.replace(temp, path)


def save_torch(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    torch.save(value, temp)
    os.replace(temp, path)


def subset(data, ids):
    n = len(data['y'])
    return {k: v[ids] if v.ndim and len(v) == n else v for k, v in data.items()}


def assert_exact(a, b, label):
    for key in a:
        if not np.array_equal(a[key], b[key]):
            raise AssertionError(label + ': ' + key)
