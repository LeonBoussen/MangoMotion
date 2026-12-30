# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Self-calibration: cameras, clocks and bone lengths from the moving performer (bundle adjustment)."""
import numpy as np

from . import cams as K
from .cams import rodrigues

# joints used for calibration, and the px error of each relative to the average joint
JOINTS = np.array([0, 2, 5, 7, 8, 11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32])
JSIG = np.array([.8, .8, .8, 1.1, 1.1, 1.1, 1.1, 1, 1, .9, .9, 1.6, 1.6, 1.1, 1.1, 1, 1, 1.1, 1.1, 1.1, 1.1])
_i = {int(j): i for i, j in enumerate(JOINTS)}
# bone: (left pair, right pair, length as a share of stature); both sides share one length
BONES = [((11, 13), (12, 14), .172), ((13, 15), (14, 16), .145), ((23, 25), (24, 26), .240), ((25, 27), (26, 28), .240),
         ((11, 12), None, .215), ((23, 24), None, .115), ((27, 29), (28, 30), .050), ((27, 31), (28, 32), .110),
         ((29, 31), (30, 32), .125), ((7, 8), None, .088), ((0, 7), (0, 8), .076), ((2, 5), None, .037)]
BA = np.array([_i[p[0]] for b in BONES for p in b[:2] if p])
BB = np.array([_i[p[1]] for b in BONES for p in b[:2] if p])
BL = np.array([k for k, b in enumerate(BONES) for p in b[:2] if p])
SHARE = np.array([b[2] for b in BONES])
NP = 10  # per camera: rotation 3, translation 3, log f, k1, offset, drift


def person_size(track):
    """Smoothed size of the person in pixels per frame: the yardstick for 2D errors."""
    from scipy.ndimage import median_filter
    c, uv = track.c[:, :33], track.uv[:, :33]
    big = np.where((c > 0.12)[..., None], uv, np.nan)
    with np.errstate(all="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            d = np.nanmax(big, 1) - np.nanmin(big, 1)
    s = np.hypot(d[:, 0], d[:, 1])
    s = np.where(np.isfinite(s), s, np.nanmedian(s) if np.isfinite(s).any() else 100.0)
    return np.maximum(median_filter(s, min(31, len(s) | 1), mode="nearest"), 30.0)


class Obs:
    """2D observations of all cameras at session times s for a set of joints, re-sampled when clocks change."""

    def __init__(self, tracks, sizes, joints, jsig, noise=None):
        self.tracks, self.sizes, self.joints, self.jsig = tracks, sizes, np.asarray(joints), np.asarray(jsig, float)
        self.noise = np.ones(len(tracks)) if noise is None else np.asarray(noise, float)

    def at(self, cams, s):
        """uv (C,F,J,2), vel (C,F,J,2) and inverse sigma (C,F,J)."""
        U, V, W = [], [], []
        for i, (tr, c) in enumerate(zip(self.tracks, cams)):
            tf = c.file_time(s)
            uv, vel, conf = tr.sample(tf, self.joints)
            size = np.interp(tf, tr.t, self.sizes[i])
            sig = (0.5 + 0.006 * size[:, None]) * self.jsig * self.noise[i] / np.clip(conf, 0.05, 1)
            U.append(uv), V.append(vel), W.append((conf > 0.05) / sig)
        return np.array(U), np.array(V), np.array(W)


def robust(e2, c=2.5):
    """Cauchy weight for squared normalised residuals."""
    return 1 / (1 + e2 / (c * c))


def cost_of(e2, c=2.5):
    return c * c * np.log1p(e2 / (c * c))


class Prior:
    def __init__(self, f0, f_sig, off, off_sig, drift_sig=5e-5, k1_sig=0.02):
        self.f0, self.f_sig, self.off, self.off_sig = map(np.asarray, (f0, f_sig, off, off_sig))
        self.drift_sig, self.k1_sig = drift_sig, k1_sig


def bundle(obs, cams, s, X, L, prior, fixed=0, iters=30, stature=172.0, bone_sig=1.6, free_geometry=True,
           fix_f=False, tol=1e-4, seg=None):
    """Levenberg-Marquardt over cameras, clocks, bone lengths and the joints at session times s.

    Every frame is one block, so the reduced system only holds cameras and bone lengths. Camera `fixed` keeps its
    pose and clock. X (F,J,3), L (B,). Returns (cams, X, L, info)."""
    C, F, J = len(cams), len(s), len(obs.joints)
    cams = [c.copy() for c in cams]
    X, L = X.copy(), L.copy()
    G = NP * C + len(L)
    free = np.ones(G, bool)
    free[NP * fixed:NP * fixed + 6] = False
    free[NP * fixed + 8:NP * fixed + 10] = False
    for i in range(C):
        if not free_geometry:
            free[NP * i:NP * i + 8] = False
        if fix_f:
            free[NP * i + 6:NP * i + 8] = False
    total = SHARE @ np.ones(len(L)) * stature

    def evaluate(cams, X, L):
        uv, vel, w = obs.at(cams, s)
        r = np.zeros(uv.shape)
        for i, c in enumerate(cams):
            r[i] = c.project(X) - uv[i]
        e2 = (r ** 2).sum(-1) * w ** 2
        d = X[:, BA] - X[:, BB]
        n = np.maximum(np.linalg.norm(d, axis=-1), 1e-3)
        rb = (n - L[BL]) / bone_sig
        cost = cost_of(e2).sum() + cost_of(rb ** 2).sum()
        cost += (((L / stature - SHARE) / (0.10 * SHARE)) ** 2).sum() * 4 + ((L.sum() - total) / 0.5) ** 2
        for i, c in enumerate(cams):
            cost += ((np.log(c.f / prior.f0[i])) / prior.f_sig[i]) ** 2 * 6 + (c.k1 / prior.k1_sig) ** 2
            cost += ((c.off - prior.off[i]) / prior.off_sig[i]) ** 2 + (c.drift / prior.drift_sig) ** 2
        return cost, (uv, vel, w, r, e2, d, n, rb)

    lam = 1e-3
    cost, ev = evaluate(cams, X, L)
    rows = np.arange(F)
    for it in range(iters):
        uv, vel, w, r, e2, d, n, rb = ev
        V = np.zeros((F, J, 3, J, 3))
        gx = np.zeros((F, J, 3))
        W = np.zeros((F, J, 3, G))
        U, gg = np.zeros((G, G)), np.zeros(G)
        for i, c in enumerate(cams):
            _, A, p, xy, r2 = c.project(X, True)
            q = (w[i] ** 2) * robust(e2[i])
            JX = A @ c.R
            JG = np.zeros((F, J, 2, NP))
            m = X @ c.R.T  # rotated point; left perturbation: d = -[m]x w
            sk = np.zeros((F, J, 3, 3))
            sk[..., 0, 1], sk[..., 0, 2], sk[..., 1, 2] = m[..., 2], -m[..., 1], m[..., 0]
            sk -= np.swapaxes(sk, -1, -2)
            JG[..., :3] = A @ sk
            JG[..., 3:6] = A
            pr = r[i] + uv[i] - [c.cx, c.cy]
            JG[..., 6] = pr
            JG[..., 7] = c.f * xy * r2[..., None]
            JG[..., 8] = vel[i]
            JG[..., 9] = vel[i] * (s - c.mid)[:, None, None]
            JXw, JGw = JX * q[..., None, None], JG * q[..., None, None]
            blk = np.einsum("fjki,fjkl->fjil", JXw, JX)
            for j in range(J):
                V[:, j, :, j, :] += blk[:, j]
            gx += np.einsum("fjki,fjk->fji", JXw, r[i])
            sl = slice(NP * i, NP * i + NP)
            W[..., sl] = np.einsum("fjki,fjkl->fjil", JXw, JG)
            U[sl, sl] += np.einsum("fjki,fjkl->il", JGw, JG)
            gg[sl] += np.einsum("fjki,fjk->i", JGw, r[i])
            k = NP * i
            for o, val, sig in ((6, np.log(c.f / prior.f0[i]), prior.f_sig[i] / 6 ** .5), (7, c.k1, prior.k1_sig),
                                (8, c.off - prior.off[i], prior.off_sig[i]), (9, c.drift, prior.drift_sig)):
                U[k + o, k + o] += 1 / sig ** 2
                gg[k + o] += val / sig ** 2
        dirn = d / n[..., None]
        qb = robust(rb ** 2) / bone_sig ** 2
        o = NP * C
        for b, (ja, jb, lb) in enumerate(zip(BA, BB, BL)):
            u, qq = dirn[:, b], qb[:, b]
            H = np.einsum("fi,fj,f->fij", u, u, qq)
            V[:, ja, :, ja] += H
            V[:, jb, :, jb] += H
            V[:, ja, :, jb] -= H
            V[:, jb, :, ja] -= H
            e = rb[:, b] * bone_sig * qq
            gx[:, ja] += u * e[:, None]
            gx[:, jb] -= u * e[:, None]
            W[:, ja, :, o + lb] -= u * qq[:, None]
            W[:, jb, :, o + lb] += u * qq[:, None]
            U[o + lb, o + lb] += qq.sum()
            gg[o + lb] -= e.sum()
        sl = 0.10 * SHARE * stature / 2
        U[range(o, G), range(o, G)] += 1 / sl ** 2
        gg[o:] += (L - SHARE * stature) / sl ** 2
        U[o:, o:] += 1 / 0.25
        gg[o:] += (L.sum() - total) / 0.25
        V = V.reshape(F, 3 * J, 3 * J)
        W = W.reshape(F, 3 * J, G)[..., free]
        gx = gx.reshape(F, 3 * J)
        U, gg = U[np.ix_(free, free)], gg[free]
        dv = V[:, range(3 * J), range(3 * J)]
        ok = False
        for _ in range(6):
            Vl = V.copy()
            Vl[:, range(3 * J), range(3 * J)] += lam * dv + 1e-4
            sol = np.linalg.solve(Vl, np.concatenate([W, gx[..., None]], -1))
            S = U + lam * np.diag(np.diag(U)) - np.einsum("fki,fkj->ij", W, sol[..., :-1])
            rhs = gg - np.einsum("fki,fk->i", W, sol[..., -1])
            try:
                dg = -np.linalg.lstsq(S + 1e-9 * np.eye(len(S)), rhs, rcond=1e-14)[0]
            except np.linalg.LinAlgError:
                lam *= 10
                continue
            dx = -(sol[..., -1] + sol[..., :-1] @ dg).reshape(F, J, 3)
            full = np.zeros(G)
            full[free] = dg
            nc = []
            for i, c in enumerate(cams):
                q = full[NP * i:NP * i + NP]
                n2 = c.copy()
                n2.R, n2.t = rodrigues(np.clip(q[:3], -.5, .5)) @ c.R, c.t + q[3:6]
                n2.f = c.f * float(np.exp(np.clip(q[6], -.3, .3)))
                n2.k1 = float(np.clip(c.k1 + q[7], -.3, .3))
                n2.off, n2.drift = c.off + float(np.clip(q[8], -.1, .1)), float(np.clip(c.drift + q[9], -3e-3, 3e-3))
                nc.append(n2)
            nx, nl = X + np.clip(dx, -80, 80), np.maximum(L + full[o:], 1.0)
            c2, ev2 = evaluate(nc, nx, nl)
            if np.isfinite(c2) and c2 < cost:
                ok = True
                break
            lam *= 6
        if not ok:
            break
        gain = (cost - c2) / max(cost, 1e-9)
        cams, X, L, cost, ev = nc, nx, nl, c2, ev2
        lam = max(lam / 5, 1e-7)
        if gain < tol:
            break
    uv, vel, w, r, e2, *_ = ev
    nobs = max(int((w > 0).sum()), 1)
    return cams, X, L, {"cost": cost / nobs, "res": np.linalg.norm(r, axis=-1), "w": w, "e2": e2, "iters": it + 1}


def pick_frames(tracks, cams, n=220, step=0.05, t0=None, t1=None):
    """Session times at which at least two cameras see the person, spread evenly but preferring motion."""
    lo = min(c.session_time(t.t[0]) for c, t in zip(cams, tracks)) if t0 is None else t0
    hi = max(c.session_time(t.t[-1]) for c, t in zip(cams, tracks)) if t1 is None else t1
    s = np.arange(lo, hi, step)
    if not len(s):
        return s
    seen, speed = np.zeros(len(s)), np.zeros(len(s))
    for c, t in zip(cams, tracks):
        _, vel, conf = t.sample(c.file_time(s), JOINTS)
        ok = (conf > 0.15).sum(1) >= 10
        seen += ok
        speed += ok * np.median(np.linalg.norm(vel, axis=-1), axis=1) / max(np.median(person_size(t)), 1)
    s, speed = s[seen >= 2], speed[seen >= 2]
    if len(s) <= n:
        return s
    # half evenly over time, half where the performer moves most (cumulative motion)
    cum = np.cumsum(np.minimum(speed, 1.0) + max(speed.mean(), 1e-3))
    return s[np.unique(np.searchsorted(cum, np.linspace(cum[0], cum[-1], n)).clip(0, len(s) - 1))]


def root_positions(track, cam, s):
    """Monocular 3D guess in the camera frame: joints (F,33,3) cm, ok (F,)."""
    from ..detect import ROOT_WEIGHT
    from ..geometry import solve_translation
    tf = cam.file_time(s)
    W, near = track.sample_nearest(tf, track.world)
    good, _ = track.sample_nearest(tf, track.world_ok)
    uv, _, conf = track.sample(tf, np.arange(33))
    ok = near & good & ((conf > 0.15).sum(1) >= 10)
    P = np.zeros((len(s), 33, 3))
    for i in np.flatnonzero(ok):
        P[i] = W[i] + solve_translation(W[i], uv[i], np.clip(conf[i], 0.01, 1) * ROOT_WEIGHT, cam.f, cam.cx, cam.cy)
    return P * 100, ok


CORE = np.array([11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28])
MIRROR = np.array([12, 11, 14, 13, 16, 15, 24, 23, 26, 25, 28, 27])


def pair_pose(Pa, oka, Pb, okb, mirror=False):
    """Relative pose x_a = R x_b + t from 3D points seen by both, possibly each with its own distortion.
    mirror: b has left and right the wrong way round. Returns (R, t, quality 0..1)."""
    ok = oka & okb
    if ok.sum() < 5:
        return np.eye(3), np.zeros(3), 0.0
    A, B = Pa[ok][:, CORE], Pb[ok][:, MIRROR if mirror else CORE]
    ca, cb = A.mean(1, keepdims=True), B.mean(1, keepdims=True)
    return _rotation_between(A, B, ca, cb)


def _rotation_between(A, B, ca, cb):
    H = np.einsum("tni,tnj->tij", A - ca, B - cb)
    U, sv, Vt = np.linalg.svd(H)
    D = np.broadcast_to(np.eye(3), U.shape).copy()
    D[:, 2, 2] = np.sign(np.linalg.det(U @ Vt))
    R = U @ D @ Vt
    M, inl, spread = K.mean_rotation(R, np.sqrt(np.maximum(sv[:, 1], 1e-6)))
    t = np.median(ca[:, 0] - cb[:, 0] @ M.T, axis=0)
    return M, t, inl / (1 + spread / 20)


def initial_points(obs, cams, s, tracks):
    """Triangulated joints, with gaps filled from the monocular guess of the first camera that has one."""
    uv, _, w = obs.at(cams, s)
    X, good = K.triangulate(cams, uv, w)
    # drop the worst view of points that do not fit, then triangulate again
    if len(cams) > 2:
        r = np.stack([np.linalg.norm(c.project(X) - u, axis=-1) for c, u in zip(cams, uv)]) * w
        worst = r.argmax(0)
        bad = np.take_along_axis(r, worst[None], 0)[0] > 4
        w2 = w.copy()
        np.put_along_axis(w2, worst[None], np.where(bad, 0, np.take_along_axis(w, worst[None], 0)[0])[None], 0)
        X2, g2 = K.triangulate(cams, uv, w2)
        X, good = np.where(g2[..., None], X2, X), good | g2
    for t, c in zip(tracks, cams):
        if good.all():
            break
        P, ok = root_positions(t, c, s)
        M = (P[:, obs.joints] - c.t) @ c.R
        use = ~good & ok[:, None]
        X, good = np.where(use[..., None], M, X), good | use
    if not good.all():
        mean = np.nanmean(np.where(good[..., None], X, np.nan), axis=(0, 1)) if good.any() else np.zeros(3)
        X = np.where(good[..., None], X, mean)
    return X


def lengths_from(X, stature=172.0):
    d = np.linalg.norm(X[:, BA] - X[:, BB], axis=-1)
    L = np.array([np.median(d[:, BL == k]) for k in range(len(BONES))])
    return np.clip(L, 0.6 * SHARE * stature, 1.5 * SHARE * stature)
