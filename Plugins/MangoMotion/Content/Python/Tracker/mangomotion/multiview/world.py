# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Floor, facing direction and metric size: from an arbitrary camera frame to the take's world."""
import numpy as np

from .. import geometry as G
from ..body import knee_flexion

EYES, EARS = [2, 5], [7, 8]
ADULT_CM = 171.0          # used only when nobody told us the height
EYE_SHARE = 0.936         # eye height / stature, adults (ANSUR and NASA-STD-3000 agree within 0.5 %)
UPRIGHT_SIG = np.radians(4.0)
LEVEL_SIG = np.radians(3.0)
SPOT_CM = 2.5


def unit(v):
    return v / max(np.linalg.norm(v), 1e-9)


def _standing(P):
    """Frames in which the performer stands or walks upright; needs no idea of where 'up' is."""
    bend = knee_flexion(P).max(1)
    hip, sh = (P[:, 23] + P[:, 24]) / 2, (P[:, 11] + P[:, 12]) / 2
    an = (P[:, 27] + P[:, 28]) / 2
    a, b = hip - an, sh - hip
    c = np.einsum("ti,ti->t", a, b) / np.maximum(np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1), 1e-6)
    spread = np.linalg.norm(P[:, 27] - P[:, 28], axis=1) / np.maximum(np.linalg.norm(a, axis=1), 1e-6)
    return (bend < 45) & (c > .93) & (spread < .6)


def _resting_spots(P, seen, fps):
    """Places (N,3) at which a heel or toe stood still."""
    spots = []
    for j in (29, 30, 31, 32):
        p = P[:, j]
        v = np.linalg.norm(np.gradient(p, axis=0), axis=1) * fps if len(p) > 1 else np.zeros(len(p))
        e = np.flatnonzero(np.diff(np.concatenate([[0], ((v < 22) & seen).astype(int), [0]])))
        for a, b in zip(e[::2], e[1::2]):
            if b - a >= max(.12 * fps, 2):
                spots.append(np.median(p[a:b], 0))
    out = []
    for q in spots:  # standing on one spot for long is no extra evidence
        if all(np.linalg.norm(q - o) > 8 for o in out):
            out.append(q)
    return np.array(out).reshape(-1, 3)


def find_up(P, seen, fps, cams=()):
    """Unit up vector and floor offset d (floor: x @ up = d). P (T,33,3), seen (T,) usable frames.

    Evidence, each with its usual accuracy: the body axis while standing, the horizon of the cameras (people put
    phones and webcams down level, whatever they aim at), and the spots where feet rest, which share one plane."""
    st = _standing(P) & seen
    use = st if st.sum() >= 5 else seen
    axis = (P[:, 11] + P[:, 12] - P[:, 27] - P[:, 28]) / 2
    axis = axis / np.maximum(np.linalg.norm(axis, axis=1, keepdims=True), 1e-6)
    u0 = unit(np.median(axis[use], 0))
    sig = UPRIGHT_SIG if st.sum() >= 5 else 4 * UPRIGHT_SIG
    X = np.array([c.R[0] for c in cams]).reshape(-1, 3)
    top = unit(np.sum([-c.R[1] for c in cams], 0)) if len(cams) else u0
    spots = _resting_spots(P, seen, fps)
    # looking up or down adds a common part to the image "up" that cancels only with cameras all around
    up = unit(u0 / sig ** 2 + top / np.radians(15) ** 2)
    d = 0.0
    for tol in (20, 12, 8, 6, 5, 5, 5, 5):
        low = np.min(P[:, [29, 30, 31, 32]] @ up, 1)
        d = float(np.percentile(low[seen], 10))
        e = X @ up
        B = np.eye(3) / sig ** 2 + (X.T * (1 / (1 + (e / .12) ** 2) / LEVEL_SIG ** 2)) @ X
        if len(spots) >= 3:
            h = spots @ up
            d = float(np.median(h[np.abs(h - d) < tol])) if (np.abs(h - d) < tol).any() else d
            Q = spots[np.abs(h - d) < tol]  # raised feet are above the floor, never below
            if len(Q) >= 3:
                m = Q.mean(0)
                B = B + (Q - m).T @ (Q - m) / SPOT_CM ** 2 * min(1, 5 / len(Q))
                d = float(np.median(Q @ up))
        up = unit(np.linalg.solve(B, u0 / sig ** 2))
    if len(spots) >= 3:
        h = spots @ up
        near = np.abs(h - d) < 5
        d = float(np.median(h[near])) if near.any() else d
    return up, d, len(spots)


def facing(P, up, n):
    """Horizontal direction the pelvis and chest face over the first n frames."""
    lr = (P[:n, 23] - P[:n, 24]) + (P[:n, 11] - P[:n, 12])  # towards the own left
    f = np.cross(lr, up)  # left x up = forward in a right-handed frame
    f = np.median(f / np.maximum(np.linalg.norm(f, axis=1, keepdims=True), 1e-6), 0)
    f = f - up * (f @ up)
    return unit(f) if np.linalg.norm(f) > .2 else unit(np.cross(np.eye(3)[np.argmin(np.abs(up))], up))


def stature(P, up, d, shape):
    """Standing height in the units of P: eye level while upright, else the sum of the segments."""
    legs = shape.limb[(G.L_HIP, G.L_KN)] + shape.limb[(G.L_KN, G.L_AN)]
    chain = (legs + shape.torso + shape.neck) / .862  # measured with this detector on people and on VidMH
    st = _standing(P)
    hip, an = (P[:, 23] + P[:, 24]) @ up / 2, (P[:, 27] + P[:, 28]) @ up / 2
    eye = P[:, EYES].mean(1) @ up - d + np.maximum(legs - (hip - an), 0)  # as if the knees were straight
    if st.sum() >= 8:
        e = float(np.percentile(eye[st], 60)) / EYE_SHARE
        if .88 < e / chain < 1.12:
            return (2 * e + chain) / 3
    return chain


def align(up, d, fwd, origin):
    """R, t with x_world = R x + t: floor at z = 0, `fwd` along +X, `origin` above X = Y = 0."""
    y = np.cross(up, fwd)
    R = np.stack([fwd, y, up])
    t = -R @ origin
    t[2] = -d
    return R, t
