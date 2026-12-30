# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Check images of a take next to its video: python -m mangomotion.render TAKE OUT.png [n | t1,t2,...]

Body panels: video frame | front (as the camera sees it) | from the performer's right side | from above.
Blue = performer's left, red = right, grey = centre. The grid is 50 cm; the thick line is Z = 0."""
import json
import sys

import cv2
import numpy as np

from .geometry import HAND_BONES, rotator_matrix
from .schema import C, LH, RH

BLUE, RED, GREY = (230, 120, 20), (40, 40, 230), (120, 120, 120)
BONES = [(11, 13, BLUE), (13, 15, BLUE), (15, 19, BLUE), (23, 25, BLUE), (25, 27, BLUE), (27, 29, BLUE),
         (29, 31, BLUE), (27, 31, BLUE), (12, 14, RED), (14, 16, RED), (16, 20, RED), (24, 26, RED), (26, 28, RED),
         (28, 30, RED), (30, 32, RED), (28, 32, RED), (11, 12, GREY), (23, 24, GREY), (11, 23, BLUE), (12, 24, RED),
         (7, 2, BLUE), (2, 0, BLUE), (8, 5, RED), (5, 0, RED), (9, 10, GREY)]


def panel(P, c, a, b, sa, center, size=360, span=230, floor=True):
    """Orthographic view: axis a to the right (sign sa), axis b up."""
    im = np.full((size, size, 3), 255, np.uint8)
    s = size / span
    ca = center[a]
    cb = center[b] if not floor else span / 2 - 20

    def px(p):
        return int(size / 2 + sa * (p[a] - ca) * s), int(size / 2 - (p[b] - cb) * s)
    for g in range(-1000, 1001, 50):
        q = np.zeros(3)
        q[a] = q[b] = g
        x, y = px(q)
        cv2.line(im, (x, 0), (x, size), (235, 235, 235), 1)
        cv2.line(im, (0, y), (size, y), (60, 60, 60) if g == 0 and floor else (235, 235, 235), 2 if g == 0 and floor else 1)
    for i, j, col in BONES:
        cv2.line(im, px(P[i]), px(P[j]), col, 3, cv2.LINE_AA)
    for o, col in ((LH, BLUE), (RH, RED)):
        if c[o] > 0:
            for i, j in HAND_BONES:
                cv2.line(im, px(P[o + i]), px(P[o + j]), col, 1, cv2.LINE_AA)
    return im


def body_row(P, c, size=360):
    m = (P[23] + P[24]) / 2
    return [panel(P, c, 1, 2, -1, m, size), panel(P, c, 0, 2, 1, m, size), panel(P, c, 1, 0, -1, m, size, floor=False)]


def face_panel(f, size=360):
    im = np.full((size, size, 3), 255, np.uint8)
    top = sorted(((f["w"][i], n) for n, i in C.items()), reverse=True)[:15]
    for k, (v, n) in enumerate(top):
        y = 16 + k * 17
        cv2.rectangle(im, (150, y - 9), (150 + int(v * 200), y + 2), (200, 160, 60), -1)
        cv2.putText(im, f"{n} {v:.2f}", (3, y), 0, 0.38, (0, 0, 0), 1, cv2.LINE_AA)
    R = rotator_matrix(f["head"])
    o = np.array([size / 2, size - 45])
    for axis, col, n in ((R[0], (0, 140, 0), "fwd"), (R[1], RED, "R"), (R[2], GREY, "up")):
        e = o + 40 * np.array([-axis[1], -axis[2]])  # as the camera sees it
        cv2.arrowedLine(im, tuple(o.astype(int)), tuple(e.astype(int)), col, 2, cv2.LINE_AA)
        cv2.putText(im, n, tuple(e.astype(int)), 0, 0.35, col, 1, cv2.LINE_AA)
    cv2.putText(im, "head p%+.0f y%+.0f r%+.0f" % tuple(f["head"]), (3, size - 6), 0, 0.42, (0, 0, 0), 1, cv2.LINE_AA)
    return im


def main(take_path, out, pick="6", size=360):
    with open(take_path, encoding="utf-8") as fh:
        take = json.load(fh)
    fr = take["frames"]
    idx = [min(int(float(x) * take["fps"]), len(fr) - 1) for x in pick.split(",")] if "," in pick else \
        np.linspace(0, len(fr) - 1, int(pick)).astype(int)
    want = {i: take["source"].get("start", 0) + i / take["fps"] for i in idx}
    cap, got = cv2.VideoCapture(take["source"]["path"]), {}
    while len(got) < len(want):
        ok, im = cap.read()
        if not ok:
            break
        t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
        for i, w in want.items():
            if i not in got and t >= w - 0.02:
                got[i] = im
    rows = []
    for i in idx:
        im = got.get(i, np.zeros((9, 16, 3), np.uint8))
        vid = cv2.resize(im, (int(im.shape[1] * size / im.shape[0]), size), interpolation=cv2.INTER_AREA)
        cv2.putText(vid, f"frame {i}", (6, 20), 0, 0.6, (0, 255, 255), 2)
        f = fr[i]
        rows.append(np.hstack([vid] + (body_row(np.reshape(f["p"], (75, 3)), f["c"], size) if take["kind"] == "body"
                                       else [face_panel(f, size)])))
    cv2.imwrite(out, np.vstack(rows))


if __name__ == "__main__":
    main(*sys.argv[1:4])
