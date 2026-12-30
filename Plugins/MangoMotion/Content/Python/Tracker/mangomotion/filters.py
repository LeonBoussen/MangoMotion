# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Causal (live) and zero-phase (offline) filters. Time axis is always axis 0."""
import math

import numpy as np
from scipy.ndimage import gaussian_filter1d, median_filter
from scipy.signal import butter, sosfiltfilt


class OneEuro:
    """One Euro filter over an array of any shape. `beta` is per unit of speed of the input."""

    def __init__(self, min_cutoff=1.0, beta=0.01, d_cutoff=1.0):
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self.reset()

    def reset(self):
        self.x = self.dx = self.t = None

    @staticmethod
    def _alpha(cutoff, dt):
        r = 2 * math.pi * cutoff * dt
        return r / (r + 1)

    def __call__(self, x, t):
        x = np.asarray(x, float)
        if self.x is None or t - self.t > 0.5:
            self.x, self.dx, self.t = x.copy(), np.zeros_like(x), t
            return x.copy()
        dt = max(t - self.t, 1e-3)
        dx = (x - self.x) / dt
        self.dx = self.dx + self._alpha(self.d_cutoff, dt) * (dx - self.dx)
        # one cutoff per point (last axis = xyz) so a joint is not smoothed differently per axis
        speed = np.linalg.norm(self.dx, axis=-1, keepdims=True) if x.ndim > 1 else np.abs(self.dx)
        a = self._alpha(self.min_cutoff + self.beta * speed, dt)
        self.x = self.x + a * (x - self.x)
        self.t = t
        return self.x.copy()


def interpolate_gaps(x, ok, t=None):
    """Linear interpolation of rows where ok is False; the ends are held. All False -> zeros."""
    x = np.asarray(x, float)
    ok = np.asarray(ok, bool)
    t = np.arange(len(x), dtype=float) if t is None else np.asarray(t, float)
    flat = x.reshape(len(x), -1).copy()
    if not ok.any():
        return np.zeros_like(x)
    if not ok.all():
        for k in range(flat.shape[1]):
            flat[~ok, k] = np.interp(t[~ok], t[ok], flat[ok, k])
    return flat.reshape(x.shape)


def resample(x, t, grid):
    x = np.asarray(x, float)
    flat = x.reshape(len(x), -1)
    out = np.stack([np.interp(grid, t, flat[:, k]) for k in range(flat.shape[1])], 1)
    return out.reshape((len(grid),) + x.shape[1:])


def reject_outliers(x, k=4.0, floor=1.0, win=5):
    """Hampel filter on points (T,N,D): isolated spikes are replaced by the local median.

    A spike has to exceed `floor` (units of x) and k * local MAD, so real fast motion, which also moves the
    neighbouring frames and thereby the MAD, is left alone. Returns (cleaned, mask T,N)."""
    x = np.asarray(x, float)
    if len(x) < win:
        return x.copy(), np.zeros(x.shape[:2], bool)
    med = median_filter(x, size=(win,) + (1,) * (x.ndim - 1), mode="nearest")
    dist = np.linalg.norm(x - med, axis=-1)
    mad = median_filter(dist, size=(win, 1), mode="nearest")
    bad = dist > np.maximum(floor, k * 1.4826 * mad)
    out = x.copy()
    out[bad] = med[bad]
    return out, bad


def lowpass(x, fps, cutoff, order=2):
    """Zero-phase Butterworth low pass."""
    x = np.asarray(x, float)
    if cutoff >= fps * 0.48 or len(x) < 4:
        return x.copy()
    sos = butter(order, cutoff, fs=fps, output="sos")
    return sosfiltfilt(sos, x, axis=0, padlen=min(len(x) - 1, int(3 * fps / cutoff) + 3))


def smooth_adaptive(x, fps, slow_hz=2.5, fast_hz=8.0, lo=15.0, hi=90.0):
    """Zero-phase smoothing whose cutoff rises with the speed of each point (units of x per second).

    Still joints get `slow_hz` (no jitter), joints moving faster than `hi` get `fast_hz` (no lost punches)."""
    x = np.asarray(x, float)
    if len(x) < 4:
        return x.copy()
    slow, fast = lowpass(x, fps, slow_hz), lowpass(x, fps, fast_hz)
    v = np.gradient(fast, axis=0) * fps
    speed = np.linalg.norm(v, axis=-1, keepdims=True) if x.ndim > 2 else np.abs(v)
    # widen in time, so that the start and the stop of a motion are not rounded off
    speed = np.maximum(speed, gaussian_filter1d(speed, 0.07 * fps, axis=0, mode="nearest"))
    w = np.clip((speed - lo) / (hi - lo), 0, 1)
    w = gaussian_filter1d(w * w * (3 - 2 * w), max(0.03 * fps, 0.5), axis=0, mode="nearest")
    return slow + w * (fast - slow)
