# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Left/right mix-ups: a detector that sees somebody from behind can name the limbs the wrong way round.

For every moment all combinations of "this view is swapped" are triangulated; the sequence that fits the images,
moves continuously and needs the fewest swaps wins (Viterbi)."""
import itertools

import numpy as np

from ..schema import LH, RH
from . import cams as K
from .calibrate import cost_of

GROUPS = {"arms": np.array([11, 12, 13, 14, 15, 16]), "legs": np.array([23, 24, 25, 26, 27, 28, 31, 32]),
          "head": np.array([2, 5, 7, 8])}
MEMBERS = {"arms": [(11, 12), (13, 14), (15, 16), (17, 18), (19, 20), (21, 22)] + [(LH + i, RH + i) for i in range(21)],
           "legs": [(23, 24), (25, 26), (27, 28), (29, 30), (31, 32)],
           "head": [(1, 4), (2, 5), (3, 6), (7, 8), (9, 10)]}
SWAP_COST, JUMP_CM = 0.6, 6.0


def find_swaps(obs_at, cams, group, max_states=64):
    """obs_at = (uv (C,F,J,2), w (C,F,J)) for GROUPS[group] whose joints alternate left, right.
    Returns bool (C,F): view c has the group swapped at frame f."""
    uv, w = obs_at
    C, F, J = w.shape
    if C < 2 or F < 2:
        return np.zeros((C, F), bool)
    mirror = np.arange(J) ^ 1
    states = [s for s in itertools.product((False, True), repeat=C)][:max_states]
    X = np.zeros((len(states), F, J, 3))
    un = np.zeros((len(states), F))
    ok = np.zeros((len(states), F, J), bool)
    index = {s: i for i, s in enumerate(states)}
    for i, s in enumerate(states):
        flip = index.get(tuple(not v for v in s))
        if flip is not None and flip < i:  # same geometry with left and right exchanged
            X[i], ok[i] = X[flip][:, mirror], ok[flip][:, mirror]
            un[i] = un[flip]
        else:
            u = np.stack([uv[c][:, mirror] if s[c] else uv[c] for c in range(C)])
            ww = np.stack([w[c][:, mirror] if s[c] else w[c] for c in range(C)])
            X[i], ok[i] = K.triangulate(cams, u, ww)
            e2 = np.stack([((c.project(X[i]) - u[k]) ** 2).sum(-1) * ww[k] ** 2 for k, c in enumerate(cams)])
            un[i] = (cost_of(np.minimum(e2, 1e6)) * ok[i]).sum((0, 2))
    un = un + np.array([sum(s) for s in states])[:, None] * SWAP_COST
    # transitions: mean displacement of the joints between frames, capped (a gap or a cut is no evidence)
    S = len(states)
    best = un[:, 0].copy()
    back = np.zeros((F, S), int)
    for f in range(1, F):
        d = np.linalg.norm(X[:, None, f] - X[None, :, f - 1], axis=-1)
        both = ok[:, None, f] & ok[None, :, f - 1]
        d = (d * both).sum(-1) / np.maximum(both.sum(-1), 1)
        tot = best[None] + np.minimum(d / JUMP_CM, 6.0) * (both.sum(-1) >= J / 2)
        back[f] = tot.argmin(1)
        best = tot[np.arange(S), back[f]] + un[:, f]
    out = np.zeros((C, F), bool)
    k = int(best.argmin())
    for f in range(F - 1, -1, -1):
        out[:, f] = states[k]
        k = back[f, k]
    return out


def apply_swaps(track, frames, group):
    """Exchange left and right of a group in the given frames (bool per track frame), in place."""
    if not frames.any():
        return
    f = np.flatnonzero(frames)
    a, b = map(np.array, zip(*MEMBERS[group]))
    for arr in (track.uv, track.c):
        x = arr[f][:, a].copy()
        arr[np.ix_(f, a)] = arr[f][:, b]
        arr[np.ix_(f, b)] = x
    if track.world is not None:
        m = a < 33
        x = track.world[f][:, a[m]].copy()
        track.world[np.ix_(f, a[m])] = track.world[f][:, b[m]]
        track.world[np.ix_(f, b[m])] = x
    track._vel = None


def fix_swaps(tracks, cams, sizes, make_obs, grid):
    """Detect and correct in place. Returns the share of corrected frames per camera."""
    share = np.zeros(len(tracks))
    for g, joints in GROUPS.items():
        uv, _, w = make_obs(tracks, sizes, joints, np.ones(len(joints))).at(cams, grid)
        bad = find_swaps((uv, w), cams, g)
        for i, (t, c) in enumerate(zip(tracks, cams)):
            k = np.clip(np.round((c.session_time(t.t) - grid[0]) / max(grid[1] - grid[0], 1e-6)), 0, len(grid) - 1)
            fr = bad[i][k.astype(int)] & (t.c[:, joints].max(1) > 0)
            apply_swaps(t, fr, g)
            if g != "head":
                share[i] += fr.mean() / 2
    return share
