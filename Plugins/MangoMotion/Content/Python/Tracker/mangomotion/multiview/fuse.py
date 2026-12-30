# Copyright 2026 Leon Boussen. All Rights Reserved.
"""3D trajectories from all views at once.

One least-squares problem over time: reprojection in every camera (robust, so a wrong view loses its say),
constant bone lengths, limited acceleration, and a weak pull towards each camera's own 3D guess, which decides
where fewer than two cameras see a joint. Solved as a banded system, so the cost is linear in the clip length."""
import numpy as np
from scipy.linalg import solveh_banded

from . import cams as K
from .calibrate import robust


class Banded:
    """Symmetric positive definite system with blocks of J points of 3 coordinates per frame, coupling two back."""

    def __init__(self, T, J):
        self.T, self.J, self.n = T, J, T * J * 3
        self.bw = min(2 * J * 3 + 2, self.n - 1)
        self.ab = np.zeros((self.bw + 1, self.n))
        self.b = np.zeros((T, J, 3))

    def add(self, ja, jb, M, da=0, db=0):
        """Add M (T',3,3) at (frame t+da, joint ja) x (frame t+db, joint jb) and its transpose, lower triangle."""
        n = len(M)
        ra = (np.arange(n) + da) * self.J * 3 + ja * 3
        rb = (np.arange(n) + db) * self.J * 3 + jb * 3
        same = ja == jb and da == db
        for i in range(3):
            for k in range(3):
                r, c = ra + i, rb + k
                if same:
                    if i >= k:
                        self.ab[i - k, c] += M[:, i, k]
                else:
                    lo, hi = np.minimum(r, c), np.maximum(r, c)
                    self.ab[(hi - lo), lo] += M[:, i, k]

    def smooth(self, w):
        """Penalty w (T-2,J) on squared second differences."""
        J3 = self.J * 3
        co = (1.0, -2.0, 1.0)
        ww = np.repeat(w, 3, axis=1)
        for a in range(3):
            for b in range(a + 1):
                r0 = np.arange(self.T - 2)[:, None] * J3 + np.arange(J3) + b * J3
                self.ab[(a - b) * J3, r0] += ww * co[a] * co[b]

    def solve(self):
        d = self.ab[0]
        d += 1e-6 * d.mean() + 1e-9
        return solveh_banded(self.ab, self.b.ravel(), lower=True, overwrite_ab=True, check_finite=False) \
            .reshape(self.T, self.J, 3)


def lsq(uv, w, cams, X, bones, lengths, fps, acc, rel=None, anchor=None, iters=7, bone_sig=0.4, update=None):
    """uv (C,T,J,2), w (C,T,J) inverse px sigma, X (T,J,3) start, cams a list of cameras, or per camera a list of
    (first frame, Camera) when it was moved. acc (J,) expected acceleration cm/s^2.
    rel: list of (a, b, vec (T,3), weight (T,)) pulls x_a - x_b towards vec. anchor: (joint, pos (T,3), weight (T,)).
    Returns X and the information (inverse variance, cm^-2) that images give per joint."""
    C, T, J = w.shape
    X = X.copy()
    dt2 = 1.0 / fps ** 2
    info = np.zeros((T, J, 3, 3))
    for it in range(iters):
        S = Banded(T, J)
        info[:] = 0
        for i in range(C):
            u, A, *_ = cams[i].project(X, True)
            r = u - uv[i]
            q = w[i] ** 2 * robust((r ** 2).sum(-1) * w[i] ** 2, 2.5)
            JX = A @ cams[i].R
            H = np.einsum("tjki,tjkl,tj->tjil", JX, JX, q)
            info += H
            S.b += np.einsum("tjil,tjl->tji", H, X) - np.einsum("tjki,tjk,tj->tji", JX, r, q)
        for j in range(J):
            S.add(j, j, info[:, j])
        if T > 2:
            a = np.linalg.norm(X[2:] - 2 * X[1:-1] + X[:-2], axis=-1) / dt2
            S.smooth(robust((a / acc) ** 2, 2.0) / (acc * dt2) ** 2)
        if update is not None and it < iters - 1:
            lengths = update(X, info, lengths)
        for (ja, jb, sg), n0 in zip(bones, lengths):
            d = X[:, ja] - X[:, jb]
            n = np.maximum(np.linalg.norm(d, axis=-1, keepdims=True), 1e-3)
            u = d / n
            q = 1 / (bone_sig * sg) ** 2
            # full stiffness along the bone; a little across it keeps the step inside the linear range
            M = np.einsum("ti,tj->tij", u, u) * q
            S.add(ja, ja, M)
            S.add(jb, jb, M)
            S.add(ja, jb, -M)
            v = u * n0 * q
            S.b[:, ja] += v
            S.b[:, jb] -= v
        for ja, jb, vec, ww in rel or ():
            M = np.eye(3) * ww[:, None, None]
            S.add(ja, ja, M)
            S.add(jb, jb, M)
            S.add(ja, jb, -M)
            S.b[:, ja] += vec * ww[:, None]
            S.b[:, jb] -= vec * ww[:, None]
        if anchor:
            j, pos, ww = anchor
            S.add(j, j, np.eye(3) * ww[:, None, None])
            S.b[:, j] += pos * ww[:, None]
        Xn = S.solve()
        step = np.abs(Xn - X).max()
        X = Xn
        if step < 0.02:
            break
    return X, info, lengths


def lsq_long(uv, w, cams, X, bones, lengths, fps, acc, rel=None, anchor=None, chunk=900, overlap=60, **kw):
    """Same, in overlapping chunks for long clips."""
    T = len(X)
    if T <= chunk + 2 * overlap:
        return lsq(uv, w, cams, X, bones, lengths, fps, acc, rel, anchor, **kw)
    out, info = np.zeros_like(X), np.zeros(X.shape + (3,))
    wsum = np.zeros(T)
    for a in range(0, T, chunk):
        lo, hi = max(a - overlap, 0), min(a + chunk + overlap, T)
        if hi - lo < 3:
            break
        sl = slice(lo, hi)
        x, inf, lengths = lsq(uv[:, sl], w[:, sl], cams, X[sl], bones, lengths, fps, acc,
                              [(p, q, v[sl], k[sl]) for p, q, v, k in rel or ()],
                              (anchor[0], anchor[1][sl], anchor[2][sl]) if anchor else None, **kw)
        t = np.arange(lo, hi)
        g = np.clip(np.minimum(t - lo + 1 if lo else 1e9, hi - t if hi < T else 1e9) / (2 * overlap), 1e-3, 1)
        out[sl] += x * g[:, None, None]
        info[sl] += inf * g[:, None, None, None]
        wsum[sl] += g
    return out / wsum[:, None, None], info / wsum[:, None, None, None], lengths


def start_points(cams, uv, w, guess):
    """Robust per-joint triangulation (leaves out the view that fits worst) with gaps filled in.

    guess: list of (points (T,J,3), ok (T,J)) used, relative to the neighbours, where nothing was triangulated."""
    from ..filters import interpolate_gaps
    X, good = K.triangulate(cams, uv, w)
    C = len(cams)
    if C > 2:
        def err(X, w):
            return np.stack([np.linalg.norm(c.project(X) - u, axis=-1) for c, u in zip(cams, uv)]) * (w > 0) * w
        e = err(X, w)
        cost, best = np.minimum(e, 6).sum(0), X.copy()
        for i in range(C):
            w2 = w.copy()
            w2[i] = 0
            Xi, gi = K.triangulate(cams, uv, w2)
            ci = np.minimum(err(Xi, w), 6).sum(0)
            take = gi & ((ci < cost) | ~good)
            best, cost, good = np.where(take[..., None], Xi, best), np.where(take, ci, cost), good | gi
        X = best
    T, J = good.shape
    for j in range(J):
        if good[:, j].sum() < 2:
            continue
        gap = ~good[:, j]
        fill = interpolate_gaps(X[:, j], good[:, j])
        X[gap, j] = fill[gap]
    lost = good.sum(0) < 2
    for P, ok in guess or ():
        if not lost.any():
            break
        if ok.sum() > 1:
            for j in np.flatnonzero(lost):
                X[:, j] = interpolate_gaps(P[:, j], ok[:, j])
                lost[j] = not ok[:, j].any()
    return X, good
