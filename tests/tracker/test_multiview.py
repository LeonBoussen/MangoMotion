"""The multi-camera solver on made-up performers and cameras, where the truth is known exactly."""
import numpy as np
import pytest
import synth

from mangomotion import geometry as G
from mangomotion.multiview import calibrate as C, cams as K, fuse, head, swaps, sync, world
from mangomotion.multiview import session as SS, solve as S

LIMBS = [11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32]


def errors(res, P, cams, starts):
    """Mean joint error (cm, no scale correction) and worst clock error (s)."""
    ids = [int(o[3:]) - 1 for o in res.owner]
    s = res.t0 + np.arange(len(res.P)) / 30
    shift = np.median([c.off - cams[i].off for c, i in zip(res.cams, ids)])
    clock = max(abs(c.off - cams[i].off - shift) for c, i in zip(res.cams, ids))
    A, B = (res.P * [1, -1, 1])[:, LIMBS], synth.at(P, s - shift)[:, LIMBS]
    _, R, t = synth.similarity(A.reshape(-1, 3), B.reshape(-1, 3), False)
    return np.linalg.norm(A @ R.T + t - B, axis=-1).mean(), clock


def stature(P):
    return float(np.percentile(P[:, [2, 5], 2].mean(1), 80) / world.EYE_SHARE)


@pytest.fixture(scope="module")
def scene():
    P = synth.performer(14, 3)
    cams = synth.ring(4, 3)
    starts = [0.0, 1.31, 0.52, 2.07]
    views = [synth.view(P, c, i, start=s, length=11, fps=f, drift=d, vfr=.15) for i, (c, s, f, d) in
             enumerate(zip(cams, starts, (30, 24, 60, 30), (0, 1e-4, -5e-5, 5e-5)))]
    return P, cams, starts, views, S.solve(views, 30.0, stature(P))


def test_four_cameras_with_unknown_clocks(scene):
    P, cams, starts, views, res = scene
    err, clock = errors(res, P, cams, starts)
    assert err < 3.0 and clock < .015
    assert all(v.used for v in views) and res.scale_source == "height"


def test_world_follows_the_protocol(scene):
    P, cams, starts, views, res = scene
    Q = res.P
    hip = (Q[0, 23] + Q[0, 24]) / 2
    assert abs(hip[:2]).max() < .01 and 75 < hip[2] < 105
    assert Q[0, 24, 1] > Q[0, 23, 1] + 10                     # facing +X: own right hand side at +Y
    toes = Q[0, [31, 32], 0] - Q[0, [29, 30], 0]
    assert (toes > 5).all()                                   # toes point forward, so nothing is mirrored
    assert abs(np.percentile(Q[:, [29, 30, 31, 32], 2].min(1), 20)) < 2.5
    for pair in G.LIMBS[:4]:
        for a, b in pair:
            n = np.linalg.norm(Q[:, a] - Q[:, b], axis=1)
            assert n.std() / n.mean() < .002
    assert np.isfinite(Q).all() and np.isfinite(res.conf).all() and res.conf.min() >= 0 and res.conf.max() <= 1


def test_calibration_file_roundtrip_and_reuse(scene, tmp_path):
    P, cams, starts, views, res = scene
    f = str(tmp_path / "calibration.json")
    SS.save_calibration(f, res.owner, res.cams, [1] * 4, "height")
    known = SS.load_calibration(f)
    import json
    c = json.load(open(f))["cameras"][0]                      # x_cam = R X_ue + t gives the same pixels
    X = res.P[5, 11]
    x = np.array(c["R"]).reshape(3, 3) @ X + c["t"]
    assert np.allclose(res.cams[0].project(X * [1, -1, 1])[0], x[0] / x[2] * c["f"] * (1 + c["k1"] * (x[0] ** 2 + x[1] ** 2)
                                                                                     / x[2] ** 2) + c["cx"], atol=.1)
    Q = synth.performer(10, 8)                                # another performance, same cameras
    new = [synth.view(Q, c, i, start=.4 * i, length=8) for i, c in enumerate(synth.ring(4, 3))]
    r = S.solve(new, 30.0, None, known)
    assert r.scale_source == "calibration" and not r.advice
    assert errors(r, Q, [c for c in synth_cams(new, 3)], [.4 * i for i in range(4)])[0] < 3.5
    moved = synth.ring(4, 3)
    moved[2] = synth.look_at(np.array([100.0, 400, 160]), (0, 0, 95), fov=66)
    new = [synth.view(Q, c, i, start=.4 * i, length=8) for i, c in enumerate(moved)]
    r = S.solve(new, 30.0, 175.0, known)
    assert r.scale_source == "height" and any("moved" in a for a in r.advice)


def synth_cams(views, seed):
    out = synth.ring(len(views), seed)
    for i, c in enumerate(out):
        c.off = .4 * i
    return out


def test_two_cameras():
    P = synth.performer(13, 1)
    cams = synth.ring(2, 5, arc=170)
    views = [synth.view(P, c, i, start=s, length=11) for i, (c, s) in enumerate(zip(cams, (0, .8)))]
    err, clock = errors(S.solve(views, 30.0, stature(P)), P, cams, (0, .8))
    assert err < 6 and clock < .02


def test_bad_camera_does_no_harm():
    P, other = synth.performer(12, 2), synth.performer(12, 77)
    cams = synth.ring(4, 2)
    good = [synth.view(P, c, i, start=.3 * i, length=10) for i, c in enumerate(cams[:3])]
    three = errors(S.solve(good, 30.0, stature(P)), P, cams, None)[0]
    good = [synth.view(P, c, i, start=.3 * i, length=10) for i, c in enumerate(cams[:3])]
    views = good + [synth.view(other, cams[3], 3, start=.5, length=10)]
    res = S.solve(views, 30.0, stature(P))
    assert not views[3].used and views[3].note
    assert errors(res, P, cams, None)[0] < three + .3
    pair = [synth.view(P, c, i, start=.3 * i, length=10) for i, c in enumerate(cams[:2])]
    two = errors(S.solve(pair, 30.0, stature(P)), P, cams, None)[0]
    views = [synth.view(P, c, i, start=.3 * i, length=10) for i, c in enumerate(cams[:2])]
    views.append(synth.view(other, cams[3], 3, start=.5, length=10))
    res = S.solve(views, 30.0, stature(P))                    # two good ones against a bad one
    assert not views[2].used and errors(res, P, cams, None)[0] < two + .3


def test_bumped_camera_is_noticed():
    P = synth.performer(16, 4)
    cams = synth.ring(4, 4)
    views = [synth.view(P, c, i, start=.2 * i, length=14) for i, c in enumerate(cams)]
    t = views[1].track
    a = cams[1].copy()
    D = K.rodrigues(np.array([.03, .04, .02]))
    a.R, a.t = D @ a.R, D @ a.t
    late = t.t > 8
    X = synth.at(P, cams[1].session_time(t.t[late]))
    t.uv[late] += a.project(X) - cams[1].project(X)
    res = S.solve(views, 30.0, stature(P))
    assert len(views[1].moved) == 1 and abs(views[1].moved[0] - 8.2) < .5
    assert not any(v.moved for v in views if v is not views[1])
    assert errors(res, P, cams, None)[0] < 3.5


def test_refuses_with_a_reason():
    P = synth.performer(24, 5)
    cams = synth.ring(2, 5, arc=170)
    views = [synth.view(P, c, i, start=s, length=9) for i, (c, s) in enumerate(zip(cams, (0, 13)))]
    for v, s in zip(views, (0.0, 13.0)):
        v.start, v.unc = s, .02
    with pytest.raises(S.Refused, match="same moment|do not fit|overlap"):
        S.solve(views, 30.0, 175.0)
    views[1].track.c[:] = 0
    with pytest.raises(S.Refused, match="fewer than two"):
        S.solve(views, 30.0, 175.0)


def test_swapped_sides_are_repaired():
    P = synth.performer(8, 6)
    cams = synth.ring(3, 6)
    tr = [synth.film(P, c, 0.0, seed=i) for i, c in enumerate(cams)]
    bad = (tr[1].t > 2) & (tr[1].t < 5)
    truth = tr[1].uv.copy()
    swaps.apply_swaps(tr[1], bad, "legs")
    swaps.apply_swaps(tr[1], bad, "arms")
    assert not np.allclose(tr[1].uv, truth)
    share = swaps.fix_swaps(tr, cams, [C.person_size(t) for t in tr], C.Obs, np.arange(0, 7.9, 1 / 30))
    js = [13, 14, 15, 16, 25, 26, 27, 28]
    assert (np.abs(tr[1].uv - truth)[:, js].max((1, 2)) < 1e-6).mean() > .97
    assert .3 < share[1] < .45 and share[0] < .02 and share[2] < .02


def test_banded_solver_equals_dense():
    rng = np.random.default_rng(0)
    T, J = 7, 3
    S_ = fuse.Banded(T, J)
    A = np.zeros((T * J * 3,) * 2)
    for ja, jb in ((0, 0), (1, 1), (2, 2), (0, 2)):
        M = rng.normal(size=(T, 3, 3))
        M = M @ M.transpose(0, 2, 1) + (5 * np.eye(3) if ja == jb else 0)
        S_.add(ja, jb, M)
        for t in range(T):
            a, b = slice((t * J + ja) * 3, (t * J + ja) * 3 + 3), slice((t * J + jb) * 3, (t * J + jb) * 3 + 3)
            A[a, b] += M[t]
            if ja != jb:
                A[b, a] += M[t].T
    A += 40 * np.eye(len(A))
    for j in range(J):
        S_.add(j, j, np.tile(40 * np.eye(3), (T, 1, 1)))
    w = rng.random((T - 2, J))
    S_.smooth(w)
    for t in range(T - 2):
        for j in range(J):
            for k in range(3):
                v = np.zeros(len(A))
                v[[((t + i) * J + j) * 3 + k for i in range(3)]] = 1, -2, 1
                A += w[t, j] * np.outer(v, v)
    S_.b[:] = rng.normal(size=S_.b.shape)
    assert np.allclose(np.linalg.solve(A, S_.b.ravel()), S_.solve().ravel(), rtol=1e-4, atol=1e-6)


def test_projection_derivative():
    c = synth.look_at(np.array([300.0, 50, 150]), (0, 0, 90))
    c.k1 = .05
    X = np.array([[10.0, 20, 120], [-30, 5, 60]])
    _, A, *_ = c.project(X, True)
    for k in range(3):
        d = np.eye(3)[k] * 1e-3
        num = (c.project(X + d @ c.R) - c.project(X - d @ c.R)) / 2e-3
        assert np.allclose(num, A[..., k], rtol=1e-4, atol=1e-5)


@pytest.mark.parametrize("pitch", (-25.0, 0.0, 25.0))
def test_head_tilt(pitch):
    """A tilted head is measured as tilted, and a level one as level for the plugin."""
    P = synth.performer(4, 0, move=.2)[::4]
    cams = synth.ring(4, 1)
    a = np.radians(-pitch)
    R = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    mid = P[:, [7, 8]].mean(1)
    F = mid[:, None] + (head.CANON - [-2.5, 0, .5]) @ R.T
    P[:, :11] = mid[:, None] + (P[:, :11] - mid[:, None]) @ np.eye(3)
    ears = np.stack([mid + R @ [0, 7.4, 0], mid + R @ [0, -7.4, 0]], 1)
    P[:, 7], P[:, 8] = ears[:, 0], ears[:, 1]
    rng = np.random.default_rng(0)
    fu = np.array([c.project(F) + rng.normal(0, 1, F.shape[:2] + (2,)) for c in cams])
    eu = np.array([c.project(ears) + rng.normal(0, 1.5, ears.shape[:2] + (2,)) for c in cams])
    HR, m, conf, half, tpl = head.solve_head(P, fu, np.full(fu.shape[:3], .7), eu, np.full(eu.shape[:3], .4), cams, 30.0)
    got = np.degrees(np.arcsin(HR[:, 2, 0]))
    assert abs(np.median(got) - pitch) < 3
    pts = head.head_points(HR, m, half, tpl)
    v = pts[:, 0] - pts[:, [7, 8]].mean(1)
    assert abs(np.median(np.degrees(np.arctan2(v[:, 2], np.hypot(v[:, 0], v[:, 1])))) + 4 - pitch) < 3


def test_sound_offset():
    rng = np.random.default_rng(1)
    room = np.convolve(rng.normal(0, 1, 8000 * 12) * (np.sin(np.arange(8000 * 12) / 900) > .3), np.ones(3) / 3, "same")
    a = room[4000:80000] + rng.normal(0, .3, 76000)
    b = .4 * room[14000:90000] + rng.normal(0, .2, 76000)
    assert abs(sync.audio_lag(a, b) - 10000 / 8000) < .003
    assert sync.audio_lag(a, rng.normal(0, 1, 76000)) is None


def test_small_steps_are_not_glued_to_the_floor():
    """Shuffling feet move slowly and stay low; pinning them used to drag the whole body 10 cm along."""
    P = synth.performer(11, 1, move=.3)
    cams = synth.ring(3, 1)
    res = S.solve([synth.view(P, c, i, start=.4 * i, length=9) for i, c in enumerate(cams)], 30.0, stature(P))
    assert errors(res, P, cams, None)[0] < 3.5


def test_camera_is_retried_when_memory_runs_out(monkeypatch, tmp_path):
    """Looking at every video at once can fill a small PC: the camera must come back, not disappear."""
    from mangomotion.multiview import pipeline as P, tracks as T
    import threading
    tried, lock = {}, threading.Lock()

    class Reader:
        def __init__(self, path, max_fps=None):
            self.path, self.duration, self.width, self.height = path, 1.0, 64, 48
            self.decoded, self.indices = [i / 30 for i in range(12)], list(range(12))

    class Watcher:
        def __init__(self, *a, **k): pass
        def close(self): pass

    def watch(r, w, tick):
        with lock:
            tried[r.path] = n = tried.get(r.path, 0) + 1
        if r.path == "b" and n == 1 or r.path == "c":
            raise MemoryError("Unable to allocate 1.27 MiB for an array")
        return [{"t": i / 30} for i in range(12)]
    monkeypatch.setattr(P, "VideoReader", Reader)
    monkeypatch.setattr(T, "Watcher", Watcher)
    monkeypatch.setattr(T, "watch", watch)
    monkeypatch.setattr(P.SS, "load_times", lambda *a: None)
    cams = [{"id": k, "path": k, "role": "body"} for k in "abc"]
    err = P.detect_all(cams, str(tmp_path), "mediapipe", False, 30, lambda v: None)
    assert tried == {"a": 1, "b": 2, "c": 2}
    assert len(cams[1]["raw"]) == 12 and "raw" not in cams[2]
    assert list(err) == ["c"] and "ran out of memory" in err["c"] and "allocate" not in err["c"]


def test_half_a_video_is_not_accepted_when_memory_runs_out():
    from mangomotion.multiview import tracks as T

    def reader():
        for i in range(20):
            yield i / 30, None
        raise MemoryError()
    with pytest.raises(MemoryError):
        T.watch(reader(), lambda t, rgb: {"t": t})
