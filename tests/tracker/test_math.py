import numpy as np
import pytest

from mangomotion import geometry as G
from mangomotion import schema as S
from mangomotion.body import ground_level, lock_feet, sliding
from mangomotion.face import apply_neutral
from mangomotion.filters import OneEuro, interpolate_gaps, reject_outliers, resample, smooth_adaptive


def test_axes():
    # towards the camera = forward, image-left = right hand side of someone facing us, up = up
    assert np.allclose(G.cam_to_ue([0, 0, -1]), [100, 0, 0])
    assert np.allclose(G.cam_to_ue([-1, 0, 0]), [0, 100, 0])
    assert np.allclose(G.cam_to_ue([0, -1, 0]), [0, 0, 100])


def test_names():
    assert len(S.JOINTS) == len(set(S.JOINTS)) == 75 and len(S.CURVES) == len(set(S.CURVES)) == 52
    assert S.JOINTS[33] == "lh_wrist" and S.JOINTS[54] == "rh_wrist" and S.JOINTS[74] == "rh_pinky_tip"
    assert S.JOINTS[15] == "left_wrist" and S.JOINTS[32] == "right_foot_index"


@pytest.mark.parametrize("pyr", [(20, 0, 0), (0, 30, 0), (0, 0, 25), (-15, 40, 10)])
def test_head_rotator_roundtrip(pyr):
    A = G.rotator_matrix(pyr)  # rows: forward, right, up in UE
    inv = lambda v: np.array([-v[1], v[2], v[0]])  # UE -> face geometry axes
    M = np.eye(4)
    M[:3, :3] = np.stack([-inv(A[1]), inv(A[2]), inv(A[0])], 1)
    assert np.allclose(G.head_rotator(M), pyr, atol=1e-6)
    assert np.allclose(G.rotator_from_matrix(A), pyr, atol=1e-6)


def test_head_rotator_signs():
    fwd = lambda p: G.rotator_matrix(p)[0]
    assert fwd((20, 0, 0))[2] > 0          # positive pitch looks up
    assert fwd((0, 20, 0))[1] > 0          # positive yaw turns to the own right
    assert G.rotator_matrix((0, 0, 20))[1][2] < 0  # positive roll lowers the own right side


def test_translation_recovered():
    rng = np.random.default_rng(0)
    X, t = rng.normal(0, 0.4, (33, 3)), np.array([0.7, -0.2, 3.5])
    f = G.focal_px(1280, 720, 60)
    p = X + t
    uv = np.stack([f * p[:, 0] / p[:, 2] + 640, f * p[:, 1] / p[:, 2] + 360], 1)
    uv[3] += 300  # one completely wrong landmark
    assert np.allclose(G.solve_translation(X, uv, np.ones(33), f, 640, 360), t, atol=0.02)


def test_leg_ik():
    hip, knee = np.array([0, 0, 90.0]), np.array([10.0, 0, 50])
    for target in ([5, 3, 12], [0, 0, -40], [30, 5, 60]):
        k, a = G.leg_ik(hip, knee, np.array(target, float), 42, 40)
        assert np.isclose(np.linalg.norm(k - hip), 42) and np.isclose(np.linalg.norm(a - k), 40, atol=0.05)
        assert k[0] > 0 or target[0] > 0


def test_filters():
    t = np.arange(120) / 30
    rng = np.random.default_rng(1)
    still = np.tile([10.0, 20, 30], (120, 1, 1)) + rng.normal(0, 1, (120, 1, 3))
    assert smooth_adaptive(still, 30).std(0).mean() < 0.45 * still.std(0).mean()
    punch = np.zeros((120, 1, 3))
    punch[:, 0, 0] = 60 * np.exp(-((t - 2) / 0.12) ** 2)
    s = smooth_adaptive(punch, 30)
    assert s[:, 0, 0].max() > 0.9 * 60 and abs(int(s[:, 0, 0].argmax()) - 60) <= 1  # kept, no lag
    spiky = still.copy()
    spiky[50] += 80
    clean, bad = reject_outliers(spiky, 4, 7)
    assert bad[50] and abs(clean[50] - [10, 20, 30]).max() < 5
    assert not reject_outliers(punch, 4, 7)[1].any()
    e = OneEuro(1.5, 0.05)
    out = np.array([e(p, ti) for p, ti in zip(still, t)])
    assert out[30:].std(0).mean() < 0.5 * still.std(0).mean()


def test_gaps_and_resample():
    x = np.arange(10.0)[:, None] * [1, 2]
    ok = np.ones(10, bool)
    ok[[0, 4, 5, 9]] = False
    y = interpolate_gaps(np.where(ok[:, None], x, np.nan), ok)
    assert np.allclose(y[1:9], x[1:9]) and np.allclose(y[0], x[1]) and np.isfinite(y).all()
    assert np.allclose(resample(x, np.arange(10) / 24, np.arange(5) / 30)[:, 0], np.arange(5) * 0.8)


def walker(n=150, fps=30, noise=1.2):
    """A person marching towards the camera with a sliding (noisy) root."""
    rng = np.random.default_rng(2)
    P = np.zeros((n, 33, 3))
    base = {11: (0, -18, 140), 12: (0, 18, 140), 13: (0, -22, 112), 14: (0, 22, 112), 15: (3, -22, 88), 16: (3, 22, 88),
            23: (0, -9, 88), 24: (0, 9, 88), 25: (3, -9, 47), 26: (3, 9, 47), 27: (0, -9, 8), 28: (0, 9, 8),
            29: (-5, -9, 0), 30: (-5, 9, 0), 31: (13, -9, 0), 32: (13, 9, 0)}
    for i in range(33):
        P[:, i] = base.get(i, (5, (i % 5) - 2, 160 + i % 3) if i < 11 else (5, -22 if i % 2 else 22, 80))
    drift = np.cumsum(rng.normal(0, noise, (n, 1, 3)), 0) * [1, 1, 0]
    return P + drift - drift.mean(0)


def test_foot_lock_and_constant_lengths():
    P = walker()
    vis = np.ones(P.shape[:2])
    shape = G.BodyShape(P, vis)
    Q, contacts = lock_feet(shape.apply(P), shape, 30, vis)
    assert any(contacts.values())
    before, after = sliding(P, contacts, 30), sliding(Q, contacts, 30)
    assert before > 5 and after < 0.1 * before
    for pair in G.LIMBS[:4]:
        for a, b in pair:
            assert np.linalg.norm(Q[:, a] - Q[:, b], axis=1).std() < 0.01


def test_ground_keeps_jumps():
    P = walker(noise=0)
    P[60:75, :, 2] += 30 * np.sin(np.linspace(0, np.pi, 15))[:, None]
    P[..., 2] += 12
    P[..., 2] -= ground_level(P, 30)[:, None]
    foot = P[:, 29:33, 2].min(1)
    assert abs(foot[:50]).max() < 1 and foot[60:75].max() > 27


def test_neutral():
    w = np.full(52, 0.3)
    out = apply_neutral(w, np.where(np.arange(52) == S.C["jawOpen"], 0.3, 0.0))
    assert out[S.C["jawOpen"]] == 0 and np.isclose(out[S.C["mouthPucker"]], 0.3)


def test_nan_is_refused():
    with pytest.raises(ValueError):
        S.body_frame(0, True, np.full((75, 3), np.nan), np.zeros(75))
