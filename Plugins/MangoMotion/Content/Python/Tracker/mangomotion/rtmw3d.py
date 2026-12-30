# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Optional body backend: RTMW3D-x (OpenMMLab, Apache-2.0, ONNX) on the GPU.

MediaPipe still finds the person and supplies visibility and the few landmarks RTMW3D does not have. RTMW3D
replaces the 2D position and the relative depth of the main joints."""
import hashlib
import os
import urllib.request

import cv2
import numpy as np

from .detect import MODEL_DIR

URL = ("https://huggingface.co/Soykaf/RTMW3D-x/resolve/main/onnx/"
       "rtmw3d-x_8xb64_cocktail14-384x288-b0a0eab7_20240626.onnx")
SHA256 = "4a289c0e99d47eb595e99679d9d4a2d1def1b4241f9adcbafba44b9ff585ebcd"
PATH = os.path.join(MODEL_DIR, "rtmw3d-x.onnx")
W, H, Z_RANGE = 288, 384, 2.1744869
MEAN, STD = np.float32([123.675, 116.28, 103.53]), np.float32([58.395, 57.12, 57.375])
# COCO-WholeBody index -> MediaPipe pose landmark
MAP = np.array([(0, 0), (1, 2), (2, 5), (3, 7), (4, 8), (5, 11), (6, 12), (7, 13), (8, 14), (9, 15), (10, 16),
                (11, 23), (12, 24), (13, 25), (14, 26), (15, 27), (16, 28), (19, 29), (22, 30)])
PAIRS = (11, 13, 15, 23, 25, 27)
TOES = {31: (17, 18), 32: (20, 21)}


def _download():
    os.makedirs(MODEL_DIR, exist_ok=True)
    tmp = PATH + ".download"
    urllib.request.urlretrieve(URL, tmp)
    h = hashlib.sha256()
    with open(tmp, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    if h.hexdigest() != SHA256:
        os.remove(tmp)
        raise RuntimeError("The RTMW3D download is damaged")
    os.replace(tmp, PATH)


class Rtmw3d:
    def __init__(self):
        import onnxruntime as ort
        if hasattr(ort, "preload_dlls"):
            ort.preload_dlls()  # CUDA/cuDNN from the pip packages
        if not os.path.exists(PATH):
            _download()
        so = ort.SessionOptions()
        so.log_severity_level = 3
        self.s = ort.InferenceSession(PATH, so, providers=["CUDAExecutionProvider", "CPUExecutionProvider"])
        self.gpu = "CUDAExecutionProvider" in self.s.get_providers()
        self.name = self.s.get_inputs()[0].name
        self.run(np.zeros((H, W, 3), np.uint8))  # warm up; also proves that the GPU works

    def run(self, crop):
        x = ((crop.astype(np.float32) - MEAN) / STD).transpose(2, 0, 1)[None]
        return [o[0] for o in self.s.run(None, {self.name: x})]

    def __call__(self, rgb, uv):
        """uv: 2D landmarks of the person. Returns (xy (133,2) px, z (133,) metres (+ = away), score (133,))."""
        lo, hi = uv.min(0), uv.max(0)
        c = (lo + hi) / 2
        w, h = np.maximum((hi - lo) * 1.3, 32)
        w, h = max(w, h * W / H), max(h, w * H / W)
        M = np.float32([[W / w, 0, W / 2 - c[0] * W / w], [0, H / h, H / 2 - c[1] * H / h]])
        sx, sy, sz = self.run(cv2.warpAffine(rgb, M, (W, H), flags=cv2.INTER_LINEAR))
        x, y, z = (self._peak(s) for s in (sx, sy, sz))
        score = np.minimum(sx.max(1), sy.max(1))
        xy = np.stack([x / 2 * w / W, y / 2 * h / H], 1) + c - [w / 2, h / 2]
        return xy, (z / 2 / (W / 2 if sz.shape[1] == 2 * W else sz.shape[1] / 4) - 1) * Z_RANGE, score

    @staticmethod
    def _peak(s):
        """Arg max with a parabolic sub-bin refinement (less quantisation jitter)."""
        i = s.argmax(1)
        k = np.clip(i, 1, s.shape[1] - 2)
        r = np.arange(len(s))
        a, b, c = s[r, k - 1], s[r, k], s[r, k + 1]
        d = a - 2 * b + c
        return k + np.where(d < -1e-9, np.clip(0.5 * (a - c) / np.where(d < -1e-9, d, -1), -0.5, 0.5), 0)


def refine(pose, res, tz, f, cx, cy, depth_weight=0.5):
    """New pose dict with RTMW3D's joints; tz = depth of the pelvis in metres from the MediaPipe root solve."""
    xy, z, score = res
    if np.median(score[:17]) < 0.3:
        return pose
    uv, world = pose["uv"].copy(), pose["world"].copy()
    old_uv, old_world = pose["uv"], pose["world"]
    src = {int(m): [int(c)] for c, m in MAP}
    src.update({k: list(v) for k, v in TOES.items()})
    hip_z = z[[11, 12]].mean()
    done = np.zeros(33, bool)
    new_z = old_world[:, 2].copy()
    for m, cs in src.items():
        if score[cs].min() < 0.3:
            continue
        uv[m], new_z[m], done[m] = xy[cs].mean(0), z[cs].mean() - hip_z, True
    # the depths of the two models err independently, so their mean is steadier, unless they disagree on left/right
    a, b = list(PAIRS), [m + 1 for m in PAIRS]
    same = np.linalg.norm(uv[a + b] - old_uv[a + b], axis=1).sum()
    swapped = np.linalg.norm(uv[a + b] - old_uv[b + a], axis=1).sum()
    if same <= swapped:
        new_z[done] = depth_weight * new_z[done] + (1 - depth_weight) * old_world[done, 2]
    # everything is brought to the same perspective model: x = u * depth / f
    depth = new_z + tz
    X = np.stack([(uv[:, 0] - cx) * depth / f, (uv[:, 1] - cy) * depth / f, new_z], 1)
    # landmarks RTMW3D lacks move along with their neighbour
    for m, parent in {1: 2, 3: 2, 4: 5, 6: 5, 9: 0, 10: 0, 17: 15, 19: 15, 21: 15, 18: 16, 20: 16, 22: 16}.items():
        X[m] = X[parent] + old_world[m] - old_world[parent]
        uv[m] = uv[parent] + old_uv[m] - old_uv[parent]
    if not done[[11, 12, 23, 24]].all():
        return pose
    for m in np.flatnonzero(~done):
        if m not in (1, 3, 4, 6, 9, 10, 17, 18, 19, 20, 21, 22):
            X[m] = (X[23] + X[24]) / 2 + old_world[m]
    X -= (X[23] + X[24]) / 2
    return {**pose, "uv": uv, "world": X}
