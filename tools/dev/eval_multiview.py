"""Measures the multi-camera solver against clips whose 3D truth is known (media/groundtruth, see README.txt there).

    <home>\\venv\\Scripts\\python tools\\dev\\eval_multiview.py [--clips steps,dance] [--cams 1,2,3,4] [--variants sync,shift]
                                                  [--no-height] [--json OUT] [--cache DIR] [-v]

Errors are in cm. "rigid" = one rotation and translation for the whole clip, so wrong size and drift count;
"scaled" = the same plus one scale; "pose" = every frame aligned on its own (shape of the pose only). One camera means
`mangomotion offline` as it ships. Detections are cached, so later runs only repeat the solving."""
import argparse
import itertools
import json
import os
import pickle
import sys
import threading
import time
from types import SimpleNamespace

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(ROOT, "Plugins", "MangoMotion", "Content", "Python", "Tracker"))
from mangomotion.body import clean_body, contact_segments  # noqa: E402
from mangomotion.multiview import cams as K, solve as S, tracks as T  # noqa: E402

GT = os.path.join(ROOT, "media", "groundtruth")
SCRATCH = os.path.join(ROOT, "_scratch", "multiview")
BODY = {11: "upperarm_l", 12: "upperarm_r", 13: "lowerarm_l", 14: "lowerarm_r", 15: "hand_l", 16: "hand_r", 23: "thigh_l",
        24: "thigh_r", 25: "calf_l", 26: "calf_r", 27: "foot_l", 28: "foot_r"}
FINGERS = {"thumb": (1, 2, 3), "index": (5, 6, 7), "middle": (9, 10, 11), "ring": (13, 14, 15), "pinky": (17, 18, 19)}
HANDS = {o + i: f"{n}_0{k + 1}_{s}" for o, s in ((33, "l"), (54, "r")) for n, v in FINGERS.items() for k, i in enumerate(v)}
SUBSETS = {1: [(0,)], 2: [(0, 1), (0, 2), (0, 3), (1, 3)], 3: [(0, 1, 2), (0, 1, 3)], 4: [(0, 1, 2, 3)]}


class Truth:
    def __init__(self, clip, root=GT):
        with open(os.path.join(root, clip, "truth.json")) as f:
            d = json.load(f)
        self.fps, self.cams = d["fps"], d["cameras"]
        self.b = {n: i for i, n in enumerate(d["bones"])}
        self.P = np.array([f["p"] for f in d["frames"]], float)
        q = np.array([f["head_forward_quat"] for f in d["frames"]], float)
        from scipy.spatial.transform import Rotation
        H = Rotation.from_quat(q).as_matrix()
        # head bone: +X up, +Y forward. As columns forward, own right, up (UE axes)
        fwd, up = H[:, :, 1], H[:, :, 0]
        self.H = np.stack([fwd, np.cross(up, fwd), up], 2)  # right = up x fwd holds in UE's left-handed axes
        # eye height of VidMH standing straight, from its bone lengths (152.5 cm), over the usual share of the stature
        self.height = 152.5 / .936

    def at(self, s):
        x = np.clip(np.asarray(s) * self.fps, 0, len(self.P) - 1)
        i = np.minimum(x.astype(int), len(self.P) - 2)
        a = x - i
        n = np.round(x).astype(int)
        return self.P[i] * (1 - a)[:, None, None] + self.P[i + 1] * a[:, None, None], self.H[n]

    def joints(self, P, names):
        return P[:, [self.b[n] for n in names]]


def similarity(A, B, scale):
    """s, R, t with s R A + t ~ B over (N,3)."""
    ca, cb = A.mean(0), B.mean(0)
    U, sv, Vt = np.linalg.svd((B - cb).T @ (A - ca))
    D = np.diag([1, 1, np.sign(np.linalg.det(U @ Vt))])
    R = U @ D @ Vt
    s = (sv * np.diag(D)).sum() / ((A - ca) ** 2).sum() if scale else 1.0
    return s, R, cb - s * R @ ca


def head_frames(P):
    """Head axes as the plugin reads them (nose 4 degrees below the ears = level); UE, columns fwd, right, up."""
    mid = (P[:, 7] + P[:, 8]) / 2
    r = P[:, 8] - P[:, 7]
    r /= np.linalg.norm(r, axis=1, keepdims=True)
    f = P[:, 0] - mid
    f -= r * (f * r).sum(1, keepdims=True)
    f /= np.linalg.norm(f, axis=1, keepdims=True)
    u = np.cross(f, r)
    a = np.radians(4)
    f, u = f * np.cos(a) + u * np.sin(a), u * np.cos(a) - f * np.sin(a)
    return np.stack([f, r, u], 2)


def measure(P, conf, s, truth):
    """P (T,75,3) UE cm at truth times s."""
    ok = (s >= 0) & (s <= (len(truth.P) - 1) / truth.fps)
    P, conf, s = P[ok], conf[ok], s[ok]
    G, H = truth.at(s)
    bi, bn = list(BODY), list(BODY.values())
    A, B = P[:, bi], truth.joints(G, bn)
    out = {}
    err = lambda X, Y: np.linalg.norm(X - Y, axis=-1)
    _, R, t = similarity(A.reshape(-1, 3), B.reshape(-1, 3), False)
    e = err(A @ R.T + t, B)
    out["body"], out["body95"] = e.mean(), np.percentile(e, 95)
    out["joints"] = {n: round(float(v), 1) for n, v in zip(bn, e.mean(0))}
    k, R2, t2 = similarity(A.reshape(-1, 3), B.reshape(-1, 3), True)
    e2 = err(k * A @ R2.T + t2, B)
    out["body_scaled"], out["scale_pct"] = e2.mean(), 100 * (1 / k - 1)
    pose = []
    for a, b in zip(A, B):
        q, Rq, tq = similarity(a, b, True)
        pose.append(err(q * a @ Rq.T + tq, b))
    out["pose"] = np.mean(pose)
    # the part of the error that moves: constant landmark offsets of a joint in the body's own direction removed
    f = np.cross(B[:, 7] - B[:, 6], [0, 0, 1.0])
    f /= np.maximum(np.linalg.norm(f, axis=1, keepdims=True), 1e-6)
    F = np.stack([f, np.cross([0, 0, 1.0], f), np.tile([0, 0, 1.0], (len(f), 1))], 1)
    L = np.einsum("tij,tnj->tni", F, A @ R.T + t - B)
    out["body_motion"] = np.linalg.norm(L - np.median(L, 0), axis=-1).mean()
    # feet: ankle and toe base (the toe landmark lies in front of the toe base, so compare the moving part)
    toe = P[:, [31, 32]] @ R.T + t - truth.joints(G, ["ball_l", "ball_r"])
    fe = np.concatenate([e[:, 10:], np.linalg.norm(np.einsum("tij,tnj->tni", F, toe) -
                         np.median(np.einsum("tij,tnj->tni", F, toe), 0), axis=-1)], 1)
    out["feet"], out["feet95"] = fe.mean(), np.percentile(fe, 95)
    # hands: in the world, and finger shape relative to the wrist
    hi, hn = list(HANDS), list(HANDS.values())
    HA, HB = P[:, hi] @ R.T + t, truth.joints(G, hn)
    c = conf[:, hi] > 0
    he = err(HA, HB)
    out["hands"] = he[c].mean() if c.any() else np.nan
    out["hands95"] = np.percentile(he[c], 95) if c.any() else np.nan
    out["hand_seen"] = c.mean()
    fs = []
    for o, w in ((0, "hand_l"), (15, "hand_r")):
        a = HA[:, o:o + 15] - (P[:, [33 if o == 0 else 54]] @ R.T + t)
        b = HB[:, o:o + 15] - truth.joints(G, [w])
        m = c[:, o]
        fs.append(err(a, b)[m].ravel())
    fs = np.concatenate(fs)
    out["fingers"] = fs.mean() if len(fs) else np.nan
    # bone length variation and sliding while the true foot rests
    out["bone_cv"] = np.mean([np.linalg.norm(A[:, a] - A[:, b], axis=1).std() / np.linalg.norm(A[:, a] - A[:, b], axis=1).mean()
                              for a, b in ((0, 2), (2, 4), (1, 3), (3, 5), (6, 8), (8, 10), (7, 9), (9, 11))]) * 100
    sl, ts = [], []
    fps = 1 / np.median(np.diff(s))
    for j, n in ((31, "ball_l"), (32, "ball_r")):
        g = truth.joints(G, [n])[:, 0]
        v = np.linalg.norm(np.gradient(g, axis=0), axis=1) * fps
        still = v < 6
        q = np.linalg.norm(np.gradient(P[:, j], axis=0)[:, :2], axis=1) * fps
        sl.append(q[still]), ts.append(v[still])
    out["slide"] = np.concatenate(sl).mean() if sum(map(len, sl)) >= 10 else np.nan  # else the true feet never rest
    a = P[2:] - 2 * P[1:-1] + P[:-2]
    g2 = truth.joints(G[2:] - 2 * G[1:-1] + G[:-2], bn)
    out["jitter"] = np.linalg.norm(a[:, bi] - g2, axis=-1).mean() * fps ** 2 / 100
    # head: angle to the true head, and the nod (pitch) part of it
    Hh = head_frames(P @ R.T)
    out["head"] = K.angle_between(Hh, H).mean()
    pitch = lambda M: np.degrees(np.arcsin(np.clip(M[:, 2, 0], -1, 1)))
    out["head_pitch"] = (pitch(Hh) - pitch(H)).mean()
    out["floor_tilt"] = np.degrees(np.arccos(np.clip(R[2, 2], -1, 1)))
    out["align"] = (R, t)
    return out


def camera_errors(res, ids, truth, starts, R, t):
    """Focal length %, camera direction degrees, position cm, clock ms (worst camera)."""
    f, a, p, o = [], [], [], []
    base = [c.off - starts[i] for c, i in zip(res.cams, ids)]
    for c, i in zip(res.cams, ids):
        g = truth.cams[i]
        Rg, tg = np.array(g["R"]).reshape(3, 3), np.array(g["t"])
        f.append(abs(100 * (c.f / g["f"] - 1)))
        a.append(K.angle_between((c.R @ K.FLIP) @ R.T, Rg))
        p.append(np.linalg.norm(R @ (K.FLIP @ c.center) + t - (-Rg.T @ tg)))
        tm = .5 * len(truth.P) / truth.fps
        o.append(1000 * (c.session_time(tm - starts[i]) - tm))
    o = np.array(o) - np.median(o)
    return {"f_pct": max(f), "cam_deg": max(a), "cam_cm": max(p), "clock_ms": np.abs(o).max()}


_rt = None


def detections(path, cache):
    """watch() results of one video with every model on, cached."""
    global _rt
    key = os.path.join(cache, "_".join(path.replace("\\", "/").split("/")[-2:]) + ".pkl")
    if os.path.exists(key) and os.path.getmtime(key) > os.path.getmtime(path):
        with open(key, "rb") as f:
            return pickle.load(f)
    from mangomotion.offline import VideoReader
    from mangomotion.rtmw3d import Rtmw3d
    if _rt is None:
        _rt = Rtmw3d()
    w = T.Watcher(_rt, mp_every=0)
    r = VideoReader(path)
    raw = T.watch(r, w)
    w.close()
    os.makedirs(cache, exist_ok=True)
    with open(key, "wb") as f:
        pickle.dump((raw, r.width, r.height), f)
    return raw, r.width, r.height


def vary(name, raw, k):
    """(frames of camera k, true session time of its first frame, clock drift it was given)"""
    rng = np.random.default_rng(10 + k)
    if name == "sync" or name.startswith("video:"):
        return raw, 0.0
    n = len(raw)
    if name == "shift":              # every camera starts somewhere else
        a = [0, 13, 7, 21][k]
        return _retime(raw[a:]), a / 30
    if name == "drop":               # starts differ, a tenth of the frames is lost, capture times wobble
        a = [5, 0, 17, 9][k]
        q = raw[a:]
        keep = rng.random(len(q)) > .1
        keep[0] = True
        return _retime([r for r, m in zip(q, keep) if m]), a / 30
    if name == "rates":              # 30, 15, 10 and 30 frames per second
        a, d = [0, 4, 9, 14][k], [1, 2, 3, 1][k]
        return _retime(raw[a::d]), a / 30
    if name == "badcam":             # the last camera films something else: its detections are scrambled in time
        q = _retime(raw)
        if k == 3:
            m = np.roll(np.arange(n)[::-1], n // 3)
            q = [{**raw[j], "t": raw[i]["t"]} for i, j in enumerate(m)]
        return q, 0.0
    if name == "bump":               # camera 2 is knocked at 60 % of the clip: the picture shifts and turns a little
        if k == 1:
            c, s = np.cos(.04), np.sin(.04)
            M = np.array([[c, -s], [s, c]])
            mv = lambda uv: (uv - [640, 360]) @ M.T + [640 + 45, 360 - 25]
            q = []
            for i, r in enumerate(raw):
                r = dict(r)
                if i > .6 * n:
                    if r.get("rt"):
                        r["rt"] = (mv(r["rt"][0]), *r["rt"][1:])
                    r["hands"] = [None if h is None else (h[0], h[1], mv(h[2])) for h in r["hands"]]
                q.append(r)
            return q, 0.0
        return raw, 0.0
    raise SystemExit(f"unknown variant {name}")


def _retime(raw):
    t0 = raw[0]["t"]
    return [{**r, "t": r["t"] - t0} for r in raw]


def run_multi(clip, truth, ids, variant, cache, height, source="auto", verbose=False, folder=None, known=None):
    views, starts = [], {}
    for i in ids:
        raw, w, h = detections(os.path.join(folder or os.path.join(GT, clip), f"cam{i + 1}.mp4"), cache)
        raw, starts[i] = vary(variant, raw, i)
        exact = variant == "sync"
        views.append(S.View(f"cam{i + 1}", f"cam{i + 1}", T.to_track(raw, w, h, source=source), w, h,
                            0.0 if exact else None, .01 if exact else None))
    t = time.time()
    res = S.solve(views, 30.0, height, known, log=print if verbose else lambda m: None)
    used = [int(c[3:]) - 1 for c in res.owner]
    grid = res.t0 + np.arange(len(res.P)) / 30.0
    s = np.median([c.file_time(grid) + starts[i] for c, i in zip(res.cams, used)], 0)
    m = measure(res.P, res.conf, s, truth)
    R, tt = m.pop("align")
    m.update(camera_errors(res, used, truth, starts, R, tt))
    m["seconds"], m["used"] = time.time() - t, sorted(set(used))
    m["reproj"] = max(v.reproj_px for v in views)
    m["stats"] = res.stats
    return m, res


def run_single(clip, truth, i, cache, height):
    raw, w, h = detections(os.path.join(GT, clip, f"cam{i + 1}.mp4"), cache)
    frames, _ = clean_body([{"t": r["t"], "pose": r.get("mp"), "left": None, "right": None} |
                            _single_hands(r, w, h) for r in raw], 30.0, w, h, performer_height=height)
    P = np.array([f["p"] for f in frames]).reshape(-1, 75, 3)
    m = measure(P, np.array([f["c"] for f in frames]), np.arange(len(P)) / 30, truth)
    m.pop("align")
    return m, P


def _single_hands(r, w, h):
    return {"left": r["hands"][0], "right": r["hands"][1], "face": r["face"]}


COLS = ["body", "body95", "body_scaled", "pose", "body_motion", "hands", "hands95", "fingers", "feet", "feet95", "slide",
        "bone_cv", "jitter", "head", "head_pitch", "scale_pct", "f_pct", "cam_deg", "cam_cm", "clock_ms"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--clips", default="steps,dance,signing,walk")
    ap.add_argument("--cams", default="1,2,3,4")
    ap.add_argument("--variants", default="sync,shift")
    ap.add_argument("--source", default="auto", help="auto = RTMW3D with MediaPipe hands, or mediapipe")
    ap.add_argument("--no-height", action="store_true")
    ap.add_argument("--cache", default=os.path.join(SCRATCH, "cache"))
    ap.add_argument("--json")
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    rows = []
    print(f"{'clip':8} {'variant':7} {'cams':5}" + "".join(f"{c[:9]:>10}" for c in COLS))
    for clip in a.clips.split(","):
        truth = Truth(clip)
        H = None if a.no_height else truth.height
        for n in map(int, a.cams.split(",")):
            for variant in (["sync"] if n == 1 else a.variants.split(",")):
                for ids in SUBSETS[n]:
                    name = "".join(str(i + 1) for i in ids)
                    try:
                        m = run_single(clip, truth, ids[0], a.cache, H)[0] if n == 1 else \
                            run_multi(clip, truth, ids, variant, a.cache, H, a.source, a.v)[0]
                    except S.Refused as e:
                        print(f"{clip:8} {variant:7} {name:5} refused: {e}")
                        rows.append({"clip": clip, "variant": variant, "n": n, "cams": name, "refused": str(e)})
                        continue
                    rows.append({"clip": clip, "variant": variant, "n": n, "cams": name, **m})
                    print(f"{clip:8} {variant:7} {name:5}" + "".join(f"{m.get(c, float('nan')):10.2f}" for c in COLS) +
                          ("" if n == 1 or len(m["used"]) == n else f"  used {m['used']}"), flush=True)
    print("\nmean over clips")
    for variant in dict.fromkeys(r["variant"] for r in rows):
        for n in sorted({r["n"] for r in rows}):
            q = [r for r in rows if r["n"] == n and r["variant"] == variant and "refused" not in r]
            if q:
                print(f"{'all':8} {variant:7} {n:<5}" + "".join(
                    f"{np.nanmean([abs(r[c]) if c in ('head_pitch', 'scale_pct') else r[c] for r in q]) if c in q[0] else np.nan:10.2f}"
                    for c in COLS))
    if a.json:
        with open(a.json, "w") as f:
            json.dump(rows, f, indent=1, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o))


if __name__ == "__main__":
    main()
