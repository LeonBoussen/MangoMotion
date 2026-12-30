# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Coordinate conversion, root recovery, constant bone lengths and leg IK."""
import math

import numpy as np

from .schema import J

L_SH, R_SH, L_EL, R_EL, L_WR, R_WR = 11, 12, 13, 14, 15, 16
L_HIP, R_HIP, L_KN, R_KN, L_AN, R_AN = 23, 24, 25, 26, 27, 28
HEAD = np.arange(11)
FEET = {"left": (L_HIP, L_KN, L_AN, J["left_heel"], J["left_foot_index"]),
        "right": (R_HIP, R_KN, R_AN, J["right_heel"], J["right_foot_index"])}
# (parent, child, mirrored bone index) limbs whose length is averaged over both sides
LIMBS = [((L_SH, L_EL), (R_SH, R_EL)), ((L_EL, L_WR), (R_EL, R_WR)),
         ((L_HIP, L_KN), (R_HIP, R_KN)), ((L_KN, L_AN), (R_KN, R_AN)),
         ((L_WR, 17), (R_WR, 18)), ((L_WR, 19), (R_WR, 20)), ((L_WR, 21), (R_WR, 22))]
HAND_BONES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (0, 9), (9, 10), (10, 11),
              (11, 12), (0, 13), (13, 14), (14, 15), (15, 16), (0, 17), (17, 18), (18, 19), (19, 20)]


def cam_to_ue(p):
    """Camera axes (x image-right, y down, z away, metres) -> Unreal (X fwd, Y right, Z up, cm)."""
    p = np.asarray(p, float)
    return np.stack([-p[..., 2], -p[..., 0], -p[..., 1]], -1) * 100.0


def focal_px(width, height, fov_deg):
    """Focal length in pixels; the FOV is that of the longer image side."""
    return 0.5 * max(width, height) / math.tan(math.radians(fov_deg) / 2)


def solve_translation(world, uv, weight, f, cx, cy, iters=4):
    """Camera-space translation t (metres) minimising the reprojection error of world + t to pixels uv.

    MediaPipe world landmarks are already aligned with the camera axes, so only a translation is unknown:
    f (X+tx) = u (Z+tz) is linear. Reweighted a few times so that a wrong limb does not pull the root."""
    X = np.asarray(world, float)
    u, v = uv[:, 0] - cx, uv[:, 1] - cy
    n = len(X)
    A = np.zeros((2 * n, 3))
    A[:n, 0], A[:n, 2] = f, -u
    A[n:, 1], A[n:, 2] = f, -v
    b = np.concatenate([u * X[:, 2] - f * X[:, 0], v * X[:, 2] - f * X[:, 1]])
    w = np.sqrt(np.clip(weight, 1e-4, None))
    r = np.ones(n)
    t = np.array([0, 0, 3.0])
    for _ in range(iters):
        ww = np.tile(w * r, 2)
        t = np.linalg.lstsq(A * ww[:, None], b * ww, rcond=None)[0]
        t[2] = np.clip(t[2], 0.3, 30.0)
        e = (A @ t - b).reshape(2, n)
        e = np.hypot(*e) / f  # metres at the depth of the point
        r = 1 / np.sqrt(1 + (e / 0.06) ** 2)
    t[0] = np.sum((w * r) ** 2 * (u * (X[:, 2] + t[2]) / f - X[:, 0])) / np.sum((w * r) ** 2)
    t[1] = np.sum((w * r) ** 2 * (v * (X[:, 2] + t[2]) / f - X[:, 1])) / np.sum((w * r) ** 2)
    return t


def _unit(v, fallback=(0.0, 0.0, 1.0)):
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return np.where(n > 1e-6, v / np.maximum(n, 1e-6), np.asarray(fallback, float))


def kabsch(template, pts, weight=None):
    """Rotations R (T,3,3) with R @ template ~ pts (both relative to their own origin)."""
    w = np.ones(template.shape[0]) if weight is None else weight
    H = np.einsum("n,ni,tnj->tij", w, template, pts)
    U, _, Vt = np.linalg.svd(H)
    V = np.swapaxes(Vt, -1, -2)
    d = np.sign(np.linalg.det(V @ np.swapaxes(U, -1, -2)))
    D = np.broadcast_to(np.eye(3), V.shape).copy()
    D[:, 2, 2] = d
    return V @ D @ np.swapaxes(U, -1, -2)


def _rigid_template(rel):
    """Mean shape of a rigid cluster over time (generalised Procrustes, two rounds)."""
    tpl = rel[len(rel) // 2]
    for _ in range(3):
        R = kabsch(tpl, rel)
        tpl = np.median(np.einsum("tji,tnj->tni", R, rel), axis=0)
    return tpl


class BodyShape:
    """Constant proportions of one performer, measured over many frames (UE cm)."""

    def __init__(self, P, vis):
        P = np.asarray(P, float)

        def length(a, b):
            d = np.linalg.norm(P[:, a] - P[:, b], axis=-1)
            w = np.minimum(vis[:, a], vis[:, b])
            good = w >= max(0.5, np.quantile(w, 0.5) * 0.9)
            return float(np.median(d[good] if good.sum() >= 5 else d)), float(np.median(w))

        self.limb = {}
        for l, r in LIMBS:
            (dl, wl), (dr, wr) = length(*l), length(*r)
            self.limb[l] = self.limb[r] = max((dl * (wl + .05) + dr * (wr + .05)) / (wl + wr + .1), 1.0)
        self.hip = max(length(L_HIP, R_HIP)[0], 5.0)
        self.shoulder = max(length(L_SH, R_SH)[0], 5.0)
        hip, sh = self._mid(P, L_HIP, R_HIP), self._mid(P, L_SH, R_SH)
        self.torso = float(np.median(np.linalg.norm(sh - hip, axis=-1)))
        ears = self._mid(P, 7, 8)
        self.neck = float(np.median(np.linalg.norm(ears - sh, axis=-1)))
        self.head = _rigid_template(P[:, HEAD] - ears[:, None])
        self.foot = {}
        for s, (_, _, a, h, i) in FEET.items():
            self.foot[s] = _rigid_template(P[:, [a, h, i]] - P[:, [a]])

    @staticmethod
    def _mid(P, a, b):
        return (P[:, a] + P[:, b]) / 2

    def apply(self, P):
        """Rebuild (T,33,3) outward from the pelvis with these lengths, keeping every bone direction."""
        P = np.asarray(P, float)
        Q = P.copy()
        hip, sh, ears = self._mid(P, L_HIP, R_HIP), self._mid(P, L_SH, R_SH), self._mid(P, 7, 8)
        d = _unit(P[:, R_HIP] - P[:, L_HIP], (0, 1, 0)) * self.hip / 2
        Q[:, L_HIP], Q[:, R_HIP] = hip - d, hip + d
        qsh = hip + _unit(sh - hip) * self.torso
        d = _unit(P[:, R_SH] - P[:, L_SH], (0, 1, 0)) * self.shoulder / 2
        Q[:, L_SH], Q[:, R_SH] = qsh - d, qsh + d
        qe = qsh + _unit(ears - sh) * self.neck
        Q[:, HEAD] = qe[:, None] + np.einsum("tij,nj->tni", kabsch(self.head, P[:, HEAD] - ears[:, None]), self.head)
        for l, r in LIMBS:
            for a, b in (l, r):
                Q[:, b] = Q[:, a] + _unit(P[:, b] - P[:, a], (0, 0, -1)) * self.limb[(a, b)]
        for s, (_, _, a, h, i) in FEET.items():
            R = kabsch(self.foot[s], P[:, [a, h, i]] - P[:, [a]])
            Q[:, [a, h, i]] = Q[:, [a]] + np.einsum("tij,nj->tni", R, self.foot[s])
        return Q

    @property
    def forearm(self):
        return self.limb[(L_EL, L_WR)]

    @property
    def height(self):
        """Approximate standing height."""
        return self.limb[(L_HIP, L_KN)] + self.limb[(L_KN, L_AN)] + self.torso + self.neck + 8 + 12


def hand_lengths(H):
    """Median bone lengths of (T,21,3)."""
    return np.array([np.median(np.linalg.norm(H[:, b] - H[:, a], axis=-1)) for a, b in HAND_BONES])


def apply_hand_lengths(H, lengths):
    H = np.asarray(H, float)
    Q = np.zeros_like(H)
    Q[:, 0] = H[:, 0]
    for (a, b), n in zip(HAND_BONES, lengths):
        Q[:, b] = Q[:, a] + _unit(H[:, b] - H[:, a]) * n
    return Q


def leg_ik(hip, knee, target, thigh, shin):
    """Two-bone IK keeping the bend plane of the given knee. Returns (knee, ankle) (ankle clamped to reach)."""
    d = target - hip
    dist = np.linalg.norm(d)
    u = d / max(dist, 1e-6)
    reach = float(np.clip(dist, abs(thigh - shin) + 0.5, (thigh + shin) * 0.9995))
    k = knee - hip
    bend = k - u * (k @ u)
    n = np.linalg.norm(bend)
    if n < 0.05:
        bend = np.array([1.0, 0, 0]) - u * u[0]
        n = max(np.linalg.norm(bend), 1e-6)
    bend /= n
    a = (thigh ** 2 - shin ** 2 + reach ** 2) / (2 * reach)
    return hip + u * a + bend * math.sqrt(max(thigh ** 2 - a * a, 0)), hip + u * reach


def pitch_about_y(P, angle):
    """Rotate about the UE Y axis; a positive angle tips the top of an upright body towards +X."""
    c, s = math.cos(angle), math.sin(angle)
    Q = np.array(P, float)
    Q[..., 0] = c * P[..., 0] + s * P[..., 2]
    Q[..., 2] = -s * P[..., 0] + c * P[..., 2]
    return Q


def head_rotator(M):
    """MediaPipe facial transformation matrix -> Unreal [pitch, yaw, roll] degrees.

    The face geometry space is x image-right, y up, z towards the camera; the face looks along +z."""
    R = np.asarray(M, float)[:3, :3]
    R = R / np.linalg.norm(R, axis=0, keepdims=True)

    def ue(v):
        return np.array([v[2], -v[0], v[1]])
    fwd, right, up = ue(R[:, 2]), ue(-R[:, 0]), ue(R[:, 1])
    return np.array([math.degrees(math.asin(np.clip(fwd[2], -1, 1))),
                     math.degrees(math.atan2(fwd[1], fwd[0])),
                     math.degrees(math.atan2(-right[2], up[2]))])


def rotator_matrix(pyr):
    """Rows = forward, right, up axes of an Unreal FRotator [pitch, yaw, roll]."""
    p, y, r = np.radians(pyr)
    sp, cp, sy, cy, sr, cr = math.sin(p), math.cos(p), math.sin(y), math.cos(y), math.sin(r), math.cos(r)
    return np.array([[cp * cy, cp * sy, sp],
                     [sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp],
                     [-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp]])


def rotator_from_matrix(A):
    """Inverse of rotator_matrix."""
    return np.array([math.degrees(math.asin(np.clip(A[0, 2], -1, 1))),
                     math.degrees(math.atan2(A[0, 1], A[0, 0])),
                     math.degrees(math.atan2(-A[1, 2], A[2, 2]))])
