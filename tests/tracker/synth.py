"""A made-up performer and made-up cameras for the multi-view tests: everything is known exactly."""
import numpy as np

from mangomotion import geometry as G
from mangomotion.multiview.cams import Camera, Track
from mangomotion.schema import LH, RH

FPS = 120.0
HAND = np.array([[0, 0, 0], [2, 3, 0], [4, 5, 0], [6, 7, 0], [8, 8, 0], [9, 3, 0], [13, 3.3, 0], [15.5, 3.4, 0], [18, 3.5, 0],
                 [9.5, 1, 0], [14, 1, 0], [17, 1, 0], [19.5, 1, 0], [9, -1, 0], [13, -1.2, 0], [15.8, -1.3, 0], [18, -1.4, 0],
                 [8, -3, 0], [11, -3.4, 0], [13, -3.6, 0], [15, -3.8, 0]], float)


def rot(axis, a):
    """(T,3,3) rotations about a coordinate axis."""
    c, s, o, z = np.cos(a), np.sin(a), np.ones_like(a), np.zeros_like(a)
    m = {0: [o, z, z, z, c, -s, z, s, c], 1: [c, z, s, z, o, z, -s, z, c], 2: [c, -s, z, s, c, z, z, z, o]}[axis]
    return np.stack(m, -1).reshape(-1, 3, 3)


def wave(t, rng, n=3, lo=0.15, hi=0.9):
    return sum(np.sin(2 * np.pi * rng.uniform(lo, hi) * t + rng.uniform(0, 7)) / n ** .5 for _ in range(n))


def performer(seconds=12, seed=0, move=1.0, scale=1.0):
    """Joints (T,75,3) cm at FPS in a right-handed Z-up world with the floor at 0; walks about, waves its arms."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * FPS)) / FPS
    T = len(t)
    P = np.zeros((T, 75, 3))
    step, stride = 0.6, 55 * move
    yaw = 0.8 * move * wave(t, rng, 2, .04, .12)
    yaw -= yaw[0]
    path = np.cumsum(np.stack([np.cos(yaw), np.sin(yaw)], 1) * (stride / step / 2 / FPS)
                     * np.sin(2 * np.pi * t / 7)[:, None], 0)
    pel = np.column_stack([path, 90 - 3 * np.abs(np.sin(np.pi * t / step))])
    Rp = rot(2, yaw)
    ap = lambda R, v: np.einsum("tij,j->ti", R, np.asarray(v, float))
    P[:, 23], P[:, 24] = pel + ap(Rp, [0, 10, 0]), pel + ap(Rp, [0, -10, 0])
    Rc = Rp @ rot(2, .25 * move * wave(t, rng)) @ rot(1, .12 * move * wave(t, rng))
    neck = pel + ap(Rc, [0, 0, 50])
    P[:, 11], P[:, 12] = neck + ap(Rc, [0, 18, 0]), neck + ap(Rc, [0, -18, 0])
    Rh = Rc @ rot(2, .4 * move * wave(t, rng)) @ rot(1, .2 * move * wave(t, rng))
    ear = neck + ap(Rh, [2, 0, 19])
    for j, v in {0: [11.5, 0, -.8], 1: [9, 1.6, 3.4], 2: [8.7, 3.2, 3.5], 3: [8, 4.6, 3.4], 4: [9, -1.6, 3.4],
                 5: [8.7, -3.2, 3.5], 6: [8, -4.6, 3.4], 7: [0, 7.5, 0], 8: [0, -7.5, 0], 9: [9, 2.5, -4],
                 10: [9, -2.5, -4]}.items():
        P[:, j] = ear + ap(Rh, v)
    for s, (sh, el, wr, o) in enumerate(((11, 13, 15, LH), (12, 14, 16, RH))):
        m = 1 if s == 0 else -1
        Ru = Rc @ rot(0, m * (.7 + .6 * move * wave(t, rng))) @ rot(1, -.4 + .8 * move * wave(t, rng))
        P[:, el] = P[:, sh] + ap(Ru, [0, 0, -29])
        Rl = Ru @ rot(1, -np.clip(.9 + .8 * move * wave(t, rng), .05, 2.2))
        P[:, wr] = P[:, el] + ap(Rl, [0, 0, -25])
        Rw = Rl @ rot(2, .8 * wave(t, rng)) @ rot(1, np.full(T, np.pi / 2))
        curl = .5 + .4 * wave(t, rng)
        H = np.tile(HAND * [1, m, 1], (T, 1, 1))
        for f in range(5, 21, 4):  # bend the fingers
            for k in range(1, 4):
                d = HAND[f + k] - HAND[f + k - 1]
                n, a = np.linalg.norm(d), curl * k * .6
                H[:, f + k] = H[:, f + k - 1] + np.stack([np.cos(a) * n, 0 * a + m * d[1], -np.sin(a) * n], 1)
        P[:, o:o + 21] = P[:, [wr]] + np.einsum("tij,tnj->tni", Rw, H)
        for j, h in ((17 + s, 17), (19 + s, 5), (21 + s, 2)):
            P[:, j] = P[:, o + h]
    # feet planted for one step each, legs by IK
    k = np.floor(t / step).astype(int)
    u = t / step - k
    for s, (h, kn, an, heel, toe) in enumerate(G.FEET.values()):
        m = 1 if s == 0 else -1

        def foothold(n):
            i = np.clip(((n + .5) * step * FPS).astype(int), 0, T - 1)
            c, y = path[i], yaw[i]
            return np.column_stack([c + 9 * m * np.stack([-np.sin(y), np.cos(y)], 1), np.zeros(T)]), y
        swing = (k + s) % 2 == 0
        prev, y0 = foothold(np.where(swing, k - 1, k - 1 + 0))
        nxt, y1 = foothold(np.where(swing, k + 1, k - 1 + 0))
        cur, yc = foothold(np.where((k + s) % 2 == 0, k, k))
        a = np.where(swing, u * u * (3 - 2 * u), 0)[:, None]
        A0, ya = foothold(np.where(swing, k - 1, k))
        A1, yb = foothold(np.where(swing, k + 1, k))
        pos = A0 * (1 - a) + A1 * a
        y = ya * (1 - a[:, 0]) + yb * a[:, 0]
        pos[:, 2] = 8 + np.where(swing, 9 * move * np.sin(np.pi * u) ** 2, 0)
        Rf = rot(2, y)
        for i in range(T):
            P[i, kn], P[i, an] = G.leg_ik(P[i, h], P[i, h] + Rp[i] @ [15, 0, -40], pos[i], 43, 42)
        P[:, heel], P[:, toe] = P[:, an] + ap(Rf, [-5, 0, -8]), P[:, an] + ap(Rf, [14, 0, -8])
    return P * scale


def look_at(pos, target, w=1920, h=1080, fov=66.0, roll=0.0, **kw):
    z = np.asarray(target, float) - pos
    z /= np.linalg.norm(z)
    x = np.cross(z, [0, 0, 1.0])
    x /= np.linalg.norm(x)
    R = np.stack([x, np.cross(z, x), z])
    c, s = np.cos(roll), np.sin(roll)
    R = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]) @ R
    return Camera(w, h, G.focal_px(w, h, fov), R, -R @ np.asarray(pos, float), **kw)


def ring(n=4, seed=0, radius=(300, 420), arc=360.0, center=(0, 0, 95), portrait=False):
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n):
        a = np.radians(arc * i / n + rng.uniform(-15, 15) + 20)
        r = rng.uniform(*radius)
        w, h = (1080, 1920) if portrait else (1920, 1080)
        out.append(look_at(np.array([r * np.cos(a) + center[0], r * np.sin(a) + center[1], rng.uniform(80, 200)]),
                           center, w, h, rng.uniform(56, 74), rng.normal(0, .03)))
    return out


def at(P, s):
    x = np.clip(np.asarray(s) * FPS, 0, len(P) - 1.001)
    i = x.astype(int)
    a = (x - i)[:, None, None]
    return P[i] * (1 - a) + P[i + 1] * a


def film(P, cam, start=0.0, length=None, fps=30.0, drift=0.0, noise=1.5, bias=3.0, outliers=0.02, missing=0.02,
         seed=0, vfr=0.0, drop=0.0, world_err=0.12):
    """Detections of one camera whose first frame is at session time `start`. Sets the true clock in `cam`."""
    rng = np.random.default_rng(seed + 100)
    length = len(P) / FPS - start if length is None else length
    n = int(length * fps)
    tf = np.arange(n) / fps + rng.uniform(-vfr, vfr, n) / fps
    tf = np.sort(tf - tf[0])
    tf = tf[(rng.random(n) >= drop) | (np.arange(n) == 0)]
    n = len(tf)
    cam.off, cam.drift, cam.mid = start, drift, 0.0
    X = at(P, cam.session_time(tf))
    uv = cam.project(X)
    size = np.linalg.norm(np.ptp(uv[:, :33], axis=1), axis=1)[:, None, None] / 900
    slow = np.stack([np.interp(tf, np.linspace(0, tf[-1], 12), rng.normal(0, 1, 12)) for _ in range(150)], 1).reshape(n, 75, 2)
    uv = uv + size * (rng.normal(0, noise, uv.shape) + bias * slow + bias * rng.normal(0, .7, (1, 75, 2)))
    c = np.full(uv.shape[:2], .9)
    out = rng.random(c.shape) < outliers
    uv[out] += rng.normal(0, 60, (out.sum(), 2))
    c[rng.random(c.shape) < missing] = 0
    c[((uv < 0) | (uv > [cam.w, cam.h])).any(-1)] = 0
    # what a monocular model says: right shape, wrong depth
    W = (X[:, :33] - (X[:, [23]] + X[:, [24]]) / 2) @ cam.R.T / 100
    e = np.stack([np.interp(tf, np.linspace(0, tf[-1], 15), rng.normal(0, 1, 15)) for _ in range(99)], 1).reshape(n, 33, 3)
    W = W * [1, 1, .85] + world_err * e * [.3, .3, 1] * np.minimum(np.linalg.norm(W, axis=-1, keepdims=True), .8)
    tr = Track(tf, uv, c, W, np.ones(n, bool))
    tr.hand3 = np.stack([(X[:, o:o + 21] - X[:, [o]]) @ cam.R.T / 100 for o in (LH, RH)], 1)
    tr.handc = np.full((n, 2), .8)
    tr.face68, tr.facec, tr.face, tr.frontal = np.zeros((n, 68, 2)), np.zeros((n, 68)), [None] * n, np.zeros(n)
    return tr


def view(P, cam, i, **kw):
    """A solver input whose clock and pose the solver does not know."""
    from mangomotion.multiview.solve import View
    t = film(P, cam, seed=i, **kw)
    return View(f"cam{i + 1}", f"Camera {i + 1}", t, cam.w, cam.h)


def similarity(A, B, scale=True):
    """Best (s, R, t) with s R A + t ~ B, over (N,3)."""
    ca, cb = A.mean(0), B.mean(0)
    U, S, Vt = np.linalg.svd((B - cb).T @ (A - ca))
    D = np.diag([1, 1, np.sign(np.linalg.det(U @ Vt))])
    R = U @ D @ Vt
    s = (S * np.diag(D)).sum() / ((A - ca) ** 2).sum() if scale else 1.0
    return s, R, cb - s * R @ ca
