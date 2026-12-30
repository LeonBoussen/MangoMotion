# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Webcam (or a video file played in real time) -> UDP, with optional recording.

Threads: capture keeps only the newest frame; pose runs in the main loop and sends at once; hands and face run
beside it on the newest frame they can get. The hands in a datagram are therefore about one frame older than the
body, in exchange for the lowest possible latency."""
import os
import queue
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

from . import detect, geometry as G, rtmw3d
from .body import HAND_FOREARM, HEELTOE, estimate_lean, knee_bias, straighten_legs, support_height
from .events import emit, status
from .face import GAZE, MAX_NEUTRAL, apply_neutral
from .filters import OneEuro
from .schema import UdpSender, body_frame, face_frame


class Capture:
    """Own thread; `get` hands out only frames that are newer than the last one seen."""

    def __init__(self, source, loop=False, opener=None):
        self.source, self.loop = str(source), loop
        self.is_camera = self.source.isdigit()
        if not self.is_camera and not os.path.isfile(self.source):
            raise FileNotFoundError(f"Video not found: {self.source}")
        self._open = opener or self._default_open
        self.cv = threading.Condition()
        self.frame, self.n, self.t = None, 0, 0.0
        self.ended, self.stop, self.error = False, False, None
        self.t0 = time.perf_counter()
        self.th = threading.Thread(target=self._run, daemon=True)
        self.th.start()

    def _default_open(self):
        if not self.is_camera:
            return cv2.VideoCapture(self.source)
        cap = cv2.VideoCapture(int(self.source), cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY)
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        cap.set(cv2.CAP_PROP_FPS, 30)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return cap

    def _run(self):
        try:
            self._loop()
        except Exception as e:
            self.error = str(e)
        with self.cv:
            self.ended = True
            self.cv.notify_all()

    def _loop(self):
        ever, failures = False, 0
        while not self.stop:
            cap = self._open()
            start, base = time.perf_counter(), None
            fps = cap.get(cv2.CAP_PROP_FPS) if cap.isOpened() else 0
            k = 0
            while cap.isOpened() and not self.stop:
                ok, bgr = cap.read()
                if not ok or bgr is None:
                    break
                if not self.is_camera:  # play the file at its own speed
                    ms = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
                    due = ms if ms > 0 or k == 0 else k / (fps if 1 < fps < 480 else 30)
                    base = due if base is None else base
                    wait = start + due - base - time.perf_counter()
                    if wait > 0:
                        time.sleep(wait)
                k += 1
                if failures and self.is_camera:
                    status("Camera is back")
                ever, failures = True, 0
                with self.cv:
                    self.frame, self.t = bgr, time.perf_counter() - self.t0
                    self.n += 1
                    self.cv.notify_all()
            cap.release()
            if self.stop:
                return
            if not self.is_camera:
                if not ever:
                    raise RuntimeError(f"Cannot read video: {self.source}")
                if not self.loop:
                    return
                continue
            failures += 1
            if not ever and failures >= 3:
                raise RuntimeError(f"Cannot open camera {self.source} (in use, disconnected or blocked by Windows "
                                   "privacy settings)")
            if failures == 1:
                status("Camera lost, reconnecting" if ever else "Camera does not answer, trying again")
            time.sleep(1.0)

    def get(self, last_n, timeout=0.2):
        """(n, t, bgr) newer than last_n, or None."""
        with self.cv:
            self.cv.wait_for(lambda: self.n > last_n or self.ended, timeout)
            return (self.n, self.t, self.frame) if self.n > last_n else None

    def close(self):
        self.stop = True
        self.th.join(timeout=3)


class LiveBody:
    """Causal version of body.clean_body."""

    def __init__(self, width, height, fov=60.0, performer_height=None, lean="auto", foot_lock=True, smooth=1.0,
                 straighten=True):
        self.f, self.cx, self.cy = G.focal_px(width, height, fov), width / 2, height / 2
        self.performer_height, self.fixed_lean, self.foot_lock = performer_height, lean, foot_lock
        self.straighten = straighten
        self.fp = OneEuro(1.6 / smooth, 0.05 / smooth)        # cm, cm/s
        self.fxy = OneEuro(1.5 / smooth, 0.03 / smooth)
        self.fz = OneEuro(0.6 / smooth, 0.008 / smooth)
        self.buf, self.seen, self.shape = deque(maxlen=300), 0, None
        self.lean, self.bias = 0.0 if lean == "auto" else np.radians(float(lean)), np.zeros(2)
        self.sup, self.ground = deque(), None
        self.anchor = {"left": None, "right": None}
        self.prev, self.offset, self.origin = {}, np.zeros(3), None
        self.t = None
        self.hands = {s: {"f": OneEuro(2.0 / smooth, 0.06 / smooth), "len": None, "t": -9.0, "H": None, "c": 0.0}
                      for s in ("left", "right")}
        self.last = None

    def _learn(self, P, vis):
        self.buf.append((P, vis))
        self.seen += 1
        n = self.seen
        if self.shape is not None and not (n <= 900 and n % (10 if n < 100 else 60) == 0):
            return
        B, V = (np.array([b[i] for b in self.buf]) for i in (0, 1))
        new, old = G.BodyShape(B, V), self.shape
        if old is not None:  # ease in, so that a better estimate does not make the skeleton jump
            for key in ("hip", "shoulder", "torso", "neck", "head"):
                setattr(new, key, 0.5 * getattr(old, key) + 0.5 * getattr(new, key))
            new.limb = {k: 0.5 * old.limb[k] + 0.5 * v for k, v in new.limb.items()}
            new.foot = {k: 0.5 * old.foot[k] + 0.5 * v for k, v in new.foot.items()}
        self.shape = new
        if n >= 30:
            Q = new.apply(B)
            if self.straighten:
                self.bias += 0.5 * (knee_bias(Q, V) - self.bias)
                Q = straighten_legs(Q, self.bias, new)
            if self.fixed_lean == "auto":
                self.lean += 0.5 * (estimate_lean(Q, V) - self.lean)

    def hand(self, side, result, t):
        """Feed a detection: (points relative to the wrist in camera metres, confidence, uv)."""
        if result is None or self.shape is None:
            return
        h = self.hands[side]
        H = G.cam_to_ue(result[0])
        ln = G.hand_lengths(H[None])
        ln *= np.clip(HAND_FOREARM * self.shape.forearm / max(ln[8:12].sum(), 1e-3), 0.6, 1.6)
        h["len"] = ln if h["len"] is None else h["len"] + 0.05 * (ln - h["len"])
        h["H"], h["t"], h["c"] = h["f"](H, t), t, result[1]

    def __call__(self, pose, t):
        """Returns (valid, positions (75,3), confidence (75,))."""
        if pose is None:
            if self.last is None:
                return False, np.zeros((75, 3)), np.zeros(75)
            return False, self.last[0], self.last[1] * 0.5
        dt = np.clip(t - self.t, 1e-3, 0.2) if self.t is not None else 1 / 30
        if self.t is not None and t - self.t > 1.0:
            self.anchor, self.prev = {"left": None, "right": None}, {}
        self.t = t
        vis = pose["vis"]
        raw = self.fp(G.cam_to_ue(pose["world"]), t)
        self._learn(raw, vis)
        Q = self.shape.apply(raw[None])
        Q -= ((Q[:, G.L_HIP] + Q[:, G.R_HIP]) / 2)[:, None]
        Q = straighten_legs(Q, self.bias, self.shape)[0]
        world = np.stack([-Q[:, 1], -Q[:, 2], -Q[:, 0]], -1) / 100
        w = np.clip(vis, 0.02, 1) * detect.ROOT_WEIGHT
        T = G.solve_translation(world, pose["uv"], w, self.f, self.cx, self.cy)
        z = self.fz(np.array([T[2] * 100]), t)[0] / 100
        zz, ww = world[:, 2] + z, w * detect.ROOT_WEIGHT
        x = (ww * ((pose["uv"][:, 0] - self.cx) * zz / self.f - world[:, 0])).sum() / ww.sum()
        y = (ww * ((pose["uv"][:, 1] - self.cy) * zz / self.f - world[:, 1])).sum() / ww.sum()
        x, y = self.fxy(np.array([[x * 100, y * 100]]), t)[0] / 100
        P = G.pitch_about_y(Q, -self.lean) + G.cam_to_ue(np.array([x, y, z]))

        # ground: lowest support of the last 0.6 s, long enough to keep ordinary jumps
        m = float(support_height(P[None])[0])
        self.sup.append((t, m))
        while self.sup[0][0] < t - 0.6:
            self.sup.popleft()
        low = min(v for _, v in self.sup)
        k = 1 - np.exp(-dt / (0.08 if low < (self.ground if self.ground is not None else low) else 0.15))
        self.ground = low if self.ground is None else self.ground + k * (low - self.ground)
        P[:, 2] -= self.ground
        if self.foot_lock:
            P = self._lock(P, vis, dt)
        if self.origin is None:
            self.origin = np.append(((P[G.L_HIP] + P[G.R_HIP]) / 2)[:2], 0.0)
        P = P - self.origin

        conf = np.zeros(75)
        conf[:33] = np.clip(vis, 0.01, 1)
        out = np.zeros((75, 3))
        out[:33] = P
        for side, o, wr in (("left", 33, G.L_WR), ("right", 54, G.R_WR)):
            h = self.hands[side]
            out[o:o + 21] = P[wr]
            if h["H"] is not None:
                H = G.apply_hand_lengths(h["H"][None], h["len"])[0]
                out[o:o + 21] += G.pitch_about_y(H, -self.lean)
                conf[o:o + 21] = h["c"] if t - h["t"] < 0.25 and vis[wr] > 0.2 else 0.0
        out *= self.performer_height / self.shape.height if self.performer_height else 1.0
        self.last = (out, conf)
        return True, out, conf

    def _lock(self, P, vis, dt):
        goal = {}
        for side, (h, k, a, heel, toe) in G.FEET.items():
            pts = list(HEELTOE[side])
            c = P[pts].mean(0)
            v = 999.0
            if side in self.prev:  # mean velocity over ~0.1 s, so that jitter does not count as movement
                vel = self.prev["v" + side] if "v" + side in self.prev else np.zeros(2)
                vel = vel + (1 - np.exp(-dt / 0.08)) * ((c - self.prev[side])[:2] / dt - vel)
                self.prev["v" + side], v = vel, np.linalg.norm(vel)
            self.prev[side] = c
            low = P[pts, 2].min()
            held = self.anchor[side] is not None
            contact = vis[toe] > 0.4 and v < (85 if held else 45) and low < (9 if held else 5)
            if contact and held and np.linalg.norm((c - self.anchor[side])[:2]) > 20:
                contact = False  # drifted too far: let go rather than stretch the leg
            if contact and not held:
                self.anchor[side] = c + self.offset * (1, 1, 0)
            elif not contact:
                self.anchor[side] = None
            if self.anchor[side] is not None:
                goal[side] = self.anchor[side] - c
                goal[side][2] = -low
        want = np.mean(list(goal.values()), 0) if goal else np.zeros(3)
        self.offset = self.offset + (1 - np.exp(-dt / (0.05 if goal else 0.4))) * (want - self.offset)
        P = P + self.offset
        for side, (h, k, a, heel, toe) in G.FEET.items():
            key = "res_" + side
            res = goal[side] - self.offset if side in goal else np.zeros(3)
            r = self.prev.get(key, np.zeros(3))
            r = r + (1 - np.exp(-dt / 0.05)) * (res - r)
            self.prev[key] = r.copy()
            r[2] = max(r[2], -min(P[heel, 2], P[toe, 2]))
            old = P[a].copy()
            P[k], P[a] = G.leg_ik(P[h], P[k], old + r, self.shape.limb[(h, k)], self.shape.limb[(k, a)])
            P[[heel, toe]] += P[a] - old
        return P


class LiveFace:
    """One Euro filtering plus a running estimate of the resting face."""

    def __init__(self, neutral="auto", gain=1.0, smooth=1.0):
        self.fw, self.fh = OneEuro(4.0 / smooth, 3.0 / smooth), OneEuro(1.5 / smooth, 0.05 / smooth)
        self.mode, self.gain = neutral, gain
        self.neutral, self.buf, self.n = np.zeros(52), deque(maxlen=600), 0
        self.last, self.t0 = None, None

    def __call__(self, face, t):
        if face is None:
            return (False, *(self.last or (np.zeros(52), np.zeros(3))))
        self.t0 = t if self.t0 is None else self.t0
        w, head = face["w"], face["head"]
        if self.fh.x is not None:  # keep angles continuous across +-180
            head = self.fh.x + (head - self.fh.x + 180) % 360 - 180
        w, head = self.fw(w, t), self.fh(head, t)
        self.buf.append(w)
        self.n += 1
        if self.mode == "auto":
            if self.n % 15 == 0 and self.n >= 45:
                goal = np.minimum(np.percentile(np.array(self.buf), 10, axis=0), MAX_NEUTRAL)
                self.neutral += 0.2 * (goal - self.neutral)
        elif self.mode != "none" and abs(t - self.t0 - float(self.mode)) < 0.25:
            self.neutral += 0.3 * (np.minimum(w, 0.8) - self.neutral)
        self.neutral[GAZE] = 0
        self.last = (apply_neutral(w, self.neutral, self.gain), (head + 180) % 360 - 180)
        return (True, *self.last)


def _watch_stdin(stop):
    try:
        while sys.stdin.buffer.read(1):
            pass
    except (OSError, ValueError, AttributeError):
        pass
    stop.set()


def run_live(a):
    from .offline import load_backend, write_results
    if a.record:
        os.makedirs(a.record, exist_ok=True)
    stop = threading.Event()
    if a.stdin_stop:
        threading.Thread(target=_watch_stdin, args=(stop,), daemon=True).start()
    body, face = a.mode != "face", a.mode != "body"
    status("Loading models")
    pose_model = detect.Pose(a.model) if body else None
    rt = load_backend(a.backend) if body else None
    hands = {s: detect.Hand(s) for s in ("left", "right")} if body and not a.no_hands else {}
    face_model = detect.Face(a.fov) if face else None
    sender = UdpSender(a.port)
    cap = Capture(a.source, a.loop)
    raw_body, raw_face, lat = [], [], {"body": deque(maxlen=90), "face": deque(maxlen=90)}
    hint, size, errors = [None], [0, 0], queue.Queue()
    pool = ThreadPoolExecutor(2)

    def finished():
        return stop.is_set() or bool(a.stop_file and os.path.exists(a.stop_file))

    def note(kind, t):
        now = time.perf_counter() - cap.t0
        lat[kind].append((now, now - t))

    def face_loop():
        live, n = LiveFace(a.neutral, a.face_gain, a.smooth), 0
        try:
            while not stop.is_set():
                got = cap.get(n)
                if got is None:
                    if cap.ended:
                        return
                    continue
                n, t, bgr = got
                size[:] = bgr.shape[1], bgr.shape[0]
                res = face_model(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), hint[0])
                valid, w, head = live(res, t)
                sender.send("face", face_frame(t, valid, w, head))
                note("face", t)
                if a.record:
                    raw_face.append({"t": t, "face": res})
        except Exception as e:
            errors.put(e)
            stop.set()

    face_thread = threading.Thread(target=face_loop, daemon=True)
    status("Live")
    if face:
        face_thread.start()
    live, n, jobs, report = None, 0, {}, time.perf_counter() + 2
    try:
        while not finished():
            got = cap.get(n)
            if got is None:
                if cap.ended:
                    break
                continue
            n, t, bgr = got
            pose = None
            if body:
                h, w = bgr.shape[:2]
                size[:] = w, h
                if live is None:
                    live = LiveBody(w, h, a.fov, a.height, a.lean, not a.no_foot_lock, a.smooth, not a.no_straighten)
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                pose = pose_model(rgb, t)
                if pose and rt:
                    tz = detect.root_of(pose, live.f, w, h)[2]
                    pose = rtmw3d.refine(pose, rt(rgb, pose["uv"]), tz, live.f, w / 2, h / 2)
                for s, (job, entry, jt) in list(jobs.items()):
                    if job.done():
                        res = job.result()
                        live.hand(s, res, jt)
                        entry[s] = res
                        del jobs[s]
                valid, P, c = live(pose, t)
                sender.send("body", body_frame(t, valid, P, c))
                note("body", t)
                entry = {"t": t, "pose": pose, "left": None, "right": None}
                if pose:
                    ppm = live.f / detect.root_of(pose, live.f, w, h)[2]
                    hint[0] = detect.head_hint(pose, ppm)
                    for s, d in hands.items():
                        if s not in jobs:
                            jobs[s] = (pool.submit(d, rgb, pose, ppm), entry, t)
                if a.record:
                    raw_body.append(entry)
            if a.preview:
                im = bgr.copy()
                if pose:
                    from .render import BONES
                    for i, j, col in BONES:
                        cv2.line(im, *(tuple(int(q) for q in pose["uv"][z]) for z in (i, j)), col, 3)
                cv2.imshow("Mango Motion (Esc = stop)", cv2.resize(im, None, fx=0.6, fy=0.6))
                if cv2.waitKey(1) & 0xFF == 27:
                    break
            now = time.perf_counter()
            if now >= report:
                report = now + 2
                rates = {k: {"fps": round((len(v) - 1) / max(v[-1][0] - v[0][0], 1e-3), 1),
                             "latency_ms": round(1000 * float(np.median([x[1] for x in v])))}
                         for k, v in lat.items() if len(v) > 5}
                emit("status", message=", ".join(f"{k} {v['fps']} fps {v['latency_ms']} ms" for k, v in rates.items())
                     or "Waiting for frames", rates=rates)
    finally:
        stop.set()
        cap.close()
        if face:
            face_thread.join(timeout=3)
        for s, (job, entry, _) in jobs.items():
            entry[s] = job.result()
        pool.shutdown(wait=True)
        sender.close()
        if a.preview:
            cv2.destroyAllWindows()
    if not errors.empty():
        raise errors.get()
    if cap.error:
        raise RuntimeError(cap.error)
    files = []
    if a.record and (raw_body or raw_face):
        status("Cleaning up the recording")
        src = {"type": "camera" if cap.is_camera else "video", "path": cap.source.replace("\\", "/"),
               "width": size[0], "height": size[1], "start": 0.0}
        name = a.name or time.strftime("live_%Y%m%d_%H%M%S")
        files, stats = write_results({"body": raw_body, "face": raw_face}, a.mode, a.record, name, a.fps, src,
                                     size[0], size[1], a)
        for k, s in stats.items():
            emit("status", message=f"{k} statistics", stats=s)
    emit("done", files=files)
