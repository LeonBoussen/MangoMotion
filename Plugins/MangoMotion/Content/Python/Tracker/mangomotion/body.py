# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Offline clean-up: raw per-frame detections -> smooth, grounded, constant-proportion motion in UE space."""
import numpy as np
from scipy.ndimage import gaussian_filter1d, maximum_filter1d, minimum_filter1d

from . import geometry as G
from .detect import ROOT_WEIGHT
from .filters import interpolate_gaps, reject_outliers, resample, smooth_adaptive
from .schema import J, LH, RH, body_frame

HEELTOE = {"left": (J["left_heel"], J["left_foot_index"]), "right": (J["right_heel"], J["right_foot_index"])}
SUPPORT = [(J["left_heel"], 0), (J["right_heel"], 0), (J["left_foot_index"], 0), (J["right_foot_index"], 0),
           (G.L_HIP, 10), (G.R_HIP, 10), (G.L_KN, 5), (G.R_KN, 5), (G.L_WR, 3), (G.R_WR, 3)]
HAND_FOREARM = 0.72  # wrist..middle finger tip / elbow..wrist


def support_height(P):
    """Height of the lowest body part that can carry weight, (T,)."""
    return np.min([P[:, i, 2] - r for i, r in SUPPORT], axis=0)


def estimate_lean(P, vis):
    """Systematic forward/backward tilt (radians): camera pitch plus MediaPipe's tendency to lean people.

    Median tilt of ankles->shoulders while standing on straight legs; 0 when that is hardly ever seen."""
    an, sh, hip = (P[:, a] + P[:, b] for a, b in ((G.L_AN, G.R_AN), (G.L_SH, G.R_SH), (G.L_HIP, G.R_HIP)))
    axis, thigh, up = (sh - an) / 2, (hip - an) / 2, (sh - hip) / 2
    straight = np.ones(len(P), bool)
    for h, k, a, *_ in G.FEET.values():
        l1, l2 = np.linalg.norm(P[:, h] - P[:, k], axis=1), np.linalg.norm(P[:, k] - P[:, a], axis=1)
        straight &= np.linalg.norm(P[:, h] - P[:, a], axis=1) > 0.95 * (l1 + l2)
    cos = np.einsum("ti,ti->t", thigh, up) / np.maximum(np.linalg.norm(thigh, axis=1) * np.linalg.norm(up, axis=1), 1e-6)
    ok = straight & (cos > 0.93) & (axis[:, 2] > 0) & (vis[:, [27, 28]].min(1) > 0.5)
    ang = np.arctan2(axis[:, 0], axis[:, 2])
    ok &= np.abs(ang) < np.radians(35)
    if ok.sum() < max(5, 0.05 * len(P)):
        return 0.0
    return float(np.clip(np.median(ang[ok]), -np.radians(25), np.radians(25)))


def knee_flexion(P):
    """Degrees of bend per frame for the left and right knee, (T,2)."""
    out = []
    for h, k, a, *_ in G.FEET.values():
        u, v = P[:, k] - P[:, h], P[:, a] - P[:, k]
        c = np.einsum("ti,ti->t", u, v) / np.maximum(np.linalg.norm(u, axis=1) * np.linalg.norm(v, axis=1), 1e-6)
        out.append(np.degrees(np.arccos(np.clip(c, -1, 1))))
    return np.stack(out, 1)


def knee_bias(P, vis):
    """MediaPipe reads straight legs seen from the front as 20-40 degrees bent. The straightest the leg gets
    (5th percentile) is taken as straight, unless the image shows a real crouch. Returns degrees per leg."""
    flex = knee_flexion(P)
    torso = np.linalg.norm((P[:, 11] + P[:, 12] - P[:, 23] - P[:, 24])[:, 1:] / 2, axis=1)
    out = np.zeros(2)
    for i, (h, k, a, *_) in enumerate(G.FEET.values()):
        ref = np.percentile(flex[:, i], 5)
        near = (flex[:, i] <= ref + 5) & (vis[:, a] > 0.4)
        if not near.any() or ref > 38:
            continue
        ratio = np.linalg.norm((P[:, a] - P[:, h])[:, 1:], axis=1) / np.maximum(torso, 1e-6)
        if np.median(ratio[near]) > 1.35:  # leg / torso as seen in the image; 1.6 when standing straight
            out[i] = max(ref - 3.0, 0.0)
    return out


def straighten_legs(P, bias, shape):
    """Subtract the knee bias; the correction fades out towards strongly bent knees. Feet keep their orientation."""
    if not np.any(bias > 1):
        return P
    P = P.copy()
    flex = knee_flexion(P)
    for i, (h, k, a, heel, toe) in enumerate(G.FEET.values()):
        th, sh = shape.limb[(h, k)], shape.limb[(k, a)]
        f = flex[:, i]
        new = np.radians(np.maximum(f - bias[i] * np.clip(1 - (f - bias[i]) / 70, 0, 1), 0.0))
        reach = np.sqrt(th * th + sh * sh + 2 * th * sh * np.cos(new))
        for t in range(len(P)):
            d = P[t, a] - P[t, h]
            old = P[t, a].copy()
            P[t, k], P[t, a] = G.leg_ik(P[t, h], P[t, k], P[t, h] + d / max(np.linalg.norm(d), 1e-6) * reach[t], th, sh)
            P[t, [heel, toe]] += P[t, a] - old
    return P


def ground_level(P, fps, still=False):
    """Slowly varying lowest support height: follows drift, slopes and depth error but not jumps (< 1.5 s)."""
    m = support_height(P)
    if still:
        return np.full(len(m), np.percentile(m, 5))
    win = max(3, int(1.5 * fps) | 1)
    env = maximum_filter1d(minimum_filter1d(m, win, mode="nearest"), win, mode="nearest")
    return gaussian_filter1d(env, 0.35 * fps, mode="nearest")


def _segments(mask):
    d = np.diff(np.concatenate([[0], mask.astype(int), [0]]))
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))


def contact_segments(p, fps, vis=None, height=5.0, enter=28.0, leave=50.0, min_s=0.1):
    """[start, end) spans in which point p (T,3) stands on the ground: low and slow, with hysteresis."""
    v = np.linalg.norm(np.gradient(p, axis=0), axis=1) * fps if len(p) > 1 else np.zeros(len(p))
    core = (v < enter) & (p[:, 2] < height)
    wide = (v < leave) & (p[:, 2] < height * 1.5)
    # a foot at rest a bit above the floor is a height error, not a foot held in the air
    rest = (v < 0.45 * enter) & (p[:, 2] < height * 2)
    core, wide = core | rest, wide | rest
    if vis is not None:
        core &= vis > 0.4
    out = []
    for a, b in _segments(wide):
        if core[a:b].any() and b - a >= max(2, min_s * fps):
            out.append((a, b))
    return out


def split_contacts(p, segs, fps, reach):
    """Cut contacts in which the foot really went somewhere, at its fastest moment, until each piece stays in place."""
    q = gaussian_filter1d(p[:, :2], 0.05 * fps, axis=0, mode="nearest")
    speed = np.linalg.norm(np.gradient(q, axis=0), axis=1)
    out, todo, short = [], list(segs), max(3, int(0.1 * fps))
    while todo:
        a, b = todo.pop()
        if b - a < short:
            continue
        if np.linalg.norm(q[a:b] - np.median(q[a:b], axis=0), axis=1).max() <= reach:
            out.append((a, b))
            continue
        k = a + 1 + int(speed[a + 1:b - 1].argmax())
        todo += [(a, k - 1), (k + 2, b)]
    return sorted(out)


def lock_feet(P, shape, fps, vis, reach=None):
    """Pin heels/toes during contact: first by shifting the whole body, then the rest by leg IK.

    reach: how far (cm) a foot may be from its anchor and still count as planted; for input with measured depth.

    Returns (P, contacts) with contacts[(joint)] = segments."""
    P = P.copy()
    T = len(P)
    ramp = max(2, int(round(0.13 * fps)))
    contacts, corr, wt = {}, {}, {}
    for side, pts in HEELTOE.items():
        num, w = np.zeros((T, 3)), np.zeros(T)
        for j in pts:
            contacts[j] = contact_segments(P[:, j], fps, vis[:, j])
            if reach:
                contacts[j] = split_contacts(P[:, j], contacts[j], fps, reach)
            for a, b in contacts[j]:
                anchor = np.median(P[a:b, j], axis=0)
                anchor[2] = 0.0
                num[a:b] += anchor - P[a:b, j]
                w[a:b] += 1
        corr[side], wt[side] = num / np.maximum(w, 1)[:, None], w > 0
        corr[side][:, 2] = np.where(w > 0, -P[:, pts, 2].min(1), 0)  # the lowest point of the foot on the floor
    any_c = wt["left"] | wt["right"]
    if any_c.any():
        n = wt["left"].astype(float) + wt["right"]
        d = (corr["left"] * wt["left"][:, None] + corr["right"] * wt["right"][:, None]) / np.maximum(n, 1)[:, None]
        # between contacts the shift is interpolated; the pelvis itself stays smooth
        root = gaussian_filter1d(interpolate_gaps(d, any_c), 0.06 * fps, axis=0, mode="nearest")
        P += root[:, None]
    else:
        root = np.zeros((T, 3))
    # a planted foot out of reach of a straight leg means that the pelvis is too high
    drop = np.zeros(T)
    for side, (h, k, a, *_) in G.FEET.items():
        goal = P[:, a] + corr[side] - root
        reach = 0.998 * (shape.limb[(h, k)] + shape.limb[(k, a)])
        flat = np.linalg.norm((goal - P[:, h])[:, :2], axis=1)
        top = goal[:, 2] + np.sqrt(np.maximum(reach ** 2 - flat ** 2, 0))
        drop = np.maximum(drop, np.where(wt[side], P[:, h, 2] - top, 0))
    r = max(1, int(round(0.1 * fps)))
    drop = gaussian_filter1d(maximum_filter1d(np.minimum(drop, 15), 2 * r + 1, mode="nearest"), r / 2, mode="nearest")
    P[..., 2] -= drop[:, None]
    root = root - np.stack([0 * drop, 0 * drop, drop], 1)
    for side, (h, k, a, heel, toe) in G.FEET.items():
        res = np.zeros((T, 3))
        segs = _segments(wt[side])
        for s, e in segs:
            res[s:e] = corr[side][s:e] - root[s:e]
        # fade the residual out after release and in before touchdown
        fade = np.zeros((T, 3))
        fw = np.zeros(T)
        for s, e in segs:
            for i in range(1, ramp + 1):
                g = 0.5 + 0.5 * np.cos(np.pi * i / (ramp + 1))
                for t, edge in ((s - i, s), (e - 1 + i, e - 1)):
                    if 0 <= t < T and not wt[side][t]:
                        fade[t] += g * res[edge]
                        fw[t] += 1
        res += fade / np.maximum(fw, 1)[:, None]
        res[:, 2] = np.maximum(res[:, 2], -(np.minimum(P[:, heel, 2], P[:, toe, 2])))  # never below the floor
        for t in np.flatnonzero(np.abs(res).max(1) > 1e-3):
            old = P[t, a].copy()
            P[t, k], P[t, a] = G.leg_ik(P[t, h], P[t, k], old + res[t], shape.limb[(h, k)], shape.limb[(k, a)])
            P[t, [heel, toe]] += P[t, a] - old
    return P, contacts


def sliding(P, contacts, fps):
    """Mean horizontal speed (cm/s) of the contact points while they are in contact."""
    d = [np.linalg.norm(np.diff(P[a:b, j, :2], axis=0), axis=1) for j, s in contacts.items() for a, b in s if b - a > 1]
    return float(np.concatenate(d).mean() * fps) if d else 0.0


def _root_track(Q, uv, vis, fps, f, cx, cy):
    """Camera-space root (T,3) in metres; Q (T,33,3) UE cm, pelvis-centred."""
    world = np.stack([-Q[..., 1], -Q[..., 2], -Q[..., 0]], -1) / 100.0
    w = np.clip(vis, 0.02, 1) * ROOT_WEIGHT
    T = np.array([G.solve_translation(world[i], uv[i], w[i], f, cx, cy) for i in range(len(Q))])
    # monocular depth is by far the noisiest axis: clean it as log depth, then solve x/y again for that depth
    z, _ = reject_outliers(np.log(T[:, 2])[:, None, None], k=4, floor=0.04, win=max(5, int(0.4 * fps) | 1))
    zcm = np.exp(z[:, 0, 0]) * 100
    z = smooth_adaptive(zcm[:, None], fps, 0.8, 3.0, 40, 200)[:, 0] / 100
    zz = world[..., 2] + z[:, None]
    ww = w * ROOT_WEIGHT
    out = np.stack([(ww * ((uv[..., 0] - cx) * zz / f - world[..., 0])).sum(1) / ww.sum(1),
                    (ww * ((uv[..., 1] - cy) * zz / f - world[..., 1])).sum(1) / ww.sum(1), z], 1)
    out[:, :2] = smooth_adaptive(out[:, None, :2] * 100, fps, 2.5, 7.0, 12, 70)[:, 0] / 100
    return out


def _clean_hand(H, conf, t, grid, fps, forearm):
    """H (n,21,3) camera metres relative to the wrist, conf (n,) with 0 = missing."""
    ok = conf > 0
    if ok.sum() < 3:
        return np.zeros((len(grid), 21, 3)), np.zeros(len(grid))
    P = interpolate_gaps(G.cam_to_ue(np.nan_to_num(H)), ok, t)
    # a hand seen for only an instant between gaps is usually a false detection
    P, _ = reject_outliers(P, 4.0, 4.0, 5)
    P = resample(P, t, grid)
    P = smooth_adaptive(P, fps, 3.0, 8.0, 10, 60)
    ln = G.hand_lengths(P)
    size = ln[[8, 9, 10, 11]].sum()
    target = HAND_FOREARM * forearm
    ln = ln * np.clip(target / max(size, 1e-3), 0.7, 1.4)
    P = G.apply_hand_lengths(P, ln)
    # confidence: full near a detection, half inside short gaps, 0 beyond 0.4 s
    tk = t[ok]
    i = np.clip(np.searchsorted(tk, grid), 1, len(tk) - 1)
    before, after = np.abs(grid - tk[i - 1]), np.abs(tk[i] - grid)
    near = np.minimum(before, after)
    gap = before + after
    c = np.interp(grid, tk, conf[ok])
    step = np.median(np.diff(t)) if len(t) > 1 else 1 / fps
    c = np.where(near <= step, c, np.where(gap <= 0.4, c * 0.5, 0.0))
    return P, c


def fix_head(P, vis, faces, t, grid, fps):
    """Turn the head points (T,33,3) to the angle the face model sees.

    The pose model places the ears badly (hair, hats), which reads as a head that looks up. Where the face is
    visible its 3D fit decides; elsewhere the pose model's head is corrected by the usual difference."""
    ok = np.array([f is not None and abs(f["head"][1]) < 60 and abs(f["head"][0]) < 60 for f in faces])
    if ok.sum() < 5:
        return P
    # columns = forward, own right, up. A level head has its nose 4 degrees below the ears for the plugin
    F = np.array([G.rotator_matrix(f["head"]).T for f, k in zip(faces, ok) if k])
    mid = (P[:, 7] + P[:, 8]) / 2
    right = G._unit(P[:, 8] - P[:, 7], (0, 1, 0))
    fwd = P[:, 0] - mid
    fwd = G._unit(fwd - right * (fwd * right).sum(1, keepdims=True), (1, 0, 0))
    a = np.radians(4)
    up = np.cross(fwd, right)
    H = np.stack([fwd * np.cos(a) + up * np.sin(a), right, up * np.cos(a) - fwd * np.sin(a)], 2)
    tk = t[ok]
    near = np.clip(np.searchsorted(grid, tk), 0, len(grid) - 1)
    D = np.einsum("tji,tjk->tik", H[near], F)  # correction in head axes

    def ortho(M):
        U, _, Vt = np.linalg.svd(M)
        S = np.tile(np.eye(3), (len(M), 1, 1))
        S[:, 2, 2] = np.linalg.det(U @ Vt)
        return U @ S @ Vt
    usual = ortho(np.median(D, 0)[None])
    D = reject_outliers(D, 4.0, 0.15)[0]
    gap = np.min(np.abs(grid[:, None] - tk[None]), 1) if len(grid) * len(tk) < 5e7 else np.zeros(len(grid))
    w = np.clip((0.6 - gap) / 0.4, 0, 1)[:, None, None]
    C = ortho(w * resample(D, tk, grid) + (1 - w) * usual)
    C = ortho(gaussian_filter1d(C, 0.05 * fps, axis=0, mode="nearest"))
    new = ortho(H @ C)
    # one rigid head in the new axes: size from the old points, nose in the plugin's level position
    L = np.median(np.einsum("tji,tnj->tni", H, P[:, :11] - mid[:, None]), 0)
    tilt = np.median(np.degrees(np.arctan2(L[[2, 5], 2], L[[2, 5], 0])))
    c, s = np.cos(np.radians(12 - tilt)), np.sin(np.radians(12 - tilt))  # eyes lie about 12 degrees above the ears
    L[1:7] = L[1:7] @ np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    L[0] = np.hypot(L[0, 0], L[0, 2]) * np.array([np.cos(a), 0, -np.sin(a)])
    L[7], L[8] = [0, L[7, 1], 0], [0, L[8, 1], 0]
    P = P.copy()
    P[:, :11] = mid[:, None] + np.einsum("tij,nj->tni", new, L)
    return P


def clean_body(raw, fps, width, height, fov=60.0, performer_height=None, lean="auto", foot_lock=True, smooth=1.0,
               straighten=True, t0=None):
    """raw: list of {"t", "pose": dict|None, "left"/"right": (H, conf, uv)|None}. Returns (frames, stats)."""
    t = np.array([r["t"] for r in raw], float)
    t = t - (t[0] if t0 is None else t0)
    ok = np.array([r["pose"] is not None for r in raw])
    if not ok.any():
        raise RuntimeError("No person was detected in this video")

    def stack(key, shape):
        return interpolate_gaps(np.array([r["pose"][key] if r["pose"] else np.zeros(shape) for r in raw]), ok, t)
    world, uv, vis = stack("world", (33, 3)), stack("uv", (33, 2)), stack("vis", 33)
    step = float(np.median(np.diff(t))) if len(t) > 1 else 1 / fps
    grid = np.arange(max(1, int(round((t[-1] + step) * fps)))) / fps
    f, cx, cy = G.focal_px(width, height, fov), width / 2, height / 2

    P, bad = reject_outliers(G.cam_to_ue(world), 4.0, 7.0)
    uv, _ = reject_outliers(uv, 4.0, 0.015 * max(width, height))
    n_spikes = int(bad.sum())
    P, uv, vis = resample(P, t, grid), resample(uv, t, grid), resample(vis, t, grid)
    valid = ok[np.abs(grid[:, None] - t[None]).argmin(1)] if len(grid) * len(t) < 5e7 else \
        ok[np.clip(np.round(np.interp(grid, t, np.arange(len(t)))).astype(int), 0, len(t) - 1)]
    before = P.copy()
    if any(r.get("face") for r in raw):
        P = fix_head(P, vis, [r.get("face") for r in raw], t, grid, fps)

    P = smooth_adaptive(P, fps, 2.5 / smooth, 8.0 / smooth, 15, 90)
    shape = G.BodyShape(P[valid] if valid.sum() > 4 else P, vis[valid] if valid.sum() > 4 else vis)
    Q = shape.apply(P)
    Q -= ((Q[:, G.L_HIP] + Q[:, G.R_HIP]) / 2)[:, None]
    bias = knee_bias(Q, vis) if straighten else np.zeros(2)
    Q = straighten_legs(Q, bias, shape)
    root = _root_track(Q, uv, vis, fps, f, cx, cy)

    angle = estimate_lean(Q, vis) if lean == "auto" else np.radians(float(lean))
    Q = G.pitch_about_y(Q, -angle)
    scale = performer_height / shape.height if performer_height else 1.0
    R = G.cam_to_ue(root)

    legs_seen = np.median(vis[:, [27, 28, 31, 32]].mean(1)) > 0.4
    G0 = Q + R[:, None]
    g = ground_level(G0, fps, still=not legs_seen)
    G0[..., 2] -= g[:, None]
    contacts = {}
    if legs_seen:
        locked, contacts = lock_feet(G0, shape, fps, vis)
    else:
        locked = G0
    final = locked if foot_lock else G0

    hands, hconf = {}, {}
    for side, wr in (("left", G.L_WR), ("right", G.R_WR)):
        H = np.array([r[side][0] if r.get(side) else np.zeros((21, 3)) for r in raw])
        c = np.array([r[side][1] if r.get(side) else 0.0 for r in raw])
        h, hc = _clean_hand(H, c, t, grid, fps, shape.forearm)
        hands[side] = G.pitch_about_y(h, -angle) + final[:, [wr]]
        hconf[side] = hc * (np.clip(vis[:, wr], 0, 1) > 0.2)

    out = np.concatenate([final, hands["left"], hands["right"]], 1) * scale
    first = int(np.argmax(valid))
    hip = (out[first, G.L_HIP] + out[first, G.R_HIP]) / 2
    out[..., :2] -= hip[:2]
    conf = np.concatenate([np.clip(vis, 0.01, 1) * np.where(valid, 1, 0.5)[:, None],
                           np.repeat(hconf["left"][:, None], 21, 1), np.repeat(hconf["right"][:, None], 21, 1)], 1)
    frames = [body_frame(i / fps, valid[i], out[i], conf[i]) for i in range(len(grid))]

    def cv(X, a, b):
        d = np.linalg.norm(X[valid][:, a] - X[valid][:, b], axis=-1)
        return float(d.std() / max(d.mean(), 1e-6) * 100)
    bones = [b for pair in G.LIMBS[:4] for b in pair]
    stats = {
        "frames": len(grid), "valid_ratio": round(float(valid.mean()), 3), "spikes_removed": n_spikes,
        "lean_deg": round(float(np.degrees(angle)), 1), "knee_bias_deg": [round(float(b), 1) for b in bias],
        "height_cm": round(shape.height * scale, 1),
        "bone_cv_raw_pct": round(np.mean([cv(before, *b) for b in bones]), 2),
        "bone_cv_pct": round(np.mean([cv(out, *b) for b in bones]), 3),
        "foot_slide_before_cm_s": round(sliding(G0, contacts, fps), 2),
        "foot_slide_after_cm_s": round(sliding(final, contacts, fps), 2),
        "hand_ratio": [round(float((hconf[s] > 0).mean()), 2) for s in ("left", "right")],
    }
    return frames, stats


assert (LH, RH) == (33, 54)
