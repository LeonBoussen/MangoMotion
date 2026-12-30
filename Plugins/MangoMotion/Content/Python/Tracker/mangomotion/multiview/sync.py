# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Coarse clock offsets between cameras, from motion that looks the same from every side and from sound."""
import subprocess

import numpy as np

from ..filters import interpolate_gaps

RATE = 60.0
PAIRS = [(15, 16), (15, 23), (16, 24), (15, 24), (16, 23), (15, 11), (16, 12), (27, 28), (27, 23), (28, 24), (25, 26),
         (27, 24), (28, 23), (13, 23), (14, 24), (15, 0), (16, 0)]
HEIGHTS = [13, 14, 15, 16, 25, 26, 27, 28]


def descriptor(track, rate=RATE):
    """Pose numbers that do not depend on the viewing direction, band-passed. Returns (signal (n,C), seen (n,))."""
    n = max(int((track.t[-1] - track.t[0]) * rate) + 1, 2)
    grid = track.t[0] + np.arange(n) / rate
    if track.world is None or track.world_ok.sum() < 5:
        return np.zeros((n, 1)), np.zeros(n, bool)
    W = interpolate_gaps(track.world, track.world_ok, track.t)
    root = (W[:, 23] + W[:, 24]) / 2
    x = [np.linalg.norm(W[:, a] - W[:, b], axis=1) for a, b in PAIRS]
    x += [W[:, a, 1] - root[:, 1] for a in HEIGHTS]
    x = np.stack(x, 1)
    x = np.stack([np.interp(grid, track.t, c) for c in x.T], 1)
    ok = np.interp(grid, track.t, track.world_ok.astype(float)) > 0.6
    from scipy.ndimage import gaussian_filter1d
    x = gaussian_filter1d(x, 0.04 * rate, axis=0, mode="nearest")
    x = x - gaussian_filter1d(x, 0.7 * rate, axis=0, mode="nearest")
    return x * ok[:, None], ok


def correlate(a, oka, b, okb, rate=RATE, min_overlap=2.0):
    """Normalised correlation for every lag. lag = time in a - time in b of the same moment, seconds."""
    n = len(a) + len(b)
    N = 1 << int(np.ceil(np.log2(n)))

    def xc(x, y):  # sum_t x[t + lag] y[t]
        return np.fft.irfft(np.fft.rfft(x, N, axis=0) * np.conj(np.fft.rfft(y, N, axis=0)), N, axis=0)
    ab = xc(a, b).sum(1)
    aa, bb = xc((a ** 2).sum(1), okb.astype(float)), xc(oka.astype(float), (b ** 2).sum(1))
    ov = xc(oka.astype(float), okb.astype(float)) / rate
    need = min(min_overlap, 0.5 * min(oka.sum(), okb.sum()) / rate)
    s = np.where(ov > need, ab / np.sqrt(np.maximum(aa * bb, 1e-9)), 0.0)
    s *= np.clip(ov / max(ov.max(), 1e-6), 0.02, 1) ** 0.3  # repeated movements: recordings mostly overlap
    lag = np.arange(N)
    lag = np.where(lag > N // 2, lag - N, lag)
    o = np.argsort(lag)
    keep = (lag[o] > -len(b)) & (lag[o] < len(a))
    return lag[o][keep] / rate, s[o][keep]


def _peaks(lag, s, k, sep=0.12):
    out, s = [], s.copy()
    for _ in range(k):
        i = int(np.argmax(s))
        if s[i] <= 0:
            break
        d = 0.0
        if 0 < i < len(s) - 1:
            den = s[i - 1] - 2 * s[i] + s[i + 1]
            d = float(np.clip(0.5 * (s[i - 1] - s[i + 1]) / den, -0.5, 0.5)) if den < -1e-12 else 0.0
        out.append((float(lag[i] + d * (lag[1] - lag[0])), float(s[i])))
        s[np.abs(lag - lag[i]) < sep] = -1
    return out


def offset_curve(D, first, i, j):
    """Correlation of camera j with camera i as (offset of j relative to i, score)."""
    lag, s = correlate(*D[i], *D[j])
    return lag + first[i] - first[j], s


def candidates(curves, prior=None, width=None, k=8, sep=0.3):
    """Best offsets for one camera from curves of (offset, score) with possibly different grids: [(offset, score)]."""
    lo, hi = min(c[0][0] for c in curves), max(c[0][-1] for c in curves)
    g = np.arange(lo, hi, 1 / RATE)
    tot = sum(np.interp(g, x, s, left=0, right=0) for x, s in curves) / len(curves)
    if prior is not None:
        inside = np.abs(g - prior) <= width
        tot = np.where(inside, tot, 0)
    pk = _peaks(g, tot, k, sep)
    if prior is not None and (not pk or pk[0][1] < .2):
        pk = [(float(prior), 0.2)] + pk  # hardly any motion to go by: trust the clock
    return pk


def read_audio(path, rate=8000, limit=1800):
    """Mono float samples, or None when there is no sound (or no ffmpeg)."""
    try:
        import imageio_ffmpeg
        r = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-nostdin", "-i", path, "-vn", "-ac", "1",
                            "-ar", str(rate), "-t", str(limit), "-f", "s16le", "-"], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=120)
    except Exception:
        return None
    x = np.frombuffer(r.stdout[:len(r.stdout) // 2 * 2], np.int16).astype(np.float32) / 32768
    return x if len(x) > rate and x.std() > 1e-4 else None


def audio_lag(a, b, rate=8000):
    """Lag (time in a - time in b, seconds) of the same sound, or None when it is not convincing."""
    N = 1 << int(np.ceil(np.log2(len(a) + len(b))))
    A, B = np.fft.rfft(a, N), np.fft.rfft(b, N)
    X = A * np.conj(B)
    f = np.fft.rfftfreq(N, 1 / rate)
    x = np.fft.irfft(X / np.maximum(np.abs(X), 1e-9) * ((f > 150) & (f < 3400)), N)
    x = np.abs(np.concatenate([x[-len(b):], x[:len(a)]]))
    x = np.convolve(x, np.ones(9) / 9, "same")  # about 1 ms: tolerates room reflections
    i = int(np.argmax(x))
    rest = np.concatenate([x[:max(i - rate // 20, 0)], x[i + rate // 20:]])
    return (i - len(b)) / rate if len(rest) and x[i] > 2.0 * rest.max() else None


def audio_lags(paths, rate=8000):
    snd = [read_audio(p, rate) for p in paths]
    out = {}
    for i in range(len(snd)):
        for j in range(i + 1, len(snd)):
            if snd[i] is not None and snd[j] is not None:
                lag = audio_lag(snd[i], snd[j], rate)
                if lag is not None:
                    out[(i, j)] = lag
    return out
