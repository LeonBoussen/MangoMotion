# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Pinhole cameras with their own clocks, and tracks that can be sampled at any time."""
from dataclasses import dataclass, field

import numpy as np

FLIP = np.diag([1.0, -1.0, 1.0])  # right-handed solver world <-> left-handed UE world


@dataclass
class Camera:
    """x_cam = R @ X + t (cm, OpenCV axes). File time = (s - off) - drift * (s - mid) for session time s."""
    w: int
    h: int
    f: float
    R: np.ndarray = field(default_factory=lambda: np.eye(3))
    t: np.ndarray = field(default_factory=lambda: np.zeros(3))
    k1: float = 0.0
    off: float = 0.0
    drift: float = 0.0
    mid: float = 0.0
    cx: float = None
    cy: float = None

    def __post_init__(self):
        self.cx = self.w / 2 if self.cx is None else self.cx
        self.cy = self.h / 2 if self.cy is None else self.cy

    def copy(self):
        return Camera(self.w, self.h, self.f, self.R.copy(), self.t.copy(), self.k1, self.off, self.drift, self.mid,
                      self.cx, self.cy)

    def file_time(self, s):
        return (s - self.off) - self.drift * (s - self.mid)

    def session_time(self, tf):
        return (np.asarray(tf) + self.off - self.drift * self.mid) / (1 - self.drift)

    @property
    def center(self):
        return -self.R.T @ self.t

    def project(self, X, jac=False):
        """X (...,3) -> pixels (...,2); points behind the camera give large but finite values.
        With jac also d uv / d x_cam (...,2,3) and the normalised coordinates."""
        p = X @ self.R.T + self.t
        z = np.maximum(p[..., 2], 1.0)
        x, y = p[..., 0] / z, p[..., 1] / z
        r2 = np.minimum(x * x + y * y, 4.0)
        d = 1 + self.k1 * r2
        uv = np.stack([self.f * x * d + self.cx, self.f * y * d + self.cy], -1)
        if not jac:
            return uv
        A = np.zeros(X.shape[:-1] + (2, 3))
        k = 2 * self.k1
        dxx, dxy, dyy = d + k * x * x, k * x * y, d + k * y * y
        A[..., 0, 0], A[..., 0, 1] = dxx / z, dxy / z
        A[..., 1, 0], A[..., 1, 1] = dxy / z, dyy / z
        A[..., 0, 2] = -(dxx * x + dxy * y) / z
        A[..., 1, 2] = -(dxy * x + dyy * y) / z
        return uv, A * self.f, p, np.stack([x, y], -1), r2

    def rays(self, uv):
        """Directions (...,3) in the camera frame with z = 1 (distortion undone)."""
        d = np.stack([(uv[..., 0] - self.cx) / self.f, (uv[..., 1] - self.cy) / self.f], -1)
        u = d.copy()
        for _ in range(4 if self.k1 else 0):
            u = d / (1 + self.k1 * np.minimum((u ** 2).sum(-1, keepdims=True), 4.0))
        return np.concatenate([u, np.ones(u.shape[:-1] + (1,))], -1)


class Track:
    """2D detections of one camera on its own clock: t (n,), uv (n,K,2) px, c (n,K) 0..1, optional extras."""

    def __init__(self, t, uv, c, world=None, world_ok=None):
        self.t, self.uv, self.c = np.asarray(t, float), np.asarray(uv, float), np.asarray(c, float)
        self.world, self.world_ok = world, world_ok
        self.step = float(np.median(np.diff(self.t))) if len(self.t) > 1 else 1 / 30
        self._vel = None

    def index(self, tf):
        """Neighbouring frames i, i+1 and the fraction between them; frac < 0 or > 1 outside the clip."""
        i = np.clip(np.searchsorted(self.t, tf, side="right") - 1, 0, max(len(self.t) - 2, 0))
        j = np.minimum(i + 1, len(self.t) - 1)
        return i, j, (tf - self.t[i]) / np.maximum(self.t[j] - self.t[i], 1e-6)

    @property
    def vel(self):
        if self._vel is None:
            n = len(self.t)
            self._vel = np.zeros_like(self.uv)
            if n > 2:
                dt = np.maximum(self.t[2:] - self.t[:-2], 1e-3)[:, None, None]
                ok = (self.c[2:] > 0) & (self.c[:-2] > 0)
                self._vel[1:-1] = (self.uv[2:] - self.uv[:-2]) / dt * ok[..., None]
        return self._vel

    def sample(self, tf, joints=slice(None)):
        """uv, velocity (px/s) and confidence at file times tf (Hermite interpolation; long gaps count as unseen)."""
        i, j, a = self.index(np.asarray(tf, float))
        h = np.maximum(self.t[j] - self.t[i], 1e-6)
        inside = (a > -0.5) & (a < 1.5) & (h < max(0.21, 3.5 * self.step))
        a = np.clip(a, 0, 1)[:, None, None]
        h = h[:, None, None]
        p, q = self.uv[i][:, joints], self.uv[j][:, joints]
        v, w = self.vel[i][:, joints], self.vel[j][:, joints]
        ci, cj = self.c[i][:, joints], self.c[j][:, joints]
        a2, a3 = a * a, a * a * a
        uv = (2 * a3 - 3 * a2 + 1) * p + (a3 - 2 * a2 + a) * h * v + (3 * a2 - 2 * a3) * q + (a3 - a2) * h * w
        vel = v + a * (w - v)
        a = a[..., 0]
        # one missing neighbour is fine when the other one is close
        c = np.where((ci > 0) & (cj > 0), (1 - a) * ci + a * cj, np.where(ci > 0, ci * (a < 0.3), cj * (a > 0.7)))
        only = (ci > 0) != (cj > 0)
        uv = np.where(only[..., None], np.where((ci > 0)[..., None], p, q), uv)
        return uv, vel, c * inside[:, None]

    def sample_nearest(self, tf, arr):
        i, j, a = self.index(np.asarray(tf, float))
        k = np.where(a > 0.5, j, i)
        return arr[k], (np.abs(self.t[k] - tf) < max(0.1, 2 * self.step))


def rodrigues(w):
    """Rotation vectors (...,3) -> matrices."""
    w = np.asarray(w, float)
    th = np.linalg.norm(w, axis=-1)[..., None, None]
    K = np.zeros(w.shape[:-1] + (3, 3))
    K[..., 0, 1], K[..., 0, 2], K[..., 1, 2] = -w[..., 2], w[..., 1], -w[..., 0]
    K -= np.swapaxes(K, -1, -2)
    s = np.where(th > 1e-8, np.sin(th) / np.maximum(th, 1e-8), 1.0)
    c = np.where(th > 1e-8, (1 - np.cos(th)) / np.maximum(th, 1e-8) ** 2, 0.5)
    return np.eye(3) + s * K + c * K @ K


def angle_between(A, B):
    """Angle in degrees between rotation matrices (...,3,3)."""
    c = (np.einsum("...ij,...ij->...", A, B) - 1) / 2
    return np.degrees(np.arccos(np.clip(c, -1, 1)))


def mean_rotation(R, w=None, iters=8, scale=12.0):
    """Robust mean of rotations (N,3,3): starts at the best supported sample, then reweighted averaging.
    Returns (mean, inlier fraction within 30 degrees, median angle of the inliers)."""
    R = np.asarray(R, float)
    w = np.ones(len(R)) if w is None else np.asarray(w, float)
    pick = np.linspace(0, len(R) - 1, min(60, len(R))).astype(int)
    ang = np.array([angle_between(R, R[i]) for i in pick])
    M = R[pick[int(np.argmax(((ang < 25) * w).sum(1)))]]
    for _ in range(iters):
        a = angle_between(R, M)
        ww = w / (1 + (a / scale) ** 2) ** 2
        U, _, Vt = np.linalg.svd(np.einsum("n,nij->ij", ww, R))
        M = U @ np.diag([1, 1, np.linalg.det(U @ Vt)]) @ Vt
    a = angle_between(R, M)
    ins = a < 30
    return M, float((w * ins).sum() / max(w.sum(), 1e-9)), float(np.median(a[ins])) if ins.any() else 180.0


def triangulate(cams, uv, w):
    """Weighted linear triangulation. uv (C,...,2), w (C,...) >= 0. Returns X (...,3), and False where it is
    undefined (fewer than two views or almost parallel rays)."""
    H = np.zeros(uv.shape[1:-1] + (3, 3))
    b = np.zeros(uv.shape[1:-1] + (3,))
    for i, c in enumerate(cams):
        d = c.rays(uv[i]) @ c.R
        d /= np.linalg.norm(d, axis=-1, keepdims=True)
        P = (np.eye(3) - d[..., None] * d[..., None, :]) * w[i][..., None, None]
        H += P
        b += np.einsum("...ij,j->...i", P, c.center)
    n = (w > 0).sum(0)
    ev = np.linalg.eigvalsh(H)
    good = (n >= 2) & (ev[..., 0] > 0.004 * np.maximum(ev[..., 2], 1e-9))
    H[~good] = np.eye(3)
    X = np.linalg.solve(H, b[..., None])[..., 0]
    for c in cams:
        good &= (X @ c.R[2] + c.t[2]) > 20
    return X, good
