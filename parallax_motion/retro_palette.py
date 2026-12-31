# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Parallax.Rat

"""Wears down a colour picture like a 1990s console: big even pixels, a small palette and a dither. Used by assemble.py and rough_glb.py.

LIGHT holds the default palette settings.
hue is how much a difference in colour counts against one in brightness when picking the palette. At 1, a dark green tie turns brown.
"""

import math
import numpy as np

LIGHT = {
    "pixel_mm": 4,
    "colours": 28,
    "dither": 1.0,
    "pattern": "noise",
    "grit": 0.02,
    "hue": 3.0,
}


def noise_mask(n=64):
    """An even, patternless dither. A checkerboard one fights with the game's scan lines."""
    r = np.random.default_rng(7)
    m = r.random((n, n))
    f = np.hypot(*np.meshgrid(np.fft.fftfreq(n), np.fft.fftfreq(n)))
    for _ in range(12):
        m = np.fft.ifft2(np.fft.fft2(m) * np.clip(f / 0.5, 0, 1) ** 3).real
        m = (m.ravel().argsort().argsort().reshape(n, n) + 0.5) / n**2
    return m


def roughen(px, metres, rough, face, points=None):
    """px is height x width x 3, 0 to 1. metres is how much surface one whole picture's side covers.
    points are places on the picture (0 to 1, across then down) that the model uses, when it uses only part of it."""
    # a face is finer and cleaner, so it reads as skin and the eyes survive
    size_mm, grit = (
        rough["pixel_mm"] * (0.8 if face else 1),
        rough["grit"] * (0.45 if face else 1),
    )
    h, w = px.shape[:2]
    n = int(np.clip(round(metres / (size_mm / 1000) / 8) * 8, 32, max(w, h)))
    ys, xs = [
        np.linspace(0, s, n + 1).astype(int) for s in (h, w)
    ]  # average each block of old pixels
    small = np.add.reduceat(np.add.reduceat(px, ys[:-1], 0), xs[:-1], 1) / (
        np.diff(ys)[:, None, None] * np.diff(xs)[None, :, None]
    )
    if grit:  # uneven wear, fine and broad together
        r = np.random.default_rng(3)
        g = r.normal(size=(n, n))
        for size in (4, 16):
            k = r.normal(size=(n // size + 2,) * 2)
            g += np.kron(k, np.ones((size, size)))[:n, :n] * 0.6
        small = np.clip(small * (1 + grit * g[..., None]), 0, 1)
    if (
        points is not None
    ):  # colours from the rest of the picture would waste the palette
        used = np.zeros((n + 2, n + 2), bool)
        x, y = (np.floor(points.T * n).astype(int) % n) + 1
        for i in (-1, 0, 1):
            for k in (-1, 0, 1):
                used[y + i, x + k] = True
        used = used[1:-1, 1:-1]
        small[~used] = small[used].mean(0)
    grey = np.full((3, 3), 1 / 3)
    bend = grey + (np.eye(3) - grey) * rough.get("hue", 1)
    small = small @ bend  # stretch colour away from grey
    flat = small.reshape(-1, 3)
    pick = flat if points is None else small[used]
    r = np.random.default_rng(1)
    some = pick[r.choice(len(pick), min(12000, len(pick)), False)]
    pal = [
        some.mean(0)
    ]  # start from the colours furthest apart, so eyes and buttons survive
    d = np.full(len(some), 9.0)
    for _ in range(rough["colours"] - 1):
        d = np.minimum(d, ((some - pal[-1]) ** 2).sum(1))
        pal.append(some[d.argmax()])
    pal = np.array(pal)
    for _ in range(12):
        who = ((some[:, None] - pal) ** 2).sum(2).argmin(1)
        pal = np.array(
            [
                some[who == i].mean(0) if (who == i).any() else pal[i]
                for i in range(len(pal))
            ]
        )
    bayer = (
        np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) + 0.5
    ) / 16
    mask = bayer if rough["pattern"] == "grid" else noise_mask()
    m = np.tile(mask, (n // len(mask) + 1,) * 2)[:n, :n].ravel()
    got = []
    for c, mm in zip(
        np.array_split(flat, 40), np.array_split(m, 40)
    ):  # mix each colour from its two nearest in the palette
        near = ((c[:, None] - pal) ** 2).sum(2).argsort(1)[:, :2]
        a, b = pal[near[:, 0]], pal[near[:, 1]]
        part = ((c - a) * (b - a)).sum(1) / np.maximum(((b - a) ** 2).sum(1), 1e-9)
        got.append(np.where((part * rough["dither"] > mm)[:, None], b, a))
    return np.clip(np.concatenate(got) @ np.linalg.inv(bend), 0, 1).reshape(n, n, 3)
