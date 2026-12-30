# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Head orientation from every view that shows the face, and the best camera for the face at each moment."""
import numpy as np
from scipy.spatial.transform import Rotation

from ..filters import interpolate_gaps, smooth_adaptive
from . import cams as K
from .calibrate import robust

# Rigid face points in head axes (x forward, y own left, z up, cm) for the dlib landmarks FACE68. Taken from the
# canonical face of MediaPipe (Apache-2.0), whose forward axis is level when somebody looks straight ahead.
FACE68 = np.array(list(range(17, 48)) + [48, 54])
CANON = np.array([(2.83, -5.72, 4.25), (3.75, -4.99, 4.80), (4.47, -3.99, 5.11), (5.02, -2.76, 5.10), (5.32, -1.40,
                  5.01), (5.32, 1.40, 5.01), (5.02, 2.76, 5.10), (4.47, 3.99, 5.11), (3.75, 4.99, 4.80), (2.83,
                  5.72, 4.25), (5.24, 0.00, 3.27), (6.32, 0.00, 1.73), (7.24, 0.00, 0.37), (7.59, 0.00, -0.46),
                  (5.24, -1.41, -1.71), (5.87, -0.60, -2.01), (6.06, 0.00, -2.09), (5.87, 0.60, -2.01), (5.24, 1.41,
                  -1.71), (3.17, -4.45, 2.66), (3.72, -3.67, 2.93), (3.87, -2.72, 2.96), (3.76, -1.86, 2.59), (3.78,
                  -2.72, 2.32), (3.64, -3.67, 2.36), (3.76, 1.86, 2.59), (3.87, 2.72, 2.96), (3.72, 3.67, 2.93),
                  (3.17, 4.45, 2.66), (3.64, 3.67, 2.36), (3.78, 2.72, 2.32), (4.28, -2.46, -4.34), (4.28, 2.46,
                  -4.34)])
FW = np.where(np.isin(FACE68, np.r_[17:27, 48, 54]), .45, 1.0)  # brows and mouth corners move with the expression
TRUST, SHARP, PROFILE = 12.0, 2.0, .1  # SHARP: errors of face points move together, so shape is known better than place
NOSE_DROP = np.radians(4.0)  # the plugin's idea of a level head: nose 4 degrees below the ears


def kabsch(A, B, w):
    """R, t with R A + t ~ B for batches: A (N,3), B (T,N,3), w (T,N)."""
    s = np.maximum(w.sum(1), 1e-9)[:, None]
    ca, cb = (w @ A) / s, np.einsum("tn,tni->ti", w, B) / s
    H = np.einsum("tn,tni,tnj->tij", w, B - cb[:, None], A[None] - ca[:, None])
    U, _, Vt = np.linalg.svd(H)
    D = np.tile(np.eye(3), (len(B), 1, 1))
    D[:, 2, 2] = np.sign(np.linalg.det(U @ Vt))
    R = U @ D @ Vt
    return R, cb - np.einsum("tij,tj->ti", R, ca)


def chest_axes(X, fps):
    """Forward, own left and up of the chest, (T,3,3) as columns."""
    up = X[:, [11, 12]].mean(1) - X[:, [23, 24]].mean(1)
    left = X[:, 11] - X[:, 12]
    f = np.cross(left, up)
    f /= np.maximum(np.linalg.norm(f, axis=1, keepdims=True), 1e-6)
    left = np.cross(up, f)
    left /= np.maximum(np.linalg.norm(left, axis=1, keepdims=True), 1e-6)
    return smooth_rotations(np.stack([f, left, np.cross(f, left)], 2), fps, 1.5, 4)


def visibility(R, t, tpl, cams):
    """(C,T,N) 0..1: does this side of the head face the camera? Models invent what they cannot see."""
    n = tpl + [2.0, 0, 0]
    n = n / np.linalg.norm(n, axis=1, keepdims=True)
    q = np.einsum("tij,nj->tni", R, n)
    out = []
    for c in cams:
        d = c.center - t
        d /= np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-6)
        front = np.clip((R[:, :, 0] * d).sum(1) / .6, PROFILE, 1)  # landmarks of a profile are biased: last resort only
        out.append(np.clip((np.einsum("tni,ti->tn", q, d) + .15) / .5, 0, 1) * front[:, None])
    return np.array(out)


# how far the head usually turns away from the chest: tilt to the side, nod, turn
TURN = .3 / np.radians([14.0, 24.0, 40.0]) ** 2


def refine(R, t, tpl, uv, w, cams, chest, iters=8, limit=25):
    """Per-frame rigid pose of the template by reprojection. uv (C,T,N,2), w (C,T,N). Returns R, t, information."""
    T = len(R)
    R, t = R.copy(), t.copy()
    R0, t0 = R.copy(), t.copy()
    for _ in range(iters):
        q = np.einsum("tij,nj->tni", R, tpl)
        X = q + t[:, None]
        H, g = np.zeros((T, 6, 6)), np.zeros((T, 6))
        sk = np.zeros(q.shape + (3,))
        sk[..., 0, 1], sk[..., 0, 2], sk[..., 1, 2] = q[..., 2], -q[..., 1], q[..., 0]
        sk -= np.swapaxes(sk, -1, -2)
        for i, c in enumerate(cams):
            p, A, *_ = c.project(X, True)
            r = p - uv[i]
            ww = w[i] ** 2 * robust((r ** 2).sum(-1) * w[i] ** 2, 2.5)
            JX = A @ c.R
            J = np.concatenate([JX @ sk, JX], -1)
            H += np.einsum("tnki,tnkj,tn->tij", J, J, ww)
            g += np.einsum("tnki,tnk,tn->ti", J, r, ww)
        info = H.copy()
        off = Rotation.from_matrix(R @ np.swapaxes(chest, 1, 2)).as_rotvec()
        W = np.einsum("tij,j,tkj->tik", chest, TURN, chest)
        H[:, :3, :3] += W
        g[:, :3] += np.einsum("tij,tj->ti", W, off)
        H[:, range(6), range(6)] += [30, 30, 30, .02, .02, .02]
        dx = -np.linalg.solve(H, g[..., None])[..., 0]
        R = K.rodrigues(np.clip(dx[:, :3], -.4, .4)) @ R
        t = t + np.clip(dx[:, 3:], -10, 10)
    lost = np.linalg.norm(t - t0, axis=1) > limit
    R[lost], t[lost] = R0[lost], t0[lost]
    return R, t, info


def smooth_rotations(R, fps, slow=2.5, fast=7.0):
    """Zero-phase smoothing in the 6D representation, more for a still head than for a quick turn."""
    v = R[:, :, :2].transpose(0, 2, 1) * 60.0  # as if two points 60 cm away
    v = smooth_adaptive(v, fps, slow, fast, 20, 120)
    a = v[:, 0] / np.linalg.norm(v[:, 0], axis=1, keepdims=True)
    b = v[:, 1] - a * (a * v[:, 1]).sum(1, keepdims=True)
    b /= np.linalg.norm(b, axis=1, keepdims=True)
    return np.stack([a, b, np.cross(a, b)], 2)


def solve_head(X, face_uv, face_w, ear_uv, ear_w, cams, fps):
    """X (T,33,3) fused body points in the metric world (cm). face_uv (C,T,33,2) for FACE68, ear_uv (C,T,2,2).
    Returns (R (T,3,3) head axes -> world, ear centre (T,3), confidence (T,), half ear distance, template (N,3))."""
    T = len(X)
    chest = chest_axes(X, fps)
    ears = X[:, [7, 8]]
    mid = ears.mean(1)
    # a first pose from nose, eyes and ears, good enough to start from
    lat = ears[:, 0] - ears[:, 1]
    lat /= np.maximum(np.linalg.norm(lat, axis=1, keepdims=True), 1e-6)
    f = (X[:, 0] + X[:, 2] + X[:, 5]) / 3 - mid
    f -= lat * (f * lat).sum(1, keepdims=True)
    f /= np.maximum(np.linalg.norm(f, axis=1, keepdims=True), 1e-6)
    R0 = np.stack([f, lat, np.cross(f, lat)], 2)
    tilt = K.rodrigues(np.array([0, np.radians(12.0), 0]))  # nose and eyes lie about 12 degrees above the ears
    R0 = R0 @ tilt
    lost = K.angle_between(R0, chest) > 75
    R0[lost] = chest[lost]
    face_w = face_w * visibility(R0, mid, CANON, cams)
    ear_w = ear_w * np.clip(visibility(R0, mid, np.array([[-2.0, 7, 0], [-2, -7, 0]]), cams), .15, 1)
    B, ok = K.triangulate(cams, face_uv, face_w)
    e = np.stack([np.linalg.norm(c.project(B) - u, axis=-1) * w for c, u, w in zip(cams, face_uv, face_w)])
    ok &= (e < 3).all(0)
    w = ok * FW
    good = w.sum(1) > 6
    tpl, scale = CANON.copy(), 1.0
    ear_l = np.array([-2.5, 7.4, 0.5])
    if good.sum() >= 8:
        for _ in range(3):  # the performer's own face, held in the canonical orientation
            R, t = kabsch(tpl, B[good], w[good])
            L = np.einsum("tji,tnj->tni", R, B[good] - t[:, None])
            L = np.where(ok[good][..., None], L, np.nan)
            n = ok[good].sum(0)
            with np.errstate(all="ignore"):
                own = np.nanmedian(np.where(ok[good].sum(0)[None, :, None] > 5, L, 0.0), 0)
            have = n > 5
            own[~have] = tpl[~have]
            own[:, 1:2] = own[:, 1:2]
            cw = FW * have
            ca, cb = np.average(CANON, 0, cw), np.average(own, 0, cw)
            scale = float(np.sqrt((cw[:, None] * (own - cb) ** 2).sum() / (cw[:, None] * (CANON - ca) ** 2).sum()))
            scale = float(np.clip(scale, .8, 1.25))
            Rc, tc = kabsch(CANON * scale, own[None], cw[None])
            own = (own - tc[0]) @ Rc[0]
            k = np.minimum(n / 40, 1)[:, None] * .7
            tpl = CANON * scale * (1 - k) + own * k
        R, t = kabsch(tpl, B[good], w[good])
        E = np.einsum("tji,tnj->tni", R, ears[good] - t[:, None])
        E = np.median(E, 0)
        E = np.array([(E[0, 0] + E[1, 0]) / 2, np.clip((E[0, 1] - E[1, 1]) / 2, 5.5, 9.5), (E[0, 2] + E[1, 2]) / 2])
        ear_l = np.clip(E, [-6, 5.5, -3], [1, 9.5, 4])
        R0[good] = R
    elif (face_w > 0).any():
        # only one view of the face: its size follows from the distance the body solve gives
        ww = face_w * FW * SHARP
        R, t, info = refine(R0, mid - np.einsum("tij,j->ti", R0, ear_l * [1, 0, 1]), tpl, face_uv, ww, cams, chest,
                            limit=150)
        i = int(np.argmax(ww.sum((1, 2))))
        z = (t @ cams[i].R.T + cams[i].t)[:, 2]
        z0 = (mid @ cams[i].R.T + cams[i].t)[:, 2]
        sees = ww[i].sum(1) > .5 * ww[i].sum(1).max()
        scale = float(np.clip(np.median((z0 / np.maximum(z, 1))[sees]), .8, 1.25))
        tpl, ear_l = tpl * scale, ear_l * scale
    full = np.concatenate([tpl, [ear_l, ear_l * [1, -1, 1]]])
    c0 = np.array([ear_l[0], 0, ear_l[2]])
    t0 = mid - np.einsum("tij,j->ti", R0, c0)
    uv = np.concatenate([face_uv, ear_uv], 2)
    ww = np.concatenate([face_w * FW * SHARP, ear_w * .6], 2)
    R, t, info = refine(R0, t0, full, uv, ww, cams, chest)
    # information about the weakest rotation axis, per frame
    rot = info[:, :3, :3] - info[:, :3, 3:] @ np.linalg.solve(info[:, 3:, 3:] + 1e-6 * np.eye(3), info[:, 3:, :3])
    lam = np.linalg.eigvalsh(rot)[:, 0]
    sig = np.degrees(1 / np.sqrt(np.maximum(lam, 1e-6)))
    trust = sig < TRUST
    # where no view shows enough of the face the head keeps its angle to the chest, blending from one trusted moment
    # to the next
    if trust.sum() >= 2:
        D = interpolate_gaps(np.einsum("tji,tjk->tik", chest, R), trust)
    else:
        D = np.tile(np.eye(3), (T, 1, 1))
    U, _, Vt = np.linalg.svd(D)
    S = np.tile(np.eye(3), (T, 1, 1))
    S[:, 2, 2] = np.linalg.det(U @ Vt)
    R = np.where(trust[:, None, None], R, chest @ U @ S @ Vt)
    # single wrong frames
    from scipy.ndimage import median_filter
    med = median_filter(R, size=(7, 1, 1), mode="nearest")
    U, _, Vt = np.linalg.svd(med)
    med = U @ Vt
    jump = K.angle_between(R, med) > 20
    R = np.where(jump[:, None, None], med, R)
    ear_mid = np.where(trust[:, None], t + np.einsum("tij,j->ti", R, c0), mid)
    return R, ear_mid, np.clip(1.2 - sig / 8, .1, 1), float(ear_l[1]), full - c0


def head_points(R, mid, half, tpl):
    """The 11 head joints of the protocol. The nose is placed so that a level head reads as level downstream."""
    f = {int(k): i for i, k in enumerate(FACE68)}
    L = np.zeros((11, 3))
    nose = np.linalg.norm(tpl[f[30]][[0, 2]])
    L[0] = [nose * np.cos(NOSE_DROP), 0, -nose * np.sin(NOSE_DROP)]
    for j, a, b in ((1, 42, 42), (3, 45, 45), (2, 42, 45)):
        p, q = tpl[f[a]], tpl[f[b]]
        L[j] = (p + q) / 2
        L[j + 3] = L[j] * [1, -1, 1]
    L[7], L[8] = [0, half, 0], [0, -half, 0]
    m = tpl[f[54]]
    L[9], L[10] = m, m * [1, -1, 1]
    return mid[:, None] + np.einsum("tij,nj->tni", R, L)
