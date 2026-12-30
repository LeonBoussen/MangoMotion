# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Turns what a browser or USB recorder wrote into a file every reader understands, and finds out when it began.

MediaRecorder files have no duration, no index and a variable frame rate. `remux` copies the compressed pictures (no
quality loss) into a normal file that starts at 0. `match_start` finds the moment the first picture was taken: the phone
page sends tiny thumbnails with the exact capture time of the frame they show, and each one is looked up in the file."""
import os

import numpy as np

USUAL_DELAY = 0.05  # s from the start command to the first frame, when nothing better is known
FP = 48  # fingerprint side in pixels


class MediaError(RuntimeError):
    pass


def remux(src, stem):
    """Copy the video track of src to stem + .mp4 or .webm. Returns (path, frame times in s from the first frame, note)."""
    import av
    times, note, dst = [], None, None
    try:
        inp = av.open(src, options={"probesize": "20000000"})
    except (av.FFmpegError, OSError) as e:
        raise MediaError("the video data cannot be read") from e
    with inp:
        if not inp.streams.video:
            raise MediaError("there is no picture in the video data")
        ist = inp.streams.video[0]
        web = ist.codec_context.name in ("vp8", "vp9", "av1", "libdav1d", "libvpx", "libvpx-vp9")
        dst = stem + (".webm" if web else ".mp4")
        with av.open(dst, "w", options={} if web else {"movflags": "+faststart"}) as out:
            ost = out.add_stream_from_template(ist)
            base = last = None
            try:
                for pk in inp.demux(ist):
                    if pk.pts is None or pk.size == 0:
                        continue
                    if base is None:
                        if not pk.is_keyframe:
                            continue
                        base = pk.pts
                    dts = (pk.pts if pk.dts is None else pk.dts) - base
                    pts = pk.pts - base
                    if last is not None and dts <= last:  # two frames in the same millisecond
                        dts = last + 1
                        pts = max(pts, dts)
                    last = dts
                    times.append(float(pts * pk.time_base))
                    pk.pts, pk.dts, pk.stream = pts, dts, ost
                    out.mux(pk)
            except av.FFmpegError:
                note = "the end of the video is damaged"
    if len(times) < 2:
        if os.path.exists(dst):
            os.remove(dst)
        raise MediaError("the video has no usable frames")
    return dst, np.sort(np.array(times)) - min(times), note


def probe(path, expected):
    """(width, height, frames) as OpenCV sees the file, upright. The frame count is checked by reading if in doubt."""
    import cv2
    cap = cv2.VideoCapture(path)
    try:
        ok, im = cap.read()
        if not ok:
            raise MediaError("OpenCV cannot decode the video")
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if n != expected:
            n = 1
            while cap.grab():
                n += 1
        return im.shape[1], im.shape[0], n
    finally:
        cap.release()


def fingerprint(bgr):
    import cv2
    return cv2.cvtColor(cv2.resize(bgr, (FP, FP), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)


def file_fingerprints(path, times, until):
    import cv2
    cap, out = cv2.VideoCapture(path), []
    try:
        while len(out) < len(times) and times[len(out)] <= until:
            ok, im = cap.read()
            if not ok:
                break
            out.append(fingerprint(im).ravel())
    finally:
        cap.release()
    return np.array(out, np.float32).reshape(-1, FP * FP)


def _norm(a):
    a = np.asarray(a, np.float32)
    a = a - a.mean(1, keepdims=True)
    return a / np.maximum(a.std(1, keepdims=True), 1.0)


def match_start(shots, taken, frames, times, began, lo=-0.3, hi=1.5):
    """When was frame 0 taken, on the clock of `taken`?

    shots: (k, FP*FP) thumbnails with capture times `taken` (s); frames/times: the file. `began`: when the recorder was
    told to start; the first frame must lie in began+lo .. began+hi. Every candidate is tested against the best one with
    a paired comparison over all thumbnails; what cannot be rejected is the uncertainty.
    Returns (start, uncertainty, ok). ok is False when the picture did not change enough to tell."""
    shots, frames = _norm(shots), _norm(frames)
    taken, times = np.asarray(taken, float), np.asarray(times, float)[:len(frames)]
    step = float(np.median(np.diff(times)))
    grid = began + np.arange(lo, hi, step / 4)
    D = 2 - 2 * (shots @ frames.T) / shots.shape[1]
    want = taken[:, None] - grid[None]                       # file time of each thumbnail for each candidate
    j = np.clip(np.searchsorted(times, want), 1, len(times) - 1)
    j -= want - times[j - 1] < times[j] - want
    inside = (want > times[0] - step) & (want < times[-1] + step)
    use = inside.mean(1) > 0.999                             # the same thumbnails for every candidate: a fair test
    if use.sum() < 6:
        return began + USUAL_DELAY, 0.3, False
    D, j = np.take_along_axis(D, j, 1)[use], j[use]
    b = int(D.mean(0).argmin())
    diff = D - D[:, b:b + 1]
    t = diff.mean(0) / np.maximum(diff.std(0) / np.sqrt(len(diff)), 1e-6)
    alive = grid[t < 3.0]
    if np.ptp(alive) > 2.1 * step:
        best = alive[np.abs(alive - began - USUAL_DELAY).argmin()]
        return float(best), float(np.clip(np.abs(alive - best).max(), 0.05, 0.3)), False
    r = taken[use] - times[j[:, b]]                          # exact per thumbnail; the middle one ignores stragglers
    r = r[np.abs(r - np.median(r)) < step]
    return float(np.median(r)), float(np.median(np.abs(r - np.median(r))) * 1.5 + 0.001), True
