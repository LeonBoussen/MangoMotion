import csv
import json

import numpy as np
import pytest
from conftest import cli
from scipy.spatial.transform import Rotation

from mangomotion import bvh
from mangomotion.schema import CURVES, J, LH, RH, body_frame, face_frame, make_take, write_take

FPS = 30.0


def performer(T=90):
    """A person who turns, steps, and swings both arms through the straight position. (P, C) in Unreal space."""
    P, C = np.zeros((T, 75, 3)), np.ones((T, 75))
    for t in range(T):
        s = 2 * np.pi * t / 45
        # +X forward, +Y the performer's right, Z up
        L = {"nose": (11, 0, 158), "shoulder": (0, 17, 140), "hip": (0, 10, 92), "ear": (0, 8, 159)}
        for side, m in (("left", -1), ("right", 1)):
            def put(name, v):
                P[t, J[f"{side}_{name}"]] = v
            for n in ("shoulder", "hip", "ear"):
                put(n, (L[n][0], m * L[n][1], L[n][2]))
            lift = 0.5 + 0.5 * m * np.sin(s)
            sh = np.array([0, m * 17, 140.0])
            u = np.array([np.sin(lift), m * 0.4, -np.cos(lift)])
            u /= np.linalg.norm(u)
            bend = 0.6 - 0.6 * np.cos(s)            # straight at t = 0, 45
            f = Rotation.from_rotvec(np.array([0, 1.0, 0]) * -bend).apply(u)
            el, wr = sh + 28 * u, sh + 28 * u + 25 * f
            put("elbow", el), put("wrist", wr)
            hip = np.array([0, m * 10, 92.0])
            k = 0.4 + 0.4 * m * np.sin(s)
            th, shin = np.array([np.sin(k), 0, -np.cos(k)]), np.array([-np.sin(0.3 * k), 0, -np.cos(0.3 * k)])
            an = hip + 43 * th + 41 * shin
            put("knee", hip + 43 * th), put("ankle", an)
            put("heel", an + (-5, 0, -6)), put("foot_index", an + (17, 0, -6))
            across = np.array([0, m, 0]) - f * f[1] * m   # thumb inwards
            across /= np.linalg.norm(across)
            H = np.zeros((21, 3))
            for i, (_, ids) in enumerate(bvh.FINGERS):
                p = f * (3 if i == 0 else 9) + across * (-4 + 2 * i)
                d = f if i else (f - across) / np.sqrt(2)
                for n, j in enumerate(ids):
                    H[j] = p
                    d = Rotation.from_rotvec(across * m * (0.3 if i else 0.0)).apply(d)
                    p = p + d * (4 - 0.7 * n)
            h = LH if side == "left" else RH
            P[t, h:h + 21] = H + wr
            put("index", wr + H[5]), put("pinky", wr + H[17]), put("thumb", wr + H[2])
        P[t, J["nose"]] = L["nose"]
        yaw = Rotation.from_euler("z", 0.8 * t / T)
        P[t] = yaw.apply(P[t]) + (t * 0.5, 0, 0)
    return P, C


def save(path, P, C):
    return write_take(str(path), make_take("body", FPS, [body_frame(i / FPS, True, p, c)
                                                         for i, (p, c) in enumerate(zip(P, C))], {}))


def steps(R, joints):
    """Largest local rotation between two frames, degrees, per joint."""
    out = {}
    for i, j in enumerate(joints):
        L = R[:, i] if j.parent < 0 else np.swapaxes(R[:, j.parent], 1, 2) @ R[:, i]
        out[j.name] = np.degrees(Rotation.from_matrix(np.swapaxes(L[:-1], 1, 2) @ L[1:]).magnitude()).max()
    return out


def test_round_trip(tmp_path):
    P, C = performer()
    out = tmp_path / "with space" / "a.bvh"
    take = save(tmp_path / "a_body.vmtake.json", P, C)
    code, ev = cli("export", "--take", take, "--out", out)
    assert code == 0 and ev[-1] == {"event": "done", "files": [str(out)]}
    joints, root, R, fps = bvh.read_bvh(out)
    assert fps == pytest.approx(FPS, abs=1e-3) and len(root) == len(P)
    err = np.concatenate(list(bvh.errors(P, C, bvh.fk(joints, root, R)).values()))
    assert err.mean() < 0.3 and err.max() < 1.5
    assert max(steps(R, joints).values()) < 25


def test_rest_pose_is_a_t_pose_facing_z():
    P, C = performer()
    joints, root, R = bvh.solve(P, C, FPS)
    p = bvh.fk(joints, np.zeros((1, 3)), np.tile(np.eye(3), (1, len(joints), 1, 1)))
    p = {k: v[0] for k, v in p.items()}
    assert p["LeftHand"][0] > 50 and p["RightHand"][0] < -50
    assert abs(p["LeftHand"][1] - p["LeftArm"][1]) < 0.1
    assert p["Head"][1] > 50 and p["LeftFoot"][1] < -80
    assert p["LeftToeBase_end"][2] > p["LeftFoot"][2] + 10
    # frame 0 of the take: facing +X in Unreal = +Z here, left side at +X
    assert R[0, 0, :, 2] == pytest.approx([0, 0, 1], abs=0.05)


def test_euler_is_continuous_and_exact():
    t = np.linspace(0, 12, 400)
    R = Rotation.from_euler("yxz", np.stack([t, 1.5 * np.sin(t), 0.5 * t], 1)).as_matrix()
    e = bvh.euler_zxy(R)
    assert np.allclose(Rotation.from_euler("ZXY", e, degrees=True).as_matrix(), R, atol=1e-9)
    assert np.ptp(e[:, 2]) > 360


def test_detection_jump_does_not_flip_the_hand():
    P, C = performer()
    H = P[40:43, LH:LH + 21]
    H[:, 1:] = 2 * H[:, :1] - H[:, 1:]      # hand suddenly points backwards for three frames
    joints, _, R = bvh.solve(P, C, FPS)
    assert steps(R, joints)["LeftHand"] < 90


def test_untracked_hands_and_no_fingers(tmp_path):
    P, C = performer()
    P[:, LH:], C[:, LH:] = 0, 0
    joints, _, R = bvh.solve(P, C, FPS)
    assert np.isfinite(R).all() and not any("Index" in j.name for j in joints)
    P, C = performer()
    C[:, RH:] = 0                            # one hand seen: the other gets a relaxed copy
    joints, _, R = bvh.solve(P, C, FPS)
    assert sum("Index" in j.name for j in joints) == 6 and np.isfinite(R).all()
    assert not any("Index" in j.name for j in bvh.solve(P, C, FPS, fingers=False)[0])


def test_single_frame():
    P, C = performer()
    joints, root, R = bvh.solve(P[:1], C[:1], FPS)
    assert np.isfinite(R).all() and len(root) == 1


def test_face_csv_and_errors(tmp_path):
    w = np.linspace(0, 1, 52)
    face = write_take(str(tmp_path / "f.json"), make_take("face", FPS, [face_frame(i / FPS, True, w, [0, 0, 0])
                                                                        for i in range(3)], {}))
    body = save(tmp_path / "b.json", *(x[:10] for x in performer()))
    code, ev = cli("export", "--take", body, "--take", face, "--out", tmp_path / "x.bvh")
    assert code == 0 and [f[-10:] for f in ev[-1]["files"]] == [str(tmp_path / "x.bvh")[-10:], "x_face.csv"]
    rows = list(csv.reader(open(tmp_path / "x_face.csv")))
    assert rows[0] == ["time", *CURVES] and len(rows) == 4
    assert np.allclose([float(v) for v in rows[3]], [round(2 / FPS, 4), *w], atol=1e-4)
    for args in (("--take", body, "--take", body, "--out", tmp_path / "y.bvh"),
                 ("--take", tmp_path / "none.json", "--out", tmp_path / "y.bvh"),
                 ("--take", body, "--out", tmp_path / "y.fbx")):
        code, ev = cli("export", *args)
        assert code == 1 and ev[-1]["event"] == "error"
    (tmp_path / "bad.json").write_text(json.dumps({"version": 1, "kind": "body"}))
    code, ev = cli("export", "--take", tmp_path / "bad.json", "--out", tmp_path / "y.bvh")
    assert code == 1 and "not a valid" in ev[-1]["message"]
