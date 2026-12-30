# Copyright 2026 Leon Boussen. All Rights Reserved.
"""2D detections per camera. `watch` runs the models over one video, `to_track` turns the result into a Track."""
import errno
import queue
import threading
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

from .. import detect, rtmw3d
from ..filters import interpolate_gaps
from ..schema import LH, RH
from .cams import Track

# COCO-WholeBody index of each MediaPipe pose landmark (means of two where given)
RT_BODY = {0: (30,), 1: (65,), 2: (1,), 3: (68,), 4: (62,), 5: (2,), 6: (59,), 7: (3,), 8: (4,), 9: (77,), 10: (71,),
           11: (5,), 12: (6,), 13: (7,), 14: (8,), 15: (9,), 16: (10,), 17: (108,), 18: (129,), 19: (96,), 20: (117,),
           21: (93,), 22: (114,), 23: (11,), 24: (12,), 25: (13,), 26: (14,), 27: (15,), 28: (16,), 29: (19,), 30: (22,),
           31: (17, 18), 32: (20, 21)}
RT_FLIP = None
MIRROR33 = np.array([0, 4, 5, 6, 1, 2, 3, 8, 7, 10, 9, *(i + 1 if i % 2 else i - 1 for i in range(11, 33))])
SIDES = np.array([11, 12, 13, 14, 23, 24, 25, 26, 27, 28])
SPINE = [(5, 11), (6, 12), (11, 13), (12, 14), (13, 15), (14, 16)]
SPINE_M = 2 * (.51 + .42 + .41)  # torso, thigh, shin of an average adult, both sides


def _flip_index():
    """COCO-WholeBody left/right mirror."""
    global RT_FLIP
    if RT_FLIP is None:
        m = np.arange(133)
        for a in range(1, 17, 2):
            m[a], m[a + 1] = a + 1, a
        m[17:23] = [20, 21, 22, 17, 18, 19]
        f = 23
        for a, b in [(i, 16 - i) for i in range(17)] + [(17 + i, 26 - i) for i in range(10)] + \
                [(31, 35), (32, 34), (33, 33), (35, 31), (34, 32)] + \
                [(36, 45), (37, 44), (38, 43), (39, 42), (40, 47), (41, 46), (45, 36), (44, 37), (43, 38), (42, 39),
                 (47, 40), (46, 41), (48, 54), (49, 53), (50, 52), (54, 48), (53, 49), (52, 50), (55, 59), (56, 58),
                 (59, 55), (58, 56), (60, 64), (61, 63), (64, 60), (63, 61), (65, 67), (67, 65)]:
            m[f + a] = f + b
        m[91:112], m[112:133] = np.arange(112, 133), np.arange(91, 112)
        RT_FLIP = m
    return RT_FLIP


class WholeBody:
    """RTMW3D on a box that follows the performer."""

    def __init__(self, model, flip=False):
        self.m, self.flip = model, flip

    def __call__(self, rgb, pts, grow=1.25):
        W, H = rtmw3d.W, rtmw3d.H
        lo, hi = pts.min(0), pts.max(0)
        c = (lo + hi) / 2
        w, h = np.maximum((hi - lo) * grow, 32)
        w, h = max(w, h * W / H), max(h, w * H / W)
        k = max(int(h / H), 1)  # shrink in steps, otherwise big pictures alias
        if k > 1:
            x0, y0 = np.floor(np.maximum(c - [w / 2, h / 2], 0)).astype(int)
            x1, y1 = np.ceil(np.minimum(c + [w / 2, h / 2], rgb.shape[1::-1])).astype(int)
            x1, y1 = x0 + (x1 - x0) // k * k, y0 + (y1 - y0) // k * k
            if x1 - x0 > k and y1 - y0 > k:
                src = cv2.resize(rgb[y0:y1, x0:x1], ((x1 - x0) // k, (y1 - y0) // k), interpolation=cv2.INTER_AREA)
            else:
                src, k, x0, y0 = rgb, 1, 0, 0
        else:
            src, x0, y0 = rgb, 0, 0
        s = W / w
        # pixel centres: original x -> ((x + .5 - x0) / k - .5) in src
        a = s * k
        M = np.float32([[a, 0, (x0 - .5 + .5 * k) * s + W / 2 - c[0] * s], [0, a, (y0 - .5 + .5 * k) * s + H / 2 - c[1] * s]])
        crop = cv2.warpAffine(src, M, (W, H), flags=cv2.INTER_LINEAR)
        out = self._read(self.m.run(crop))
        if self.flip:
            m = _flip_index()
            q = self._read(self.m.run(crop[:, ::-1]))
            q = (q[0][m], q[1][m], q[2][m])
            q[0][:, 0] = W - 1 - q[0][:, 0]
            near = np.linalg.norm(q[0] - out[0], axis=1) < 20
            p = np.where(near[:, None], (out[0] + q[0]) / 2, np.where((q[2] > out[2])[:, None], q[0], out[0]))
            out = (p, np.where(near, (out[1] + q[1]) / 2, out[1]),
                   np.where(near, (out[2] + q[2]) / 2, np.maximum(q[2], out[2]) * .5))
        xy, z, sc = out
        return (xy - [W / 2, H / 2]) / s + c, z, sc

    def _read(self, o):
        sx, sy, sz = o
        x, y, z = (rtmw3d.Rtmw3d._peak(v) for v in (sx, sy, sz))
        zh = rtmw3d.W / 2 if sz.shape[1] == 2 * rtmw3d.W else sz.shape[1] / 4
        return np.stack([x / 2, y / 2], 1), (z / 2 / zh - 1) * rtmw3d.Z_RANGE, np.minimum(sx.max(1), sy.max(1))


def rt_world(xy, z, score):
    """Camera-axes metres (133,3) from pixels and relative depth, plus pixels per metre.

    The picture scale is the one that gives torso and legs the length of an average adult."""
    d = np.array([[*(xy[a] - xy[b]), z[a] - z[b]] for a, b in SPINE])
    px, dz = np.linalg.norm(d[:, :2], axis=1), d[:, 2]
    lo, hi = 5.0, 5000.0
    for _ in range(40):
        m = (lo * hi) ** .5
        lo, hi = (m, hi) if np.hypot(px / m, dz).sum() > SPINE_M else (lo, m)
    ppm = hi
    X = np.column_stack([xy / ppm, z])
    return X - (X[11] + X[12]) / 2, ppm


def frontal(xy, score):
    """How much of the face this view sees: 1 = straight, 0 = profile or from behind."""
    if score[[1, 2, 30]].min() < 0.35:
        return 0.0
    e = xy[1] - xy[2]  # left eye is to the right in the picture when the face looks at us
    ear = xy[3] - xy[4]
    if e[0] * ear[0] + e[1] * ear[1] <= 0:
        return 0.0
    k = (xy[30] - xy[4]) @ ear / max(ear @ ear, 1e-6)
    return float(np.clip(1 - 2 * abs(k - .5), 0, 1))


class Watcher:
    """The models for one camera; hands and face on their own threads."""

    def __init__(self, rt=None, body=True, face=True, hands=True, mp_every=0.095, flip=False, model="heavy", fov=66.0):
        self.rt = WholeBody(rt, flip) if rt and body else None
        self.pose = detect.Pose(model) if body else None
        self.hands = [detect.Hand(s) for s in ("left", "right")] if body and hands else []
        self.face = detect.Face(fov) if face else None
        self.mp_every = mp_every if self.rt else 0.0  # MediaPipe's 3D is only needed now and then
        self.mp_last = -1e9
        self.pool = ThreadPoolExecutor(3)
        self.fov, self.prev, self.want_face = fov, None, face

    def __call__(self, t, rgb):
        r = {"t": t}
        mp = None
        if self.pose and (t - self.mp_last >= self.mp_every or self.prev is None):
            mp = r["mp"] = self.pose(rgb, t)
            self.mp_last = t
        ppm, pose, hint, fr = None, None, None, 0.0
        if self.rt:
            pts = self.prev if self.prev is not None else mp["uv"] if mp else None
            if pts is not None:
                xy, z, s = self.rt(rgb, pts)
                seen = s[:23] > 0.3
                if np.median(s[:17]) > 0.3 and seen.sum() >= 8:
                    r["rt"] = (xy, z, s)
                    self.prev = xy[:23][seen]
                    ppm = rt_world(xy, z, s)[1]
                    uv = np.zeros((33, 2))
                    for m, cs in RT_BODY.items():
                        uv[m] = xy[list(cs)].mean(0)
                    vis = np.ones(33)
                    vis[[15, 16]] = np.where(s[[9, 10]] > .3, 1, 0)
                    pose = {"uv": uv, "vis": vis}
                    fr = frontal(xy, s)
                    hint = (*xy[[1, 2, 3, 4, 30]].mean(0), .24 * ppm)
                else:
                    self.prev = None
        elif mp:
            f = .5 * max(rgb.shape[:2]) / np.tan(np.radians(self.fov / 2))
            root = detect.root_of(mp, f, rgb.shape[1], rgb.shape[0])
            ppm, pose = f / root[2], mp
            hint = detect.head_hint(mp, ppm)
            n = mp["world"]
            fwd = n[0] - (n[7] + n[8]) / 2
            fr = float(np.clip(-fwd[2] / max(np.linalg.norm(fwd), 1e-6), 0, 1))
        jobs = []
        if pose is not None and self.hands:
            jobs = [self.pool.submit(h, rgb, pose, ppm) for h in self.hands]
        fj = None
        if self.face and (self.pose is None or (fr > 0.25 and hint and hint[2] > 24)):
            fj = self.pool.submit(self._face, rgb, hint)
        r["ppm"], r["frontal"] = ppm, fr
        r["hands"] = [j.result() for j in jobs] or [None, None]
        r["face"] = fj.result() if fj else None
        return r

    def _face(self, rgb, hint):
        f = self.face(rgb, hint)
        if f:
            x, y, s = f["box"]
            crop, *_ = detect.crop_square(rgb, x, y, s)
            g = cv2.cvtColor(cv2.resize(crop, (96, 96), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY) \
                if crop is not None else np.zeros((9, 9), np.uint8)
            f["sharp"] = float(cv2.Laplacian(g, cv2.CV_32F).std())
        return f

    def close(self):
        self.pool.shutdown()
        for d in [self.pose, self.face, *self.hands]:
            if d:
                d.close()


def out_of_memory(e):
    """True for the ways in which NumPy, OpenCV, FFmpeg and ONNX Runtime say that there is no memory left."""
    s = str(e).lower()
    return isinstance(e, MemoryError) or getattr(e, "errno", None) == errno.ENOMEM or any(
        w in s for w in ("unable to allocate", "insufficient memory", "bad allocation", "bad_alloc", "failed to allocate",
                         "out of memory"))


def watch(reader, watcher, progress=None):
    """All raw detections of one video; decoding runs ahead on its own thread."""
    q, err, stop = queue.Queue(6), [], threading.Event()

    def pump():
        try:
            for item in reader:
                while not stop.is_set():
                    try:
                        q.put(item, timeout=.5)
                        break
                    except queue.Full:
                        pass
                if stop.is_set():
                    return
        except Exception as e:
            err.append(e)
        finally:
            while not stop.is_set():
                try:
                    return q.put(None, timeout=.5)
                except queue.Full:
                    pass
    th = threading.Thread(target=pump, daemon=True)
    th.start()
    out = []
    try:
        while (item := q.get()) is not None:
            out.append(watcher(*item))
            if progress:
                progress(item[0])
    finally:
        stop.set()
        th.join()
    if err and (len(out) < 10 or out_of_memory(err[0])):  # never hand back half a video because the PC was full
        raise err[0]
    return out


# vertices of MediaPipe's face mesh for the landmarks 17..47, 48 and 54 of the 68-point face
FACE_IDS = [*range(17, 49), 54]
FACE_MESH = [70, 63, 105, 66, 107, 336, 296, 334, 293, 300, 168, 197, 5, 4, 98, 97, 2, 326, 327, 33, 160, 158, 133, 153, 144,
             362, 385, 387, 263, 373, 380, 61, 291]


def to_track(raw, w, h, t=None, source="auto"):
    """raw from watch() -> Track over the 75 protocol joints, plus per-hand 3D shape and face results."""
    n = len(raw)
    uv, c = np.zeros((n, 75, 2)), np.zeros((n, 75))
    world, ok = np.zeros((n, 33, 3)), np.zeros(n, bool)
    own, rok = np.zeros((n, 33, 3)), np.zeros(n, bool)
    hand3, handc = np.zeros((n, 2, 21, 3)), np.zeros((n, 2))
    face68, facec = np.zeros((n, 68, 2)), np.zeros((n, 68))
    for i, r in enumerate(raw):
        rt, mp = r.get("rt"), r.get("mp")
        if rt is not None and source != "mediapipe":
            xy, z, s = rt
            X, _ = rt_world(xy, z, s)
            conf = np.where(s > .12, np.exp(3.9 * (np.minimum(s, .9) - .9)), 0)  # measured: error in cm ~ 1 / this
            for m, cs in RT_BODY.items():
                cs = list(cs)
                uv[i, m], c[i, m], own[i, m] = xy[cs].mean(0), conf[cs].min(), X[cs].mean(0)
            rok[i] = True
            if mp is not None:  # MediaPipe is the better judge of depth, RTMW3D of the picture and of left and right
                a, b = mp["uv"][SIDES], mp["uv"][MIRROR33[SIDES]]
                here = uv[i, SIDES]
                turn = np.linalg.norm(b - here, axis=1).sum() < np.linalg.norm(a - here, axis=1).sum()
                world[i], ok[i] = mp["world"][MIRROR33] if turn else mp["world"], True
            uv[i, LH:LH + 21], c[i, LH:LH + 21] = xy[91:112], conf[91:112] * .7
            uv[i, RH:RH + 21], c[i, RH:RH + 21] = xy[112:133], conf[112:133] * .7
            face68[i], facec[i] = xy[23:91], conf[23:91]
        elif mp is not None:
            uv[i, :33], c[i, :33], world[i], ok[i] = mp["uv"], np.clip((mp["vis"] - .1) / 1.8, 0, .5), mp["world"], True
            if r["face"] is not None:
                face68[i, FACE_IDS], facec[i, FACE_IDS] = r["face"]["uv"][FACE_MESH], .5
        for k, o in enumerate((LH, RH)):
            hd = r["hands"][k]
            if hd is not None:
                hand3[i, k], handc[i, k] = hd[0], hd[1]
                uv[i, o:o + 21], c[i, o:o + 21] = hd[2], hd[1]
    time = np.array([r["t"] for r in raw]) if t is None else np.asarray(t, float)
    if ok.any() and not ok.all():  # fill the frames between two MediaPipe results
        k = np.flatnonzero(ok)
        j = np.clip(np.searchsorted(k, np.arange(n)), 1, max(len(k) - 1, 1))
        close = (time[k[np.minimum(j, len(k) - 1)]] - time[k[j - 1]] < .3) | (np.abs(time - time[k[j - 1]]) < .1)
        world, ok = interpolate_gaps(world, ok, time), ok | close
    world, ok = np.where((~ok & rok)[:, None, None], own, world), ok | rok
    out = (uv < 0).any(-1) | (uv > [w, h]).any(-1)
    c[out] = 0
    facec[(face68 < 0).any(-1) | (face68 > [w, h]).any(-1)] = 0
    tr = Track(time, uv, c, world, ok)
    tr.hand3, tr.handc, tr.face68, tr.facec = hand3, handc, face68, facec
    tr.face = [r["face"] for r in raw]
    tr.frontal = np.array([r["frontal"] for r in raw])
    return tr
