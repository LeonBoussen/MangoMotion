# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Offline clean-up and neutral calibration of face curves."""
import numpy as np

from .filters import interpolate_gaps, reject_outliers, resample, smooth_adaptive
from .schema import CURVES, face_frame

GAZE = np.array([n.startswith("eyeLook") for n in CURVES])
MAX_NEUTRAL = 0.35


def neutral_from(W):
    """Resting value per curve: the 10th percentile of the take, capped; gaze is never calibrated."""
    n = np.minimum(np.percentile(W, 10, axis=0), MAX_NEUTRAL)
    n[GAZE] = 0
    return n


def apply_neutral(W, neutral, gain=1.0):
    return np.clip((W - neutral) / (1 - neutral) * np.where(GAZE, 1.0, gain), 0, 1)


def clean_face(raw, fps, neutral="auto", gain=1.0, smooth=1.0, t0=None):
    """raw: list of {"t", "face": dict|None}. neutral: auto | none | seconds of a relaxed moment."""
    t = np.array([r["t"] for r in raw], float)
    t = t - (t[0] if t0 is None else t0)
    ok = np.array([r["face"] is not None for r in raw])
    if not ok.any():
        raise RuntimeError("No face was detected in this video")
    W = interpolate_gaps(np.array([r["face"]["w"] if r["face"] else np.zeros(52) for r in raw]), ok, t)
    head = np.array([r["face"]["head"] if r["face"] else np.zeros(3) for r in raw])
    head[ok] = np.degrees(np.unwrap(np.radians(head[ok]), axis=0))
    head = interpolate_gaps(head, ok, t)
    step = float(np.median(np.diff(t))) if len(t) > 1 else 1 / fps
    grid = np.arange(max(1, int(round((t[-1] + step) * fps)))) / fps
    head = reject_outliers(head[:, None], 4.0, 5.0)[0][:, 0]
    W, head = resample(W, t, grid), resample(head, t, grid)
    valid = ok[np.clip(np.round(np.interp(grid, t, np.arange(len(t)))).astype(int), 0, len(t) - 1)]
    # blinks last 3-5 frames, so moving curves keep nearly the full bandwidth
    W = smooth_adaptive(W, fps, 3.5 / smooth, 13.0 / smooth, 0.3, 1.5)
    head = smooth_adaptive(head[:, None], fps, 2.0 / smooth, 7.0 / smooth, 8, 60)[:, 0]
    if neutral == "auto":
        n = neutral_from(W[valid])
    elif neutral == "none":
        n = np.zeros(52)
    else:
        k = np.abs(grid - float(neutral)) <= 0.2
        n = np.minimum(np.median(W[k] if k.any() else W[:1], axis=0), 0.8)
        n[GAZE] = 0
    W = apply_neutral(W, n, gain)
    head = (head + 180) % 360 - 180
    frames = [face_frame(i / fps, valid[i], W[i], head[i]) for i in range(len(grid))]
    return frames, {"frames": len(grid), "valid_ratio": round(float(valid.mean()), 3)}
