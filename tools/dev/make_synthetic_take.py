"""Synthetic takes with known content, to test the Unreal side without video.
Body: stands, sways, raises the RIGHT arm with a bent elbow. Face: left blink (1 s), jaw open (2 s), right smile (3 s)."""
import os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace(os.sep, "/")
import json, math, sys
from pathlib import Path
import numpy as np
ref = {b["name"]: np.array(b["component"]["loc"]) for b in json.load(open(ROOT + "/docs/metahuman/body_refpose.json"))["bones"]}
out = Path(sys.argv[1]); N, FPS = 150, 30.0
T = lambda c: np.array([c[1], -c[0], c[2]])          # component -> take space
R = {k: T(v) for k, v in ref.items()}
POSE = ("nose left_eye_inner left_eye left_eye_outer right_eye_inner right_eye right_eye_outer left_ear right_ear mouth_left mouth_right left_shoulder right_shoulder "
 "left_elbow right_elbow left_wrist right_wrist left_pinky right_pinky left_index right_index left_thumb right_thumb left_hip right_hip left_knee right_knee left_ankle "
 "right_ankle left_heel right_heel left_foot_index right_foot_index").split()
HAND = "wrist thumb_cmc thumb_mcp thumb_ip thumb_tip index_mcp index_pip index_dip index_tip middle_mcp middle_pip middle_dip middle_tip ring_mcp ring_pip ring_dip ring_tip pinky_mcp pinky_pip pinky_dip pinky_tip".split()
names = POSE + [f"lh_{h}" for h in HAND] + [f"rh_{h}" for h in HAND]
def base():
    P = np.zeros((75, 3)); h = R["head"]
    for i in range(11):
        side = 0 if i in (0,) else (-1 if i in (1, 2, 3, 7, 9) else 1)
        P[i] = h + [0 if i in (7, 8) else 9, side * (7 if i in (7, 8) else 3), {0: 5.7, 7: 8, 8: 8, 9: 2, 10: 2}.get(i, 10)]
    for s, o in (("l", 0), ("r", 1)):
        for j, b in ((11, "upperarm"), (13, "lowerarm"), (15, "hand"), (17, "pinky_01"), (19, "index_01"), (21, "thumb_02"), (23, "thigh"), (25, "calf"), (27, "foot"), (31, "ball")): P[j + o] = R[f"{b}_{s}"]
        a = R[f"foot_{s}"]; P[29 + o] = [a[0], a[1], R[f"ball_{s}"][2]]
        H = 33 + 21 * o; P[H] = R[f"hand_{s}"]
        for f, n in enumerate(("thumb", "index", "middle", "ring", "pinky")):
            k = [R[f"{n}_0{i}_{s}"] for i in (1, 2, 3)]; P[H + 1 + 4 * f: H + 5 + 4 * f] = k + [2 * k[2] - k[1]]
    return P
def rot(ax, a):
    ax = np.array(ax, float) / np.linalg.norm(ax); K = np.array([[0, -ax[2], ax[1]], [ax[2], 0, -ax[0]], [-ax[1], ax[0], 0]])
    return np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * K @ K
B = base(); ARM = [14, 16, 18, 20, 22] + list(range(54, 75)); FORE = ARM[1:]
frames = []
for f in range(N):
    t = f / FPS; u = min(1, t / 1.5); P = B.copy()
    P[ARM] = (P[ARM] - P[12]) @ rot([1, 0, 0], math.radians(75) * u).T + P[12]
    P[FORE] = (P[FORE] - P[14]) @ rot([1, 0, 0], math.radians(50 + 20 * math.sin(6 * t)) * u).T + P[14]
    P[[i for i in range(75) if i not in (27, 28, 29, 30, 31, 32)]] += [0, 4 * math.sin(2 * t), 0]
    frames.append({"t": round(t, 4), "valid": True, "p": [round(float(x), 2) for x in P.ravel()], "c": [1.0] * 75})
json.dump({"version": 1, "kind": "body", "fps": FPS, "frame_count": N, "source": {"type": "synthetic"}, "joints": names, "frames": frames}, open(out / "synthetic_body.vmtake.json", "w"))
C = ("browDownLeft browDownRight browInnerUp browOuterUpLeft browOuterUpRight cheekPuff cheekSquintLeft cheekSquintRight eyeBlinkLeft eyeBlinkRight eyeLookDownLeft eyeLookDownRight "
 "eyeLookInLeft eyeLookInRight eyeLookOutLeft eyeLookOutRight eyeLookUpLeft eyeLookUpRight eyeSquintLeft eyeSquintRight eyeWideLeft eyeWideRight jawForward jawLeft jawOpen jawRight mouthClose "
 "mouthDimpleLeft mouthDimpleRight mouthFrownLeft mouthFrownRight mouthFunnel mouthLeft mouthLowerDownLeft mouthLowerDownRight mouthPressLeft mouthPressRight mouthPucker mouthRight mouthRollLower "
 "mouthRollUpper mouthShrugLower mouthShrugUpper mouthSmileLeft mouthSmileRight mouthStretchLeft mouthStretchRight mouthUpperUpLeft mouthUpperUpRight noseSneerLeft noseSneerRight tongueOut").split()
assert len(C) == 52 and len(names) == 75
bump = lambda t, c: max(0.0, 1 - ((t - c) / 0.6) ** 2)
ff = []
for f in range(N):
    t = f / FPS; w = [0.0] * 52
    w[C.index("eyeBlinkLeft")] = bump(t, 1); w[C.index("jawOpen")] = bump(t, 2.15); w[C.index("mouthSmileRight")] = bump(t, 3.3)
    ff.append({"t": round(t, 4), "valid": True, "w": [round(x, 4) for x in w], "head": [0, 0, 0]})
json.dump({"version": 1, "kind": "face", "fps": FPS, "frame_count": N, "source": {"type": "synthetic"}, "curves": C, "frames": ff}, open(out / "synthetic_face.vmtake.json", "w"))
print("ok")
