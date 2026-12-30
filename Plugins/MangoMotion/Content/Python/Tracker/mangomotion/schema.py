# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Names, take files and UDP datagrams exactly as laid down in docs/PROTOCOL.md."""
import json
import math
import os
import socket

import numpy as np

POSE_JOINTS = (
    "nose left_eye_inner left_eye left_eye_outer right_eye_inner right_eye right_eye_outer "
    "left_ear right_ear mouth_left mouth_right left_shoulder right_shoulder left_elbow right_elbow "
    "left_wrist right_wrist left_pinky right_pinky left_index right_index left_thumb right_thumb "
    "left_hip right_hip left_knee right_knee left_ankle right_ankle left_heel right_heel "
    "left_foot_index right_foot_index").split()
HAND_JOINTS = (
    "wrist thumb_cmc thumb_mcp thumb_ip thumb_tip index_mcp index_pip index_dip index_tip "
    "middle_mcp middle_pip middle_dip middle_tip ring_mcp ring_pip ring_dip ring_tip "
    "pinky_mcp pinky_pip pinky_dip pinky_tip").split()
JOINTS = POSE_JOINTS + ["lh_" + j for j in HAND_JOINTS] + ["rh_" + j for j in HAND_JOINTS]
J = {n: i for i, n in enumerate(JOINTS)}
LH, RH = 33, 54

CURVES = (
    "browDownLeft browDownRight browInnerUp browOuterUpLeft browOuterUpRight cheekPuff cheekSquintLeft "
    "cheekSquintRight eyeBlinkLeft eyeBlinkRight eyeLookDownLeft eyeLookDownRight eyeLookInLeft "
    "eyeLookInRight eyeLookOutLeft eyeLookOutRight eyeLookUpLeft eyeLookUpRight eyeSquintLeft "
    "eyeSquintRight eyeWideLeft eyeWideRight jawForward jawLeft jawOpen jawRight mouthClose "
    "mouthDimpleLeft mouthDimpleRight mouthFrownLeft mouthFrownRight mouthFunnel mouthLeft "
    "mouthLowerDownLeft mouthLowerDownRight mouthPressLeft mouthPressRight mouthPucker mouthRight "
    "mouthRollLower mouthRollUpper mouthShrugLower mouthShrugUpper mouthSmileLeft mouthSmileRight "
    "mouthStretchLeft mouthStretchRight mouthUpperUpLeft mouthUpperUpRight noseSneerLeft noseSneerRight "
    "tongueOut").split()
C = {n: i for i, n in enumerate(CURVES)}

DEFAULT_PORT = 54321


def _r(a, nd):
    a = np.asarray(a, float).ravel()
    if not np.isfinite(a).all():
        raise ValueError("NaN/Infinity in output data")
    return [round(float(v), nd) + 0.0 for v in a]


def body_frame(t, valid, p, c):
    return {"t": round(float(t), 4), "valid": bool(valid), "p": _r(p, 2), "c": _r(np.clip(c, 0, 1), 2)}


def face_frame(t, valid, w, head):
    return {"t": round(float(t), 4), "valid": bool(valid), "w": _r(np.clip(w, 0, 1), 4), "head": _r(head, 2)}


def make_take(kind, fps, frames, source):
    take = {"version": 1, "kind": kind, "fps": float(fps), "frame_count": len(frames), "source": source}
    take["joints" if kind == "body" else "curves"] = JOINTS if kind == "body" else CURVES
    take["frames"] = frames
    return take


def write_take(path, take):
    """Atomic write, so a reader never sees half a file."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(take, f, separators=(",", ":"), allow_nan=False)
    os.replace(tmp, path)
    return path


def validate_take(take):
    """Raise ValueError when a take breaks the contract."""
    def need(ok, msg):
        if not ok:
            raise ValueError(msg)
    need(take.get("version") == 1, "version")
    kind = take.get("kind")
    need(kind in ("body", "face"), "kind")
    need(take["fps"] > 0, "fps")
    need(take["frame_count"] == len(take["frames"]) > 0, "frame_count")
    need(isinstance(take["source"], dict), "source")
    if kind == "body":
        need(take["joints"] == JOINTS, "joints")
        sizes = {"p": 225, "c": 75}
    else:
        need(take["curves"] == CURVES, "curves")
        sizes = {"w": 52, "head": 3}
    for i, f in enumerate(take["frames"]):
        need(abs(f["t"] - i / take["fps"]) < 1e-3, f"t of frame {i}")
        need(isinstance(f["valid"], bool), "valid")
        for k, n in sizes.items():
            need(len(f[k]) == n, f"{k} length in frame {i}")
            need(all(math.isfinite(v) for v in f[k]), f"non-finite {k} in frame {i}")
        for k in ("c", "w"):
            if k in f:
                need(all(0 <= v <= 1 for v in f[k]), f"{k} outside 0..1 in frame {i}")
    return True


class UdpSender:
    def __init__(self, port=DEFAULT_PORT, host="127.0.0.1"):
        self.addr = (host, port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.seq = {"body": 0, "face": 0}

    def send(self, kind, frame):
        self.seq[kind] += 1
        msg = {"v": 1, "type": kind, "seq": self.seq[kind], **frame}
        data = json.dumps(msg, separators=(",", ":"), allow_nan=False).encode()
        try:
            self.sock.sendto(data, self.addr)
        except OSError:
            pass  # nobody listening is normal for UDP
        return len(data)

    def close(self):
        self.sock.close()
