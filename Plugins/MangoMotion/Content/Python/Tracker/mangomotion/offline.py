# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Video file -> take files."""
import os
import time
from concurrent.futures import ThreadPoolExecutor

import cv2

from . import detect, geometry as G, rtmw3d
from .body import clean_body
from .events import emit, status
from .face import clean_face
from .schema import make_take, write_take


class VideoReader:
    """Iterates (t, rgb) with real presentation times, so variable frame rate stays in sync."""

    def __init__(self, path, start=None, end=None, max_fps=None):
        if not os.path.isfile(path):
            raise FileNotFoundError(f"Video not found: {path}")
        self.cap = cv2.VideoCapture(path)
        if not self.cap.isOpened():
            raise RuntimeError(f"Cannot open video: {path}")
        self.fps = self.cap.get(cv2.CAP_PROP_FPS)
        if not 1 <= self.fps <= 480:
            self.fps = 30.0
        self.count = int(max(self.cap.get(cv2.CAP_PROP_FRAME_COUNT), 0))
        self.start, self.end = max(start or 0.0, 0.0), end
        self.min_step = 1 / max_fps if max_fps else 0.0
        self.indices, self.decoded = [], 0  # frame numbers handed out, frames seen
        self.first = self._decode()
        if self.first is None:
            raise RuntimeError(f"No readable frames in {path}")
        self.height, self.width = self.first[1].shape[:2]
        dur = self.count / self.fps if self.count else 0
        self.duration = max((min(self.end, dur) if self.end and dur else self.end or dur) - self.start, 0)

    def _decode(self):
        ok, bgr = self.cap.read()
        return (max(self.cap.get(cv2.CAP_PROP_POS_MSEC), 0) / 1000, bgr) if ok else None

    def __iter__(self):
        item, prev, kept, i = self.first, -1.0, -1e9, 0
        while item is not None:
            t, bgr = item
            self.decoded = i + 1
            if t <= prev:  # broken or missing timestamps
                t = prev + 1 / self.fps if i else 0.0
            prev = t
            if self.end is not None and t >= self.end:
                break
            if t >= self.start - 1e-6 and t - kept >= self.min_step * 0.75:
                kept = t
                self.indices.append(i)
                yield t, cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            i += 1
            item = self._decode()
        self.cap.release()


def load_backend(name):
    """The optional RTMW3D model, or None (with a status message) when it cannot be used here."""
    if name != "rtmw3d":
        return None
    try:
        from .rtmw3d import Rtmw3d
        rt = Rtmw3d()
        if not rt.gpu:
            status("RTMW3D runs on the CPU (no CUDA): slow")
        return rt
    except Exception as e:
        status(f"RTMW3D is not available, using MediaPipe only ({type(e).__name__}: {str(e)[:200]})")
        return None


class Detectors:
    """Pose, both hands and face, each on its own thread; the models release the GIL."""

    def __init__(self, body, face, fov, model="heavy", hands=True, backend="mediapipe"):
        self.pose = detect.Pose(model) if body else None
        self.hands = {s: detect.Hand(s) for s in ("left", "right")} if body and hands else {}
        self.face = detect.Face(fov) if face else None
        self.fov = fov
        self.rt = load_backend(backend) if body else None
        self.p = ThreadPoolExecutor(1)
        self.h = {s: ThreadPoolExecutor(1) for s in self.hands}
        self.f = ThreadPoolExecutor(1)

    def _pose(self, t, rgb):
        h, w = rgb.shape[:2]
        pose = self.pose(rgb, t) if self.pose else None
        fut, hint = {}, None
        if pose:
            f = G.focal_px(w, h, self.fov)
            if self.rt:
                tz = detect.root_of(pose, f, w, h)[2]
                pose = rtmw3d.refine(pose, self.rt(rgb, pose["uv"]), tz, f, w / 2, h / 2)
            pose["root"] = detect.root_of(pose, f, w, h)
            ppm = pose["px_per_m"] = f / pose["root"][2]
            hint = detect.head_hint(pose, ppm)
            fut = {s: self.h[s].submit(d, rgb, pose, ppm) for s, d in self.hands.items()}
        if self.face:
            fut["face"] = self.f.submit(self.face, rgb, hint)
        return pose, fut

    def submit(self, t, rgb):
        return self.p.submit(self._pose, t, rgb)

    @staticmethod
    def result(t, job):
        pose, fut = job.result()
        out = {"t": t, "pose": pose, "left": None, "right": None, "face": None}
        out.update({k: v.result() for k, v in fut.items()})
        return out

    def close(self):
        for e in [self.p, self.f, *self.h.values()]:
            e.shutdown(wait=True, cancel_futures=True)
        for d in [self.pose, self.face, *self.hands.values()]:
            if d:
                d.close()


def track(reader, det, on_progress=None):
    """Raw detections for every frame, pipelined over a few frames."""
    raw, jobs = [], []
    it = iter(reader)

    def drain(n):
        while len(jobs) > n:
            raw.append(det.result(*jobs.pop(0)))
    for t, rgb in it:
        jobs.append((t, det.submit(t, rgb)))
        drain(6)
        if on_progress and reader.duration:
            on_progress(min((t - reader.start) / reader.duration, 1.0))
    drain(0)
    return raw


def write_results(raw, mode, out_dir, name, fps, source, width, height, opts):
    """raw is one list, or {"body": list, "face": list} when they were captured on separate clocks."""
    files, stats, errors = [], {}, []
    raw = raw if isinstance(raw, dict) else {"body": raw, "face": raw}
    t0 = min(raw[k][0]["t"] for k in ("body", "face") if raw[k] and mode in (k, "both"))
    jobs = []
    if mode in ("body", "both"):
        jobs.append(("body", lambda: clean_body(raw["body"], fps, width, height, t0=t0, fov=opts.fov, lean=opts.lean,
                                                performer_height=opts.height, foot_lock=not opts.no_foot_lock,
                                                smooth=opts.smooth,
                                                straighten=not opts.no_straighten)))
    if mode in ("face", "both"):
        jobs.append(("face", lambda: clean_face(raw["face"], fps, t0=t0, neutral=opts.neutral, gain=opts.face_gain,
                                                smooth=opts.smooth)))
    for kind, run in jobs:
        try:
            frames, st = run()
        except RuntimeError as e:
            if len(jobs) == 1:
                raise
            errors.append(str(e))
            status(f"{kind}: {e}")
            continue
        stats[kind] = st
        files.append(write_take(os.path.join(out_dir, f"{name}_{kind}.vmtake.json"),
                                make_take(kind, fps, frames, source)))
    if not files:
        raise RuntimeError("; ".join(errors))
    return [os.path.abspath(f) for f in files], stats


def run_offline(a):
    reader = VideoReader(a.input, a.start, a.end, max_fps=max(a.fps, 30) * 1.05)
    name = a.name or os.path.splitext(os.path.basename(a.input))[0]
    status(f"Tracking {os.path.basename(a.input)} ({reader.width}x{reader.height}, {reader.fps:.2f} fps)")
    # the face model also corrects the tilt of the head, so it runs for body takes too
    det = Detectors(a.mode != "face", True, a.fov, a.model, not a.no_hands, a.backend)
    last = [0.0]

    def progress(v):
        if v - last[0] >= 0.01:
            last[0] = v
            emit("progress", value=round(v * 0.95, 3))
    t0 = time.perf_counter()
    try:
        raw = track(reader, det, progress)
    finally:
        det.close()
    if not raw:
        raise RuntimeError("No frames in the requested time range")
    rate = len(raw) / (time.perf_counter() - t0)
    status(f"Tracked {len(raw)} frames at {rate:.1f} fps, cleaning up")
    source = {"type": "video", "path": os.path.abspath(a.input).replace("\\", "/"), "width": reader.width,
              "height": reader.height, "start": round(raw[0]["t"], 4)}
    files, stats = write_results(raw, a.mode, a.out_dir, name, a.fps, source, reader.width, reader.height, a)
    for k, s in stats.items():
        emit("status", message=f"{k} statistics", stats=s)
    emit("progress", value=1.0)
    emit("done", files=files)
    return files
