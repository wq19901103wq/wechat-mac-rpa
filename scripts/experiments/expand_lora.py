"""Expand an MLX LoRA update x @ A @ B while keeping its scale fixed."""

import numpy as np


def expand_lora(a: np.ndarray, b: np.ndarray, rank: int, rng: np.random.Generator):
    if a.ndim != 2 or b.ndim != 2 or a.shape[1] != b.shape[0]:
        raise ValueError("Incompatible LoRA matrices")
    extra = rank - a.shape[1]
    if extra <= 0 or not a.shape[0] or not b.shape[1]:
        raise ValueError("Expansion requires a higher rank and nonempty projections")
    if not (np.issubdtype(a.dtype, np.floating) and np.issubdtype(b.dtype, np.floating)):
        raise TypeError("LoRA matrices must be floating point")
    limit = 1 / np.sqrt(a.shape[0])
    new_a = rng.uniform(-limit, limit, (a.shape[0], extra)).astype(a.dtype)
    new_b = np.zeros((extra, b.shape[1]), dtype=b.dtype)
    return np.concatenate((a, new_a), axis=1), np.concatenate((b, new_b), axis=0)
