"""Session folders, the command line and the choice of face camera."""
import json
import os

import cv2
import numpy as np
import pytest
from conftest import ROOT, cli

from vidmocap.multiview import faces, session as SS
from vidmocap.schema import C, validate_take

GT = os.path.join(os.path.dirname(ROOT), "media", "groundtruth", "steps")


def tiny(path, n=12, size=(64, 48)):
    v = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 30, size)
    for i in range(n):
        v.write(np.full((size[1], size[0], 3), i * 10, np.uint8))
    v.release()
    return path


def write(folder, **cam):
    s = {"version": 1, "kind": "session", "name": "x", "performer_height_cm": None,
         "cameras": [{"id": "cam1", "type": "file", "role": "body", "file": "a.mp4", "start": None, **cam}]}
    (folder / "session.json").write_text(json.dumps(s))


@pytest.mark.parametrize("bad", ("../a.mp4", "sub/a.mp4", "C:\\a.mp4", "..", "", None, "a\x00.mp4"))
def test_paths_outside_the_session_are_refused(tmp_path, bad):
    write(tmp_path, file=bad)
    with pytest.raises(ValueError):
        SS.load_session(str(tmp_path))
    if bad:
        write(tmp_path, times=bad)
        with pytest.raises(ValueError):
            SS.load_session(str(tmp_path))


def test_times_file(tmp_path):
    (tmp_path / "t.json").write_text(json.dumps({"t": [0.5, .54, .57, .61]}))
    assert np.allclose(SS.load_times(str(tmp_path), {"times": "t.json"}, 4), [0, .04, .07, .11])
    assert SS.load_times(str(tmp_path), {"times": "t.json"}, 40) is None      # belongs to something else
    assert SS.load_times(str(tmp_path), {"times": "gone.json"}, 4) is None


def test_session_command(tmp_path):
    a, b, f = (tiny(tmp_path / n) for n in ("Left phone.mp4", "b.mp4", "face.mp4"))
    code, ev = cli("session", "--out", tmp_path / "out", "--name", "My Scene", "--height", 180, "--face", f, a, b)
    assert code == 0 and ev[-1]["event"] == "done"
    s = SS.load_session(str(tmp_path / "out" / "My Scene"))
    assert [c["role"] for c in s["cameras"]] == ["body", "body", "face"] and s["performer_height_cm"] == 180
    assert s["cameras"][0]["label"] == "Left phone" and s["cameras"][0]["start"] is None
    assert all(os.path.isfile(c["path"]) for c in s["cameras"]) and s["cameras"][0]["width"] == 64
    for args in (("--name", "../up", a, b), ("--name", "x", a, a), ("--name", "x", a, tmp_path / "none.mp4")):
        code, ev = cli("session", "--out", tmp_path / "out", *args)
        assert code != 0 and ev[-1]["event"] == "error"


def test_multi_explains_failures(tmp_path):
    code, ev = cli("multi", "--session", tmp_path, "--out-dir", tmp_path)
    assert code != 0 and "session.json" in ev[-1]["message"]
    tiny(tmp_path / "a.mp4")
    write(tmp_path)
    code, ev = cli("multi", "--session", tmp_path, "--out-dir", tmp_path)
    assert code != 0 and "two cameras" in ev[-1]["message"]


def test_multi_end_to_end(tmp_path):
    if not os.path.isdir(GT):
        pytest.skip("media/groundtruth is missing")
    code, ev = cli("session", "--out", tmp_path, "--name", "steps", "--height", 163,
                   *[os.path.join(GT, f"cam{i}.mp4") for i in (1, 2, 4)])
    assert code == 0
    code, ev = cli("multi", "--session", tmp_path / "steps", "--out-dir", tmp_path / "out", "--mode", "both", "--report",
                   tmp_path / "r.json", "--backend", "mediapipe")
    assert code == 0, ev[-1]
    prog = [e["value"] for e in ev if e["event"] == "progress"]
    assert prog == sorted(prog) and prog[-1] == 1.0
    q = next(e for e in ev if e["event"] == "quality")
    assert [c["used"] for c in q["cameras"]] == [True] * 3 and 0 <= q["score"] <= 100
    files = ev[-1]["files"]
    takes = [json.load(open(f)) for f in files]
    assert [t["kind"] for t in takes] == ["body", "face"] and all(validate_take(t) for t in takes)
    assert takes[0]["frame_count"] == takes[1]["frame_count"] >= 95
    c = json.load(open(tmp_path / "steps" / "calibration.json"))
    assert c["version"] == 1 and c["scale_source"] == "height" and len(c["cameras"]) == 3
    assert json.load(open(tmp_path / "r.json"))["quality"]["score"] == q["score"]


def test_face_switches_without_a_jump():
    n, t = 150, np.arange(150) / 30

    def face(size, offset):
        w = np.zeros(52)
        w[C["jawOpen"]], w[C["mouthSmileLeft"]] = offset, .1 + offset
        return {"w": w, "head": np.zeros(3), "box": (0, 0, size), "sharp": 30}
    a = {"t": t, "faces": [face(120, .05) if i < 90 else None for i in range(n)], "front": np.ones(n)}
    b = {"t": t, "faces": [face(100, .2) if i > 60 else None for i in range(n)], "front": np.ones(n)}
    fr, share = faces.merge([a, b], 0.0, n, 30.0, np.zeros((n, 3)))
    W = np.array([f["w"] for f in fr])
    assert all(f["valid"] for f in fr[2:-2]) and share[0] > .5 and share[1] > .3
    assert np.abs(np.diff(W, axis=0)).max() < .03             # their resting offsets differ, the result does not


def test_close_up_clock_from_head_turns():
    from vidmocap import geometry as G
    from vidmocap.multiview.cams import rodrigues
    rng = np.random.default_rng(3)
    s = np.arange(600) / 30
    yaw = .5 * np.sin(1.3 * s) + .4 * np.sin(2.9 * s + 1) + .2 * np.sin(5 * s)
    HR = rodrigues(np.stack([0 * s, .3 * np.sin(2.1 * s), yaw], 1))
    tf = np.arange(400) / 30
    k = rodrigues(np.array([.1, .2, 1.0]))
    fl = []
    for t in tf + 3.37:
        i = int(round(t * 30))
        fl.append({"head": G.rotator_from_matrix((k @ HR[i]).T) + rng.normal(0, .5, 3)})
    off = faces.face_clock(tf, fl, HR, 0.0, 30.0, None, None)
    assert abs(off - 3.37) < .04
