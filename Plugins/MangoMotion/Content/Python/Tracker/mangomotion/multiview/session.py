# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Session folder: session.json, calibration.json and the video files next to them."""
import datetime
import json
import os
import re
import shutil

import numpy as np

from .cams import FLIP, Camera

VIDEO_EXT = (".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v", ".mpg", ".mpeg", ".ogv", ".3gp", ".mts", ".m2ts", ".wmv")


def plain_name(name):
    """A file name inside the session folder, nothing else."""
    if not isinstance(name, str) or not name or name in (".", "..") or re.search(r'[<>:"/\\|?*\x00-\x1f]', name):
        raise ValueError(f"The session contains an unsafe file name: {name!r}")
    return name


def _num(v, what, lo, hi, none=True):
    if v is None and none:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not np.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"The session has an invalid {what}: {v!r}")
    return float(v)


def load_session(folder):
    path = os.path.join(folder, "session.json")
    if not os.path.isfile(path):
        raise FileNotFoundError(f"No session.json in {folder}")
    try:
        with open(path, encoding="utf-8-sig") as f:
            s = json.load(f)
    except ValueError as e:
        raise ValueError(f"session.json is damaged: {e}")
    if not isinstance(s, dict) or s.get("version") != 1 or s.get("kind") != "session" or \
            not isinstance(s.get("cameras"), list):
        raise ValueError("session.json is not a version 1 Mango Motion session")
    ids = set()
    s["performer_height_cm"] = _num(s.get("performer_height_cm"), "performer height", 40, 300)
    for c in s["cameras"]:
        if not isinstance(c, dict) or not isinstance(c.get("id"), str) or c["id"] in ids:
            raise ValueError("session.json needs a unique id for every camera")
        ids.add(c["id"])
        plain_name(c.get("file"))
        if c.get("times"):
            plain_name(c["times"])
        c.setdefault("label", c["id"])
        c["role"] = "face" if c.get("role") == "face" else "body"
        c["start"] = _num(c.get("start"), f"start time ({c['id']})", -1e6, 1e6)
        c["start_uncertainty"] = _num(c.get("start_uncertainty"), f"start uncertainty ({c['id']})", 0, 1e4)
        c["path"] = os.path.join(folder, c["file"])
    return s


def load_times(folder, cam, n):
    """Capture times from the optional side file when it matches the number of decoded frames, else None."""
    if not cam.get("times"):
        return None
    try:
        with open(os.path.join(folder, plain_name(cam["times"])), encoding="utf-8-sig") as f:
            t = np.asarray(json.load(f)["t"], float)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if t.ndim != 1 or len(t) < n or len(t) > n + max(3, 0.02 * n) or not np.isfinite(t).all():
        return None
    t = t[:n] - t[0]
    return t if (np.diff(t) > 0).all() else None


def probe(path):
    """(width, height, fps) as decoded, upright."""
    import cv2
    cap = cv2.VideoCapture(path)
    ok, im = cap.read() if cap.isOpened() else (False, None)
    fps = cap.get(cv2.CAP_PROP_FPS)
    cap.release()
    if not ok:
        raise RuntimeError(f"Cannot read video: {path}")
    return im.shape[1], im.shape[0], float(fps) if 1 <= fps <= 480 else 30.0


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, allow_nan=False)
    os.replace(tmp, path)


def _bring(src, dst):
    if os.path.exists(dst):
        if os.path.samefile(src, dst):
            return
        os.remove(dst)
    try:
        os.link(src, dst)  # no second copy on disk when it is the same drive
    except OSError:
        shutil.copyfile(src, dst)


def make_session(out, name, videos, height=None, face=None, start=None):
    """Turn ordinary video files into a session folder. Returns its path."""
    if not name or re.search(r'[<>:"/\\|?*\x00-\x1f]', name) or name.strip(". ") != name:
        raise ValueError("--name must be a plain folder name")
    files = [(v, "body") for v in videos] + ([(face, "face")] if face else [])
    seen = set()
    for f, _ in files:
        if not os.path.isfile(f):
            raise FileNotFoundError(f"Video not found: {f}")
        k = os.path.normcase(os.path.realpath(f))
        if k in seen:
            raise ValueError(f"The same video was given twice: {f}")
        seen.add(k)
    info = [probe(f) for f, _ in files]
    folder = os.path.join(out, name)
    os.makedirs(folder, exist_ok=True)
    cams = []
    for i, ((f, role), (w, h, fps)) in enumerate(zip(files, info)):
        cid = f"cam{i + 1}"
        ext = os.path.splitext(f)[1].lower()
        dst = cid + (ext if re.fullmatch(r"\.[a-z0-9]{1,5}", ext) else ".mp4")
        _bring(f, os.path.join(folder, dst))
        cams.append({"id": cid, "label": os.path.splitext(os.path.basename(f))[0], "type": "file", "role": role,
                     "file": dst, "width": w, "height": h, "fps": round(fps, 3),
                     "start": None if start is None else start[i], "start_uncertainty": None})
    write_json(os.path.join(folder, "session.json"),
               {"version": 1, "kind": "session", "name": name,
                "created": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "performer_height_cm": height, "cameras": cams})
    return folder


def save_calibration(path, ids, cams, reproj, scale_source):
    """cams in the final (floor, facing) world."""
    out = []
    for i, c, e in zip(ids, cams, reproj):
        out.append({"id": i, "width": c.w, "height": c.h, "f": round(c.f, 3), "cx": c.cx, "cy": c.cy,
                    "k1": round(c.k1, 5), "R": [round(float(v), 8) for v in (c.R @ FLIP).ravel()],
                    "t": [round(float(v), 4) for v in c.t], "reproj_px": round(float(e), 2)})
    write_json(path, {"version": 1, "scale_source": scale_source, "cameras": out})


def load_calibration(path):
    """{id: Camera} in the solver world, or ValueError."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            d = json.load(f)
        if d["version"] != 1:
            raise ValueError("version")
        out = {}
        for c in d["cameras"]:
            R = np.asarray(c["R"], float).reshape(3, 3) @ FLIP
            t, f = np.asarray(c["t"], float), float(c["f"])
            if not (np.allclose(R @ R.T, np.eye(3), atol=1e-3) and np.linalg.det(R) > 0 and np.isfinite(t).all()
                    and t.shape == (3,) and f > 0 and c["width"] > 0 and c["height"] > 0):
                raise ValueError(f"camera {c.get('id')}")
            U, _, Vt = np.linalg.svd(R)
            out[c["id"]] = Camera(int(c["width"]), int(c["height"]), f, U @ Vt, t, float(c.get("k1", 0)),
                                  cx=float(c["cx"]), cy=float(c["cy"]))
        return out
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError(f"The calibration file is not usable ({e})")
