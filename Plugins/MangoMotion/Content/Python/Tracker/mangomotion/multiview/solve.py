# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Tracks of several cameras -> cameras, clocks and one clean 3D performance."""
from dataclasses import dataclass, field

import numpy as np
from scipy.ndimage import gaussian_filter1d, maximum_filter1d

from .. import geometry as G
from ..body import contact_segments, lock_feet, sliding
from ..schema import LH, RH
from . import calibrate as C
from . import cams as K
from . import fuse, head, swaps, sync, world
from .cams import Camera, Track

WORST_FIT, WORST_ERROR = 1.8, .03  # beyond these the views do not show the same thing
MISFIT = .02  # of the body size: a camera this far off, while the others agree, was placed wrongly
LOCK_REACH = 4.0  # cm; feet are measured to about 2-3 cm, so a foot further from its anchor has moved


class Refused(RuntimeError):
    """The footage cannot be solved; the message is meant for the user."""


FOV0 = 66.0          # long side: phones film video at 60-72 degrees, webcams at 60-78
LOGF_SIG = 0.03      # small on purpose: the 2D errors are correlated in time, so the data claims too much certainty
# joints of the body solve; the other landmarks (eye corners, mouth) come from the head pose
SET = np.array([0, 2, 5, 7, 8, *range(11, 33)])
POS = {int(j): i for i, j in enumerate(SET)}
SIG = {0: .8, 2: .8, 5: .8, 7: 1.1, 8: 1.1, 11: 1.3, 12: 1.3, 23: 1.7, 24: 1.7, 25: 1.2, 26: 1.2, 29: 1.1, 30: 1.1,
       31: 1.1, 32: 1.1}
ACC = {0: 1500, 2: 1500, 5: 1500, 7: 1500, 8: 1500, 11: 1200, 12: 1200, 13: 2500, 14: 2500, 15: 4000, 16: 4000, 23: 900,
       24: 900, 25: 2500, 26: 2500, 27: 3000, 28: 3000, 29: 3000, 30: 3000, 31: 3000, 32: 3000}
# (left bone, right bone, softness): both sides get the same length
RIGID = [((11, 13), (12, 14), 1), ((13, 15), (14, 16), 1), ((23, 25), (24, 26), 1), ((25, 27), (26, 28), 1),
         ((23, 24), None, 1.5), ((11, 12), None, 4), ((27, 29), (28, 30), 1), ((27, 31), (28, 32), 1),
         ((29, 31), (30, 32), 1), ((2, 5), None, 1), ((7, 8), None, 1.5), ((0, 2), (0, 5), 1), ((0, 7), (0, 8), 1.5),
         ((2, 7), (5, 8), 1.5), ((15, 17), (16, 18), 2), ((15, 19), (16, 20), 2), ((15, 21), (16, 22), 2),
         ((17, 19), (18, 20), 2), ((11, 23), (12, 24), 8), ((11, 7), (12, 8), 12)]
BODY_BONES = [(POS[p[0]], POS[p[1]], r[2]) for r in RIGID for p in r[:2] if p]
BODY_GROUP = np.array([k for k, r in enumerate(RIGID) for p in r[:2] if p])
CHAIN = [(11, 13), (13, 15), (12, 14), (14, 16), (23, 25), (25, 27), (24, 26), (26, 28), (23, 24), (11, 12), (27, 31),
         (28, 32), (27, 29), (28, 30), (11, 23), (12, 24), (0, 7), (0, 8), (7, 11), (8, 12), (15, 17), (15, 19), (15, 21),
         (16, 18), (16, 20), (16, 22), (0, 2), (0, 5)]


@dataclass
class View:
    """One physical camera and what became of it."""
    id: str
    label: str
    track: Track
    w: int
    h: int
    start: float = None
    unc: float = None
    used: bool = True
    note: str = ""
    err: float = 0.0        # median reprojection error as a share of the person's size in the picture
    noise: float = 1.0
    coverage: float = 0.0
    reproj_px: float = 0.0
    moved: list = field(default_factory=list)


def _bundle_all(tracks, cams, s, prior, noise=None, ref=0, iters=30, **kw):
    """Bundle adjustment from given cameras. Returns cams, X, L, info."""
    sizes = [C.person_size(t) for t in tracks]
    obs = C.Obs(tracks, sizes, C.JOINTS, C.JSIG, noise)
    X = C.initial_points(obs, cams, s, tracks)
    return C.bundle(obs, cams, s, X, C.lengths_from(X), prior, ref, iters=iters, **kw)


def _errors(info, tracks, cams, s):
    """Median reprojection error per camera as a share of the person's size, over confident joints."""
    out = []
    for i, (t, c) in enumerate(zip(tracks, cams)):
        size = np.interp(c.file_time(s), t.t, C.person_size(t))[:, None]
        w = info["w"][i]
        ok = w > .3 * np.median(w[w > 0]) if (w > 0).any() else w > 0
        out.append(float(np.median((info["res"][i] / size)[ok])) if ok.sum() > 20 else 1.0)
    return np.array(out)


def _prior(cams, off_sig):
    return C.Prior([G.focal_px(c.w, c.h, FOV0) for c in cams], [LOGF_SIG * 6 ** .5] * len(cams), [c.off for c in cams],
                   off_sig)


class Starter:
    """Finds clocks and poses from nothing: the best pair of cameras first, then one camera at a time."""

    def __init__(self, views, audio, log):
        self.v, self.tr, self.log, self.audio = views, [v.track for v in views], log, audio or {}
        self.D = [sync.descriptor(t) for t in self.tr]
        self.first = [t.t[0] for t in self.tr]
        self.curves, self.cache = {}, {}

    def camera(self, i, off=0.0):
        v = self.v[i]
        return Camera(v.w, v.h, G.focal_px(v.w, v.h, FOV0), off=off)

    def prior(self, i, off_i, j):
        """Expected offset of camera j and its uncertainty, given camera i, from the clocks and the sound."""
        a, b = self.v[i], self.v[j]
        p = w = None
        if a.start is not None and b.start is not None:
            p, w = off_i + b.start - a.start, .06 + 3.5 * np.hypot(a.unc or .05, b.unc or .05)
        lag = self.audio.get((i, j))
        if lag is None and (j, i) in self.audio:
            lag = -self.audio[(j, i)]
        if lag is not None and (p is None or abs(off_i + lag - p) < w + .1):
            return off_i + lag, .1, True
        return p, w, False

    def curve(self, i, j):
        if (i, j) not in self.curves:
            self.curves[(i, j)] = sync.offset_curve(self.D, self.first, i, j)
        return self.curves[(i, j)]

    def score(self, info, cams, idx, s):
        """Fit per observation; short overlaps are easy to fit by accident and count as worse."""
        tr = [self.tr[i] for i in idx]
        a = sorted(c.session_time(t.t[0]) for c, t in zip(cams, tr))[1]
        b = sorted(c.session_time(t.t[-1]) for c, t in zip(cams, tr))[-2]
        short = min(t.t[-1] - t.t[0] for t in tr)
        return info["cost"] * (1 + 1.5 * np.exp(-max(b - a, 0) / max(.35 * short, .1)))

    def times(self, idx, cams, n):
        s = C.pick_frames([self.tr[i] for i in idx], cams, n)
        for c in cams:
            c.mid = float(s.mean()) if len(s) else 0.0
        return s if len(s) >= 15 else None

    def adjust(self, idx, cams, s, iters=15):
        tr = [self.tr[i] for i in idx]
        c, X, L, info = _bundle_all(tr, cams, s, _prior(cams, [.06] * len(cams)), iters=iters)
        return self.score(info, c, idx, s), c, _errors(info, tr, c, s)

    @staticmethod
    def clear(scores):
        """Is the best attempt so good, or so much better than the rest, that trying on is pointless?"""
        s = sorted(scores)
        return s[0] < .45 or (len(s) > 2 and s[0] < .9 and s[0] < .5 * s[len(s) // 2])

    def pair(self, i, j):
        """Best (score, cameras, errors) for two cameras, or None."""
        p, w, heard = self.prior(i, 0.0, j)
        best, tried = None, []
        for n, (o, sc) in enumerate(sync.candidates([self.curve(i, j)], p, w, 3 if p is not None else 10)):
            cams = [self.camera(i), self.camera(j, o)]
            s = self.times([i, j], cams, 60)
            if s is None:
                continue
            A, B = (C.root_positions(self.tr[k], c, s) for k, c in zip((i, j), cams))
            for mirror in (False, True):
                R, t, q = C.pair_pose(*A, *B, mirror)  # x_i = R x_j + t
                cs = [c.copy() for c in cams]
                cs[1].R, cs[1].t = R.T, -R.T @ t
                r = self.adjust([i, j], cs, s)
                if best is None or r[0] < best[0]:
                    best = r
                if best[0] < .8:
                    break
            tried.append(r[0])
            if self.clear(tried):
                break
        return best

    def attach(self, idx, cams, k):
        """Best (score, cameras with k added last, errors), or None."""
        # what the solved cameras know in 3D is a better yardstick than any single picture
        tr = [self.tr[i] for i in idx]
        t0 = sorted(c.session_time(t.t[0]) for c, t in zip(cams, tr))[1]
        t1 = sorted(c.session_time(t.t[-1]) for c, t in zip(cams, tr))[-2]
        g = np.arange(t0, t1, 1 / 30)
        if len(g) < 30:
            return None
        obs = C.Obs(tr, [C.person_size(t) for t in tr], np.arange(33), np.ones(33))
        uv, _, w = obs.at(cams, g)
        X, good = fuse.start_points(cams, uv, w, [])
        ok = good[:, C.CORE].sum(1) >= 10
        solid = Track(g, uv[0], w[0], X / 100, ok)
        d = sync.descriptor(solid)
        lag, sc = sync.correlate(*d, *self.D[k])
        curves = [(lag + g[0] - self.first[k], sc), (lag + g[0] - self.first[k], sc)]
        curves += [(x + c.off, y) for i, c in zip(idx, cams) for x, y in [self.curve(i, k)]]
        pri = [self.prior(i, c.off, k) for i, c in zip(idx, cams)]
        heard = [p for p in pri if p[2]] or [p for p in pri if p[0] is not None]
        p = float(np.median([q[0] for q in heard])) if heard else None
        best, tried = None, []
        for o, _ in sync.candidates(curves, p, heard[0][1] if heard else None, 3 if heard else 8):
            new = self.camera(k, o)
            cs = [c.copy() for c in cams] + [new]
            s = self.times(idx + [k], cs, 70)
            if s is None:
                continue
            B = C.root_positions(self.tr[k], new, s)
            n = np.clip(np.round((s - g[0]) * 30).astype(int), 0, len(g) - 1)
            have = ok[n] & (np.abs(g[n] - s) < .05)
            for mirror in (False, True):
                R, t, q = C.pair_pose(X[n], have, *B, mirror)  # x_ref = R x_k + t
                new.R, new.t = R.T, -R.T @ t
                r = self.adjust(idx + [k], cs, s)
                if best is None or r[0] < best[0]:
                    best = r
                if best[0] < .8:
                    break
            tried.append(r[0])
            if self.clear(tried):
                break
        return best

    def run(self):
        n = len(self.v)
        pairs = []
        for i in range(n):
            for j in range(i + 1, n):
                r = self.pair(i, j)
                if r:
                    pairs.append((r[0], i, j, r))
                    self.log(f"pair {self.v[i].id} {self.v[j].id}: score {r[0]:.2f}, offset {r[1][1].off - r[1][0].off:.3f} s")
        if not pairs:
            return None
        pairs.sort(key=lambda p: p[0])
        best = None
        for sc, i, j, r in pairs[:3]:
            idx, (score, cams, err) = [i, j], r
            left = [k for k in range(n) if k not in idx]
            while left:
                trials = [(self.attach(idx, cams, k), k) for k in left]
                trials = [(t, k) for t, k in trials if t and t[0] < min(max(1.2, 1.6 * score), WORST_FIT) and t[2][-1] < .025]
                if not trials:
                    break
                t, k = min(trials, key=lambda e: e[0][0])
                score, cams, err = t
                idx.append(k)
                left.remove(k)
                self.log(f"added {self.v[k].id}: score {score:.2f}")
            # a set that would be refused never beats one that fits, however many cameras it has
            fits = lambda c, e: c <= WORST_FIT and e.max() <= WORST_ERROR
            if best is None or (fits(score, err), len(idx), -score) > (fits(best[1], best[3]), len(best[0]), -best[1]):
                best = (idx, score, cams, err)
            if not left:
                break
        return best


def calibrate_views(views, audio=None, log=lambda m: None):
    """Offsets, poses and focal lengths. Marks cameras that do not fit as unused. Returns ([Camera], indices)."""
    r = Starter(views, audio, log).run()
    if r is None:
        raise Refused("The cameras hardly ever see the performer at the same moment. Check that all videos are of the same "
                      "recording and that the whole body is in view of at least two cameras.")
    idx, score, cams, err = r
    log(f"cameras {[views[i].id for i in idx]} score {score:.2f} error {np.round(err * 100, 2)} %")
    if score > WORST_FIT or err.max() > WORST_ERROR:
        raise Refused("The camera views do not fit together. Check that all videos show the same performance and that the "
                      "cameras stood still, and let the performer walk around and move arms and legs for at least 10 seconds.")
    order = np.argsort(idx)
    idx, cams, err = [idx[k] for k in order], [cams[k] for k in order], err[order]
    for i, v in enumerate(views):
        if i not in idx:
            v.used, v.note = False, "its picture does not fit the other cameras"
    for i, e in zip(idx, err):
        views[i].err = float(e)
    return cams, idx


def refine_cameras(views, idx, cams, log):
    """Second, larger adjustment: with swaps repaired, noisy cameras given less say, moved cameras split."""
    tr = [views[i].track for i in idx]
    s = C.pick_frames(tr, cams, 260)
    for c in cams:  # keep the clocks, move the reference time of the drift
        new = float(s.mean())
        c.off += c.drift * (new - c.mid)
        c.mid = new
    e = np.array([views[i].err for i in idx])
    noise = np.clip(e / max(np.median(e), 1e-4), .8, 4)
    cams, X, L, info = _bundle_all(tr, cams, s, _prior(cams, [.05] * len(cams)), noise, ref=_anchor(cams, tr))
    e = _errors(info, tr, cams, s)
    for v, x, nz in zip([views[i] for i in idx], e, noise):
        v.err, v.noise = float(x), float(nz)
    log(f"refined: error {np.round(e * 100, 2)} % cost {info['cost']:.2f} f {[round(c.f) for c in cams]} drift "
        f"{[round(c.drift * 1e6) for c in cams]} ppm")
    return cams, s, info


def _anchor(cams, tracks):
    return int(np.argmax([t.c[:, C.JOINTS].mean() for t in tracks]))


def find_bump(tracks, cams, grid, obs):
    """(camera, time) of a camera that shows a lasting jump against the others, or None."""
    uv, _, w = obs.at(cams, grid)
    n = len(cams)
    best = None
    fps = 1 / (grid[1] - grid[0])
    size = np.array([np.interp(c.file_time(grid), t.t, C.person_size(t)) for t, c in zip(tracks, cams)])
    for k in range(n):
        if n > 2:
            w2 = w.copy()
            w2[k] = 0
            X, ok = K.triangulate(cams, uv, w2)
        else:
            X, ok = K.triangulate(cams, uv, w)
        d = (uv[k] - cams[k].project(X)) / size[k][:, None, None]
        m = ok & (w[k] > 0)
        have = m.sum(1) >= 6
        if have.sum() < 3 * fps:
            continue
        f = np.flatnonzero(have)
        med = np.array([np.median(d[i][m[i]], axis=0) for i in f])
        win = int(1.0 * fps)
        if len(f) < 2 * win + 2:
            continue
        # best split into two constant offsets
        cs = np.cumsum(np.concatenate([np.zeros((1, 2)), med]), 0)
        cq = np.cumsum(np.concatenate([[0], (med ** 2).sum(1)]))
        N = len(f)
        a = np.arange(win, N - win)
        sse = cq[-1] - (cs[a] ** 2).sum(1) / a - ((cs[-1] - cs[a]) ** 2).sum(1) / (N - a)
        i = a[int(np.argmin(sse))]
        step = np.linalg.norm(np.median(med[:i], 0) - np.median(med[i:], 0))
        whole = cq[-1] - (cs[-1] ** 2).sum() / N
        # it has to be sudden, too: slowly growing errors are something else
        near = np.linalg.norm(np.median(med[max(i - win // 2, 0):max(i - 2, 1)], 0) - np.median(med[i + 2:i + win // 2], 0))
        if step > .02 and near > .6 * step and sse.min() < .4 * whole:
            if best is None or step > best[2]:
                best = (k, float(grid[f[i]]), step)
    return best


def rescue(body, idx, cams, noise, grid, audio, log):
    """A camera that was left out may only have been knocked over halfway: try to place it on half of its clip.
    Returns (index in body, camera) or None; the caller then looks for the moment it moved."""
    for k, v in enumerate(body):
        if k in idx or len(idx) >= 6 or v.track.t[-1] - v.track.t[0] < 5:
            continue
        halves = split_track(v.track, float(v.track.t[0] + v.track.t[-1]) / 2)
        for part in halves:
            st = Starter(body, audio, log)
            st.tr[k] = part
            st.D[k] = sync.descriptor(part)
            r = st.attach(list(idx), cams, k)
            if r is None or r[0] > 1.2 or r[2][-1] > .02:
                continue
            new = r[1][-1]
            tr = [body[i].track for i in idx] + [v.track]
            obs = C.Obs(tr, [C.person_size(t) for t in tr], C.JOINTS, C.JSIG)
            # the common adjustment moved everything a little; the pose is refined later together with the others
            b = find_bump(tr, r[1], grid, obs)
            if b and b[0] == len(idx):
                return k, new, r[1][:-1]
    return None


def split_track(t, tf):
    """Two tracks with the same frames, one blind after file time tf and one before it."""
    out = []
    for keep in (t.t < tf - .12, t.t > tf + .12):
        n = Track(t.t, t.uv, t.c * keep[:, None], t.world, t.world_ok & keep)
        for a in ("hand3", "handc", "face68", "facec", "face", "frontal"):
            if hasattr(t, a):
                setattr(n, a, getattr(t, a))
        if hasattr(t, "handc"):
            n.handc, n.facec = t.handc * keep[:, None], t.facec * keep[:, None]
        n.keep = keep
        out.append(n)
    return out


def hide_backs(tracks, cams, grid):
    """Detectors paint a frontal face on the back of a head. Views from behind lose their say about the face."""
    ids = np.array([11, 12, 23, 24])
    obs = C.Obs(tracks, [C.person_size(t) for t in tracks], ids, np.ones(4))
    uv, _, w = obs.at(cams, grid)
    X, ok = fuse.start_points(cams, uv, w, [])
    if ok.all(1).sum() < 3:
        return
    lr = X[:, 0] - X[:, 1] + X[:, 2] - X[:, 3]
    up = (X[:, 0] + X[:, 1] - X[:, 2] - X[:, 3]) / 2
    f = np.cross(lr, up)
    f = gaussian_filter1d(f, 3, axis=0, mode="nearest")
    f /= np.maximum(np.linalg.norm(f, axis=1, keepdims=True), 1e-6)
    neck = X[:, :2].mean(1)
    for t, c in zip(tracks, cams):
        d = c.center - neck
        cos = (f * d).sum(1) / np.maximum(np.linalg.norm(d, axis=1), 1e-6)
        g = np.interp(c.session_time(t.t), grid, np.clip((cos + .7) / .4, 0, 1))  # the head turns up to 80 degrees
        t.c[:, :7] *= g[:, None]
        t.c[:, 9:11] *= g[:, None]
        t._vel = None
        if hasattr(t, "facec"):
            t.facec = t.facec * g[:, None]
            t.frontal = t.frontal * g


def body_guess(tracks, cams, grid):
    """Each camera's own 3D idea of the pose, turned into the common frame: vectors for CHAIN and full points."""
    rel, pts = [], []
    for t, c in zip(tracks, cams):
        W, near = t.sample_nearest(c.file_time(grid), t.world)
        ok, _ = t.sample_nearest(c.file_time(grid), t.world_ok)
        rel.append(((W * 100) @ c.R, near & ok))
    for i, (t, c) in enumerate(zip(tracks, cams)):
        P, ok = C.root_positions(t, c, grid)
        pts.append(((P - c.t) @ c.R, ok))
    return rel, pts


def fuse_body(tracks, cams, noise, grid, fps):
    """Smooth constant-bone-length joints (T,33,3) in the frame of the cameras, information and view count."""
    sizes = [C.person_size(t) for t in tracks]
    obs = C.Obs(tracks, sizes, SET, [SIG.get(int(j), 1.0) for j in SET], noise)
    uv, _, w = obs.at(cams, grid)
    rel, pts = body_guess(tracks, cams, grid)
    X, good = fuse.start_points(cams, uv, w, [(p[:, SET], np.repeat(ok[:, None], len(SET), 1)) for p, ok in pts])
    acc = np.array([ACC.get(int(j), 4000) for j in SET], float)

    def lengths(X, use):
        n = np.linalg.norm(X[:, [b[0] for b in BODY_BONES]] - X[:, [b[1] for b in BODY_BONES]], axis=-1)
        n = np.where(use[:, [b[0] for b in BODY_BONES]] & use[:, [b[1] for b in BODY_BONES]], n, np.nan)
        out = np.zeros(len(BODY_BONES))
        for g in range(len(RIGID)):
            v = n[:, BODY_GROUP == g]
            v = v[np.isfinite(v)]
            if len(v) < 5:
                v = np.linalg.norm(X[:, [b[0] for b in BODY_BONES]] - X[:, [b[1] for b in BODY_BONES]], axis=-1)[:, BODY_GROUP == g]
            out[BODY_GROUP == g] = np.median(v)
        return out
    strong = (w > .25 * np.median(w[w > 0])).sum(0) >= 2
    L = lengths(X, good & strong)
    # scale of the single-camera 3D relative to the calibrated frame
    vecs = []
    for a, b in CHAIN:
        num, den = np.zeros((len(grid), 3)), np.zeros(len(grid))
        for (W, ok), wi in zip(rel, w):
            k = ok * np.minimum(wi[:, POS[a]], wi[:, POS[b]]) / np.median(w[w > 0])
            num += (W[:, a] - W[:, b]) * k[:, None]
            den += k
        v = num / np.maximum(den, 1e-9)[:, None]
        vecs.append((a, b, v, den))
    s = np.median([np.median(np.linalg.norm(X[:, POS[a]] - X[:, POS[b]], axis=1)) /
                   max(np.median(np.linalg.norm(v, axis=1)), 1e-6) for a, b, v, _ in vecs[:8]])
    views = (w > .25 * np.median(w[w > 0])).sum(0)
    rp = []
    for a, b, v, den in vecs:
        lone = np.minimum(views[:, POS[a]], views[:, POS[b]]) < 2
        sig = np.where(lone, 7.0, 14.0)
        v = gaussian_filter1d(v * s, .05 * fps, axis=0, mode="nearest")
        rp.append((POS[a], POS[b], v, (den > 0) / sig ** 2 + 1e-6))
    X, info, _ = fuse.lsq_long(uv, w, cams, X, BODY_BONES, L, fps, acc, rp, iters=4, bone_sig=2.5)
    L = lengths(X, good & strong)
    X, info, _ = fuse.lsq_long(uv, w, cams, X, BODY_BONES, L, fps, acc, rp, iters=5)
    P = np.zeros((len(grid), 33, 3))
    P[:, SET] = X
    P[:, [1, 3]], P[:, [4, 6]] = P[:, [2]], P[:, [5]]
    P[:, [9, 10]] = P[:, [0]]
    I = np.zeros((len(grid), 33, 3, 3))
    I[:, SET] = info
    I[:, [1, 3]], I[:, [4, 6]], I[:, [9, 10]] = I[:, [2]], I[:, [5]], I[:, [0]]
    return P, I, uv, w


HAND_RATIO = np.array([4.6, 3.6, 3.2, 2.7, 9.0, 4.2, 2.5, 2.2, 8.9, 4.7, 2.9, 2.4, 8.4, 4.3, 2.8, 2.4, 8.0, 3.4, 2.1, 2.1])
PALM = [4, 8, 12, 16]


def fuse_hands(tracks, cams, noise, grid, fps, wrists, forearm):
    """[(H (T,21,3), conf (T,))] for left and right, in the frame of the cameras."""
    sizes = [C.person_size(t) for t in tracks]
    data, ratio = [], []
    for k, o in enumerate((LH, RH)):
        js = np.arange(o, o + 21)
        obs = C.Obs(tracks, sizes, js, np.full(21, .7), noise)
        uv, _, w = obs.at(cams, grid)
        vec, den = np.zeros((len(grid), 21, 3)), np.zeros(len(grid))
        for t, c in zip(tracks, cams):
            tf = c.file_time(grid)
            H, near = t.sample_nearest(tf, t.hand3[:, k])
            q, _ = t.sample_nearest(tf, t.handc[:, k])
            q = q * near
            vec += (H * 100 @ c.R) * q[:, None, None]
            den += q
        vec /= np.maximum(den, 1e-9)[:, None, None]
        data.append((uv, w, vec, den))
        if (den > .3).sum() > 5:
            ratio.append(G.hand_lengths(vec[den > .3]))
    # finger lengths: shape from the hand model (triangulated fingers are too noisy and would come out too long)
    shape = np.mean([r / r[PALM].sum() for r in ratio], 0) if ratio else HAND_RATIO / HAND_RATIO[PALM].sum()
    shape = .5 * shape + .5 * HAND_RATIO / HAND_RATIO[PALM].sum()
    guess = 34.3 * forearm / 25.0
    out, palm = [], []
    starts = []
    for k, (uv, w, vec, den) in enumerate(data):
        X, good = fuse.start_points(cams, uv, w, [])
        far = np.linalg.norm(X - wrists[k][:, None], axis=-1) > 30
        good &= ~far
        starts.append((X, good))
        for bi in PALM:
            a, b = G.HAND_BONES[bi]
            m = good[:, a] & good[:, b]
            if m.sum() > 10:
                palm.append(np.median(np.linalg.norm(X[m, a] - X[m, b], axis=1)) / (shape[bi] * guess))
    size = guess * float(np.clip(np.median(palm), .85, 1.2)) if palm else guess
    lens = shape * size
    bones = [(a, b, 1.0) for a, b in G.HAND_BONES] + [(5, 9, 1.5), (9, 13, 1.5), (13, 17, 1.5), (5, 17, 2.)]
    knuck = np.array([.25, .24, .22, .62]) * lens[4]
    all_len = np.concatenate([lens, knuck])
    for k, (uv, w, vec, den) in enumerate(data):
        X, good = starts[k]
        # where nothing was triangulated start from the model's shape on the body wrist
        from ..filters import interpolate_gaps
        shape3 = interpolate_gaps(vec, den > 0) if (den > 0).any() else np.zeros((len(grid), 21, 3))
        X = np.where(good[..., None], X, wrists[k][:, None] + shape3)
        if not (den > 0).any() and good.sum() < 21:
            out.append((X, np.zeros(len(grid))))
            continue
        ds = max(np.median(np.linalg.norm(shape3[:, 9], axis=1)), 1e-3)
        v = gaussian_filter1d(shape3 * lens[8] / ds, .04 * fps, axis=0, mode="nearest")
        near = maximum_filter1d((den > 0).astype(float), int(.3 * fps) | 1, mode="nearest")
        rp = [(b, a, v[:, b] - v[:, a], near * np.clip(den, .3, 2) / 1.6 ** 2 + 1e-5) for a, b in G.HAND_BONES]
        X, info, _ = fuse.lsq_long(uv, w, cams, X, bones, all_len, fps, np.full(21, 2500.0), rp,
                                   (0, wrists[k], np.full(len(grid), 1 / .8 ** 2)), iters=8, bone_sig=.25)
        X = G.apply_hand_lengths(X, lens)
        ev = np.linalg.eigvalsh(info + np.eye(3) * 1e-6)
        sig = 1 / np.sqrt(np.median(ev[:, :, 0], axis=1))
        flat = 1 / np.sqrt(np.median(ev[:, :, 1], axis=1))
        conf = np.clip(1.1 - sig / 3, 0, 1)
        conf = np.maximum(conf, np.clip(den, 0, 1) * .5 * (flat < 3))
        conf = np.where(conf < .12, 0, conf)
        # a hand lost for a moment keeps its confidence at half strength for 0.4 s
        hold = maximum_filter1d(conf, int(.4 * fps) | 1, mode="nearest") * .5
        out.append((X, np.maximum(conf, np.where(conf > 0, 0, hold * (hold > .1)))))
    return out


def joint_confidence(info, views):
    """0..1 per body joint from how well the pictures pin it down in the worst direction."""
    ev = np.linalg.eigvalsh(info + np.eye(3) * 1e-6)
    sig = 1 / np.sqrt(ev[..., 0])
    c = np.clip(1.1 - sig / 6, .1, 1)
    c = np.where(views >= 2, np.maximum(c, .3), np.where(views == 1, np.clip(c, .25, .45), .15))
    return c


@dataclass
class Result:
    P: np.ndarray            # (T,75,3) UE cm, final world
    conf: np.ndarray
    valid: np.ndarray
    cams: list               # Camera per entry of `owner`, solver axes, final world, session clock
    owner: list
    t0: float
    head_R: np.ndarray       # head axes (forward, own left, up) in the solver world
    scale_source: str
    stature: float
    stats: dict
    advice: list


def _apply_world(cams, R, t, scale):
    """Cameras for x_new = scale * (R x + t)."""
    out = []
    for c in cams:
        n = c.copy()
        n.R = c.R @ R.T
        n.t = scale * (c.t - n.R @ t)
        out.append(n)
    return out


def try_calibration(views, known, audio, log, advice):
    """Cameras from an earlier calibration if they still fit the pictures, else None. Clocks are solved."""
    if any(v.id not in known for v in views):
        log("The calibration file lacks some of these cameras")
        advice.append("The given calibration does not know all of these cameras, so they were calibrated again.")
        return None
    st = Starter(views, audio, log)
    off = [0.0]
    for j in range(1, len(views)):
        curves = [(x + off[i], y) for i in range(j) for x, y in [st.curve(i, j)]]
        pri = [p for p in (st.prior(i, off[i], j) for i in range(j)) if p[0] is not None]
        pk = sync.candidates(curves, *(pri[0][:2] if pri else (None, None)), k=1)
        off.append(pk[0][0] if pk else off[0])
    cams = []
    for v, o in zip(views, off):
        c = known[v.id].copy()
        if abs(c.w / c.h - v.w / v.h) > .01:
            advice.append("The given calibration belongs to another video size, so the cameras were calibrated again.")
            return None
        k = v.w / c.w
        c.f, c.cx, c.cy, c.w, c.h, c.off = c.f * k, c.cx * k, c.cy * k, v.w, v.h, float(o)
        cams.append(c)
    tr = [v.track for v in views]
    s = C.pick_frames(tr, cams, 150)
    if len(s) < 10:
        return None
    for c in cams:
        c.mid = float(s.mean())
    cams, X, L, info = _bundle_all(tr, cams, s, _prior(cams, [.06] * len(cams)), ref=_anchor(cams, tr),
                                   free_geometry=False)
    e = _errors(info, tr, cams, s)
    log(f"known calibration: error {np.round(e * 100, 2)} %")
    if e.max() > .02:
        worst = views[int(np.argmax(e))]
        advice.append(f"{worst.label} has moved since the calibration was made, so the cameras were calibrated again.")
        return None
    for v, x in zip(views, e):
        v.err = float(x)
    return cams


def solve(views, fps=30.0, height=None, known=None, audio=None, foot_lock=True, log=lambda m: None, step=lambda v: None,
          known_source=None):
    """views: list of View (body cameras). Returns Result; raises Refused with a message for the user."""
    advice = []
    seen = [float((v.track.c[:, C.JOINTS] > .15).sum(1).__ge__(10).mean()) for v in views]
    for v, x in zip(views, seen):
        if x < .1:
            v.used, v.note = False, "the performer was not found in this video"
    body = [v for v in views if v.used]
    if len(body) < 2:
        raise Refused("The performer was found in fewer than two cameras. Make sure the whole body is in view and well lit.")
    for v in body:
        v.track.t0 = v.track.t[0]
    idx = list(range(len(body)))
    cams = try_calibration(body, known, audio, log, advice) if known else None
    reused = cams is not None
    if not reused:
        cams, idx = calibrate_views(body, audio, log)
    step(.2)
    act = [body[i] for i in idx]
    tracks = [v.track for v in act]
    owner = list(range(len(act)))
    noise = np.array([max(v.noise, 1e-3) for v in act])
    grid = _grid(tracks, cams, fps)
    if len(grid) < 10:
        raise Refused("The videos overlap for less than half a second. Start all cameras before the performance begins.")

    share = swaps.fix_swaps(tracks, cams, [C.person_size(t) for t in tracks], C.Obs, grid)
    log(f"left/right corrected in {np.round(share * 100, 1)} % of the frames")
    if not reused:
        cams, s, info = refine_cameras(body, idx, cams, log)
        e = np.array([v.err for v in act])
        k = int(e.argmax())
        if len(act) > 2 and e[k] > MISFIT and e[k] > 3 * np.median(np.delete(e, k)):
            log(f"{act[k].id} does not fit after all ({100 * e[k]:.1f} %)")
            act[k].used, act[k].note = False, "its picture does not fit the other cameras"
            idx, cams = idx[:k] + idx[k + 1:], cams[:k] + cams[k + 1:]
            act.pop(k), tracks.pop(k)
            owner = list(range(len(act)))
            grid = _grid(tracks, cams, fps)
            cams, s, info = refine_cameras(body, idx, cams, log)
        noise = np.array([v.noise for v in act])
        if max(share) > .02:  # better cameras can change the verdict
            swaps.fix_swaps(tracks, cams, [C.person_size(t) for t in tracks], C.Obs, grid)
        found = rescue(body, idx, cams, noise, grid, audio, log) if len(idx) < len(body) else None
        if found:
            k, new, cams = found
            idx, cams = idx + [k], cams + [new]
            body[k].used, body[k].note = True, ""
            act.append(body[k])
            tracks.append(body[k].track)
            owner.append(len(act) - 1)
            noise = np.append(noise, 1.0)
    for _ in range(2):  # cameras that were knocked during the recording
        obs = C.Obs(tracks, [C.person_size(t) for t in tracks], C.JOINTS, C.JSIG, noise)
        b = find_bump(tracks, cams, grid, obs)
        if b is None:
            break
        k, when, size = b
        new = split_track(tracks[k], cams[k].file_time(when))
        t2, c2 = tracks[:k] + new + tracks[k + 1:], cams[:k] + [cams[k].copy(), cams[k].copy()] + cams[k + 1:]
        n2 = np.insert(noise, k, noise[k])
        s = C.pick_frames(t2, c2, 260)
        c2, X, L, info = _bundle_all(t2, c2, s, _prior(c2, [.05] * len(c2)), n2, ref=_anchor(c2, [
            t if i not in (k, k + 1) else Track(t.t, t.uv, t.c * 0) for i, t in enumerate(t2)]))
        e = _errors(info, t2, c2, s)
        log(f"camera {act[owner[k]].id} moved at {when:.2f} s (jump {size * 100:.1f} %), error now {np.round(e * 100, 2)} %")
        if e.max() > .025:
            break
        tracks, cams, noise = t2, c2, n2
        act[owner[k]].moved.append(when)
        owner.insert(k, owner[k])
    step(.35)
    for c in cams:
        c.off = float(c.off)

    hide_backs(tracks, cams, grid)
    P, info, uv, w = fuse_body(tracks, cams, noise, grid, fps)
    step(.6)
    views_n = np.zeros((len(grid), 33), int)
    strong = w > .2 * np.median(w[w > 0])
    views_n[:, SET] = strong.sum(0)
    views_n[:, [1, 3]], views_n[:, [4, 6]], views_n[:, [9, 10]] = views_n[:, [2]], views_n[:, [5]], views_n[:, [0]]
    valid = (views_n[:, C.CORE] >= 1).sum(1) >= 8
    if valid.sum() < 5:
        raise Refused("The performer is hardly ever visible to two cameras at once.")
    first = int(np.argmax(valid))

    # --- floor, direction, size
    shape = G.BodyShape(P[valid], np.ones(P[valid].shape[:2]))
    if reused:
        up, d = np.array([0, 0, 1.0]), 0.0
    else:
        up, d, spots = world.find_up(P, valid, fps, cams)
    fwd = world.facing(P[first:], up, max(int(.5 * fps), 1))
    tall = world.stature(P[valid], up, d, shape)
    if height and not (reused and known_source == "height"):
        scale, source = height / tall, "height"
    elif reused:
        scale, source = 1.0, "calibration"
    else:
        scale, source = world.ADULT_CM / tall, "estimate"
    if reused and height and source == "height" and abs(scale - 1) < .04:
        scale, source = 1.0, "calibration"
    R, t = world.align(up, d, fwd, (P[first, 23] + P[first, 24]) / 2)
    cams = _apply_world(cams, R, t, scale)
    P = scale * (P @ R.T + t)
    info = R @ info @ R.T / scale ** 2

    # --- head
    fuv, fw, euv, ew = [], [], [], []
    for tr, c, nz in zip(tracks, cams, noise):
        tf = c.file_time(grid)
        size = np.interp(tf, tr.t, C.person_size(tr))[:, None]
        ft = Track(tr.t, tr.face68[:, head.FACE68], tr.facec[:, head.FACE68])
        u, _, q = ft.sample(tf)
        fuv.append(u)
        fw.append(q / (.5 + .0035 * size) / nz)
        u, _, q = tr.sample(tf, [7, 8])
        euv.append(u)
        ew.append(q * (q > .3) / (.5 + .006 * size) / nz)
    HR, hmid, hconf, half, tpl = head.solve_head(P, np.array(fuv), np.array(fw), np.array(euv), np.array(ew), cams, fps)
    HR = head.smooth_rotations(HR, fps)
    hmid = _smooth(hmid, fps, 3, 8)
    P[:, :11] = head.head_points(HR, hmid, half, tpl)
    step(.7)

    # --- hands
    shape = G.BodyShape(P[valid], np.ones(P[valid].shape[:2]))
    hands = fuse_hands(tracks, cams, noise, grid, fps, [P[:, 15], P[:, 16]], shape.forearm)
    step(.9)

    # --- exact bone lengths, planted feet
    conf = joint_confidence(info, views_n)
    conf[:, :11] = hconf[:, None]
    Q = shape.apply(P)
    before = Q.copy()
    legs = np.median(views_n[:, [27, 28, 31, 32]]) >= 1
    contacts = {}
    if legs:
        locked, contacts = lock_feet(Q, shape, fps, np.where(conf > .2, 1.0, 0.0), LOCK_REACH)
        Q = locked if foot_lock else Q
    H = [Q[:, [wr]] + (h - h[:, :1]) for (h, _), wr in zip(hands, (15, 16))]
    for (h, hc), (o, wr) in zip(hands, ((0, 15), (1, 16))):  # the coarse hand points follow the fine ones
        m = (hc > .3)[:, None]
        for j, i in ((17 + o, 17), (19 + o, 5), (21 + o, 2)):
            Q[:, j] = np.where(m, H[o][:, i], Q[:, j])
    out = np.concatenate([Q, *H], 1)
    hip = (out[first, 23] + out[first, 24]) / 2 * [1, 1, 0]
    out -= hip
    shift = _apply_world(cams, np.eye(3), -hip, 1.0)
    allc = np.concatenate([conf * np.where(valid, 1, .5)[:, None], np.repeat(hands[0][1][:, None], 21, 1),
                           np.repeat(hands[1][1][:, None], 21, 1)], 1)

    # --- quality
    X = Q[:, SET] - hip
    for i, v in enumerate(act):
        res, cov = [], np.zeros(len(grid), bool)
        for k, o in enumerate(owner):
            if o == i:
                e = np.linalg.norm(shift[k].project(X) - uv[k], axis=-1)
                res.append(e[:, 5:][strong[k][:, 5:]])
                cov |= strong[k].sum(1) >= 10
        v.reproj_px, v.coverage = float(np.median(np.concatenate(res))), float(cov.mean())
    bones = [b for pair in G.LIMBS[:4] for b in pair]

    def cv(X, a, b):
        n = np.linalg.norm(X[valid][:, a] - X[valid][:, b], axis=-1)
        return n.std() / max(n.mean(), 1e-6) * 100
    stats = {"frames": len(grid), "valid_ratio": round(float(valid.mean()), 3), "height_cm": round(tall * scale, 1),
             "bone_cv_raw_pct": round(float(np.mean([cv(P, *b) for b in bones])), 2),
             "bone_cv_pct": round(float(np.mean([cv(out, *b) for b in bones])), 3),
             "foot_slide_before_cm_s": round(sliding(before, contacts, fps), 2),
             "foot_slide_after_cm_s": round(sliding(Q, contacts, fps), 2),
             "hand_ratio": [round(float((h[1] > 0).mean()), 2) for h in hands],
             "two_views_ratio": round(float((views_n[:, C.CORE] >= 2).mean()), 3)}
    return Result(out * [1, -1, 1], allc, valid, shift, [act[o].id for o in owner], float(grid[0]), HR, source,
                  float(tall * scale), stats, advice)


def _smooth(x, fps, lo, hi):
    from ..filters import smooth_adaptive
    return smooth_adaptive(x[:, None], fps, lo, hi, 15, 90)[:, 0]


def _grid(tracks, cams, fps):
    """Session times of the output frames: from the moment the second camera runs until only one is left."""
    a = sorted(c.session_time(t.t[0]) for t, c in zip(tracks, cams))
    b = sorted(c.session_time(t.t[-1]) for t, c in zip(tracks, cams))
    return a[1] + np.arange(max(int(np.floor((b[-2] - a[1]) * fps + 1e-6)) + 1, 0)) / fps
