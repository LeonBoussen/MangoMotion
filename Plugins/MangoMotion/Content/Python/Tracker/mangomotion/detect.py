# Copyright 2026 Leon Boussen. All Rights Reserved.
"""MediaPipe Tasks wrappers. They return raw camera-space data; nothing is filtered here."""
import hashlib
import json
import os
import threading
import urllib.request

import numpy as np

from . import geometry as G
from .home import TRACKER, home
from .schema import CURVES

MODEL_DIR = os.path.join(home(), "models")
MODEL_LIST = os.path.join(TRACKER, "models.json")
_BASE = "https://storage.googleapis.com/mediapipe-models/"
MODELS = {
    "pose_heavy": "pose_landmarker/pose_landmarker_heavy/float16/1/pose_landmarker_heavy.task",
    "pose_full": "pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task",
    "hand": "hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task",
    "face": "face_landmarker/face_landmarker/float16/1/face_landmarker.task",
}
# importance of each landmark when recovering the root: the torso is the most reliable
ROOT_WEIGHT = np.full(33, 0.25)
ROOT_WEIGHT[[11, 12, 23, 24]] = 3.0
ROOT_WEIGHT[[25, 26, 27, 28]] = 1.0
ROOT_WEIGHT[[13, 14]] = 0.5


def _listing():
    with open(MODEL_LIST, encoding="utf-8") as f:
        return {m["file"]: m for m in json.load(f)["models"]}


def model_bytes(key):
    """Contents of a model file, checked against models.json; downloaded when missing or damaged.

    Bytes rather than a path, because MediaPipe cannot open files in folders with accents in their name."""
    name = MODELS[key].rsplit("/", 1)[1]
    path, want = os.path.join(MODEL_DIR, name), _listing()[name]["sha256"]
    if os.path.exists(path):
        with open(path, "rb") as f:
            data = f.read()
        if hashlib.sha256(data).hexdigest() == want:
            return data
    os.makedirs(MODEL_DIR, exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.part"
    try:
        urllib.request.urlretrieve(_BASE + MODELS[key], tmp)
        with open(tmp, "rb") as f:
            data = f.read()
        if hashlib.sha256(data).hexdigest() != want:
            raise RuntimeError(f"The downloaded model {name} is damaged (wrong checksum) and was deleted. Check the "
                               "internet connection and try again.")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return data


def _mp():
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision
    return mp, BaseOptions, vision


def _image(rgb):
    mp = _mp()[0]
    return mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))


def crop_square(rgb, cx, cy, side):
    """Square crop padded with black. Returns (crop, x0, y0)."""
    side = max(int(round(side)), 8)
    x0, y0 = int(round(cx - side / 2)), int(round(cy - side / 2))
    h, w = rgb.shape[:2]
    ax, ay, bx, by = max(x0, 0), max(y0, 0), min(x0 + side, w), min(y0 + side, h)
    if bx - ax < 8 or by - ay < 8:
        return None, x0, y0
    out = np.zeros((side, side, 3), np.uint8)
    out[ay - y0:by - y0, ax - x0:bx - x0] = rgb[ay:by, ax:bx]
    return out, x0, y0


class Pose:
    """world (33,3) camera axes in metres, uv (33,2) pixels, vis (33,)."""

    def __init__(self, model="heavy"):
        _, Base, v = _mp()
        self.lm = v.PoseLandmarker.create_from_options(v.PoseLandmarkerOptions(
            base_options=Base(model_asset_buffer=model_bytes("pose_" + model)), running_mode=v.RunningMode.VIDEO,
            min_pose_detection_confidence=0.5, min_pose_presence_confidence=0.5, min_tracking_confidence=0.5))
        self.last_ms = -1

    def __call__(self, rgb, t):
        ms = self.last_ms = max(int(t * 1000), self.last_ms + 1)
        r = self.lm.detect_for_video(_image(rgb), ms)
        if not r.pose_world_landmarks:
            return None
        h, w = rgb.shape[:2]
        W = np.array([[p.x, p.y, p.z] for p in r.pose_world_landmarks[0]])
        uv = np.array([[p.x * w, p.y * h] for p in r.pose_landmarks[0]])
        vis = np.array([min(p.visibility, p.presence) for p in r.pose_landmarks[0]])
        return {"world": W, "uv": uv, "vis": vis} if np.isfinite(W).all() and np.isfinite(uv).all() else None

    def close(self):
        self.lm.close()


def root_of(pose, f, w, h):
    return G.solve_translation(pose["world"], pose["uv"], pose["vis"] * ROOT_WEIGHT, f, w / 2, h / 2)


class Hand:
    """One hand of a known side, searched in a crop around the body wrist, which also works at full-body range."""
    CROP_M = 0.55

    def __init__(self, side):
        _, Base, v = _mp()
        self.side = side
        self.lm = v.HandLandmarker.create_from_options(v.HandLandmarkerOptions(
            base_options=Base(model_asset_buffer=model_bytes("hand")), running_mode=v.RunningMode.IMAGE, num_hands=2,
            min_hand_detection_confidence=0.4, min_hand_presence_confidence=0.4))
        s = 0 if side == "left" else 1
        self.wr, self.ix, self.pk = 15 + s, 19 + s, 17 + s

    def __call__(self, rgb, pose, px_per_m):
        """Returns (points (21,3) camera axes metres relative to the wrist, confidence, uv (21,2)) or None."""
        uv = pose["uv"]
        knuckles = (uv[self.ix] + uv[self.pk]) / 2
        if pose["vis"][self.wr] < 0.3 or px_per_m * 0.19 < 14:
            return None
        crop, x0, y0 = crop_square(rgb, *(uv[self.wr] * 0.4 + knuckles * 0.6), self.CROP_M * px_per_m)
        if crop is None:
            return None
        r = self.lm.detect(_image(crop))
        best = None
        for cat, lm, wl in zip(r.handedness, r.hand_landmarks, r.hand_world_landmarks):
            pts = np.array([[p.x, p.y] for p in lm]) * crop.shape[0] + (x0, y0)
            dist = np.linalg.norm(pts[0] - uv[self.wr]) / px_per_m
            same = cat[0].category_name.lower() == self.side  # Tasks API: performer's own side
            if dist > 0.14 or (not same and cat[0].score > 0.8):
                continue
            a, b = pts[9] - pts[0], knuckles - uv[self.wr]
            if dist > 0.05 and a @ b < -0.3 * np.linalg.norm(a) * np.linalg.norm(b):
                continue  # points the other way: this is the other hand
            H = np.array([[p.x, p.y, p.z] for p in wl])
            conf = (cat[0].score if same else 0.4) * (1 - dist / 0.3)
            if np.isfinite(H).all() and (best is None or conf > best[1]):
                best = (H - H[0], float(conf), pts)
        return best

    def close(self):
        self.lm.close()


class Face:
    """52 blendshapes and head rotation. Runs on a crop that follows the face, so it does not need a close-up
    to detect it, and without MediaPipe's own (lagging) video smoothing."""
    CROP = 2.0

    def __init__(self, fov=60.0):
        _, Base, v = _mp()
        self.fov, self.box = fov, None
        self.lm = v.FaceLandmarker.create_from_options(v.FaceLandmarkerOptions(
            base_options=Base(model_asset_buffer=model_bytes("face")), running_mode=v.RunningMode.IMAGE, num_faces=1,
            output_face_blendshapes=True, output_facial_transformation_matrixes=True))

    def __call__(self, rgb, hint=None):
        """hint = (cx, cy, size) in pixels, e.g. the head according to the body tracker."""
        tries = ([self.box] if self.box else []) + ([hint] if hint else []) + [None]
        for box in tries:
            res = self._detect(rgb, box)
            if res:
                self.box = res["box"]
                return res
        self.box = None
        return None

    def _detect(self, rgb, box):
        h, w = rgb.shape[:2]
        if box is None:
            box = (w / 2, h / 2, max(w, h) / self.CROP)
        crop, x0, y0 = crop_square(rgb, box[0], box[1], box[2] * self.CROP)
        if crop is None:
            return None
        r = self.lm.detect(_image(crop))
        if not r.face_blendshapes:
            return None
        uv = np.array([[p.x, p.y] for p in r.face_landmarks[0]]) * crop.shape[0] + (x0, y0)
        lo, hi = uv.min(0), uv.max(0)
        c = (lo + hi) / 2
        scores = {b.category_name: b.score for b in r.face_blendshapes[0]}
        weights = np.array([scores.get(n, 0.0) for n in CURVES])  # tongueOut does not exist: 0
        # the crop is a virtual camera aimed at the crop centre: turn its result back to the real camera axis
        f = G.focal_px(w, h, self.fov)
        u, v = (x0 + crop.shape[0] / 2 - w / 2) / f, (y0 + crop.shape[0] / 2 - h / 2) / f
        ray = G.rotator_matrix([np.degrees(np.arctan2(v, np.hypot(1, u))), np.degrees(np.arctan(u)), 0])
        head = G.rotator_from_matrix(G.rotator_matrix(G.head_rotator(r.facial_transformation_matrixes[0])) @ ray)
        if not (np.isfinite(weights).all() and np.isfinite(head).all()):
            return None
        return {"w": weights, "head": head, "box": (c[0], c[1], float((hi - lo).max())), "uv": uv}

    def close(self):
        self.lm.close()


def head_hint(pose, px_per_m):
    c = pose["uv"][:11].mean(0)
    return (c[0], c[1], 0.24 * px_per_m)
