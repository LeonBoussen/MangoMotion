# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Face curves from several cameras: per moment the view that sees the face best, without jumps between views."""
import numpy as np
from scipy.ndimage import gaussian_filter1d

from .. import geometry as G
from ..face import MAX_NEUTRAL, GAZE, apply_neutral, neutral_from
from ..filters import interpolate_gaps, resample, smooth_adaptive
from ..schema import face_frame
from . import sync
from .cams import FLIP

HEAD_TO_UE = np.diag([1.0, -1.0, 1.0])  # head axes: own left -> own right


def rotators(R):
    """Head axes in the solver world (columns forward, own left, up) -> Unreal [pitch, yaw, roll] (T,3)."""
    U = FLIP @ R @ HEAD_TO_UE
    a = np.array([G.rotator_from_matrix(m.T) for m in U])
    return np.degrees(np.unwrap(np.radians(a), axis=0))


def turn_signal(t, R, rate=sync.RATE):
    """How fast a head turns, whatever it is seen from: (signal (n,1), seen (n,)) on a uniform grid."""
    g = t[0] + np.arange(max(int((t[-1] - t[0]) * rate) + 1, 2)) / rate
    M = gaussian_filter1d(resample(R, t, g), .05 * rate, axis=0, mode="nearest")
    v = np.linalg.norm(np.gradient(M, axis=0).reshape(len(g), -1), axis=1) * rate
    v = np.minimum(v, 8) - gaussian_filter1d(np.minimum(v, 8), .8 * rate, mode="nearest")
    return v[:, None], np.ones(len(g), bool)


def face_clock(t, faces, HR, t0, fps, start, unc, heard=None):
    """Session time of the first frame of a close-up camera, from the way the head turns."""
    ok = np.array([f is not None for f in faces])
    guess, width = (start, .06 + 3.5 * (unc or .05)) if start is not None else (None, None)
    if heard is not None and (guess is None or abs(heard - guess) < width + .1):
        guess, width = heard, .1
    if ok.sum() < 30 or len(HR) < 30:
        return guess if guess is not None else 0.0
    R = np.array([G.rotator_matrix(f["head"]).T if f is not None else np.eye(3) for f in faces])
    R = interpolate_gaps(R, ok, t)
    a, b = turn_signal(t0 + np.arange(len(HR)) / fps, HR), turn_signal(t, R)
    lag, s = sync.correlate(*a, *b)
    pk = sync.candidates([(lag + t0 - t[0], s)], guess, width, 1)
    if guess is not None and (not pk or pk[0][1] < .35):
        return float(guess)
    return float(pk[0][0]) if pk else 0.0


def pick(score, bonus=1.3, hold=8):
    """Index of the view per frame: a new view must stay clearly better for `hold` frames."""
    cur = int(score[:, :].sum(1).argmax()) if not (score[:, 0] > 0).any() else int(score[:, 0].argmax())
    out, wait = np.zeros(score.shape[1], int), 0
    for i in range(score.shape[1]):
        b = int(score[:, i].argmax())
        if b != cur and score[b, i] > bonus * score[cur, i]:
            wait += 1
            if wait >= hold or score[cur, i] <= 0:
                cur, wait = b, 0
        else:
            wait = 0
        out[i] = cur
    return out


def merge(sources, t0, n, fps, head, neutral="auto", gain=1.0, smooth=1.0):
    """sources: list of {"t": session times, "faces": list, "front": (len,) 0..1}. head: (n,3) or None.
    Returns (frames, share of frames per source) or raises RuntimeError."""
    grid = t0 + np.arange(n) / fps
    W, Q, H = [], [], []
    for s in sources:
        t, ok = np.asarray(s["t"]), np.array([f is not None for f in s["faces"]])
        if ok.sum() < 3:
            W.append(np.zeros((n, 52))), Q.append(np.zeros(n)), H.append(np.zeros((n, 3)))
            continue
        w = interpolate_gaps(np.array([f["w"] if f else np.zeros(52) for f in s["faces"]]), ok, t)
        h = np.array([f["head"] if f else np.zeros(3) for f in s["faces"]])
        h[ok] = np.degrees(np.unwrap(np.radians(h[ok]), axis=0))
        H.append(resample(interpolate_gaps(h, ok, t), t, grid))
        q = np.array([min(f["box"][2] / 110, 1.5) * (.6 + min(f.get("sharp", 20) / 40, .8)) if f else 0
                      for f in s["faces"]]) * np.clip(s["front"], .05, 1) * s.get("weight", 1.0)
        k = t[ok]
        i = np.clip(np.searchsorted(k, grid), 1, len(k) - 1)
        seen = np.minimum(np.abs(grid - k[i - 1]), np.abs(k[i] - grid)) < .12
        W.append(resample(w, t, grid))
        Q.append(gaussian_filter1d(np.interp(grid, t, q), .15 * fps, mode="nearest") * seen)
    W, Q = np.array(W), np.array(Q)
    if not (Q > 0).any():
        raise RuntimeError("No face was detected in any of the cameras")
    use = pick(Q)
    valid = Q[use, np.arange(n)] > 0
    out, total = np.zeros((n, 52)), np.zeros(n)
    hd = np.zeros((n, 3))
    everyone = np.array([neutral_from(w[q > 0]) if (q > 0).sum() > 45 else np.full(52, np.nan) for w, q in zip(W, Q)])
    for k in range(len(W)):
        m = (use == k) & valid
        if not m.any():
            continue
        if neutral == "auto":  # each view has its own resting offsets; subtracting them hides the switch
            z = everyone[k] if np.isfinite(everyone[k]).all() else neutral_from(W[k][Q[k] > 0])
        elif neutral == "none":
            z = np.zeros(52)
        else:
            near = np.abs(np.arange(n) / fps - float(neutral)) <= .2
            z = np.minimum(np.median(W[k][near], 0) if near.any() else W[k][0], .8 if neutral != "auto" else MAX_NEUTRAL)
            z[GAZE] = 0
        fade = gaussian_filter1d(m.astype(float), .08 * fps, mode="nearest") * (Q[k] > 0)
        out += apply_neutral(W[k], z, gain) * fade[:, None]
        hd += H[k] * fade[:, None]
        total += fade
    good = total > 1e-3
    out[good] /= total[good, None]
    hd[good] /= total[good, None]
    out = interpolate_gaps(out, good & valid)
    out = np.clip(smooth_adaptive(out, fps, 3.5 / smooth, 13.0 / smooth, .3, 1.5), 0, 1)
    if head is None:
        head = smooth_adaptive(interpolate_gaps(hd, good & valid)[:, None], fps, 2.0 / smooth, 7.0 / smooth, 8, 60)[:, 0]
    head = (head + 180) % 360 - 180
    frames = [face_frame(i / fps, valid[i], out[i], head[i]) for i in range(n)]
    return frames, [float(((use == k) & valid).mean()) for k in range(len(W))]
