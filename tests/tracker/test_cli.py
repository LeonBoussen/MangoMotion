import json
import socket
import subprocess
import sys
import threading
import time

import numpy as np
from conftest import ROOT, cli, clip

from mangomotion import geometry as G
from mangomotion.live import Capture
from mangomotion.schema import validate_take


def test_offline_events_and_takes(offline):
    ev, body, face = offline
    prog = [e["value"] for e in ev if e["event"] == "progress"]
    assert prog == sorted(prog) and prog[-1] == 1.0
    assert ev[-1]["event"] == "done" and len(ev[-1]["files"]) == 2
    assert validate_take(body) and validate_take(face)
    assert body["frame_count"] == face["frame_count"] == 60


def test_offline_body_content(offline):
    P = np.array([f["p"] for f in offline[1]["frames"]]).reshape(-1, 75, 3)
    c = np.array([f["c"] for f in offline[1]["frames"]])
    assert abs((P[0, 23] + P[0, 24])[:2] / 2).max() < 0.02          # pelvis starts at the origin
    for pair in G.LIMBS[:4]:
        for a, b in pair:
            d = np.linalg.norm(P[:, a] - P[:, b], axis=1)
            assert d.std() / d.mean() < 0.002
    for wrist, hand in ((15, 33), (16, 54)):
        ok = c[:, hand] > 0
        assert ok.mean() > 0.5 and np.allclose(P[ok, wrist], P[ok, hand], atol=0.02)
    assert (P[:, 12, 1] > P[:, 11, 1]).all()


def test_bad_input(tmp_path):
    code, ev = cli("offline", "--mode", "body", "--input", tmp_path / "none.mp4", "--out-dir", tmp_path)
    assert code != 0 and ev[-1]["event"] == "error"
    code, ev = cli("offline", "--mode", "nonsense")
    assert code != 0 and ev[-1]["event"] == "error"


def test_devices_event():
    code, ev = cli("devices")
    assert code == 0 and ev[0]["event"] == "devices" and isinstance(ev[0]["devices"], list)


def listen(sock, got, stop):
    sock.settimeout(0.2)
    while not stop.is_set():
        try:
            got.append(sock.recv(65535))
        except TimeoutError:
            pass


def test_live_udp_and_stdin_stop(tmp_path):
    video = clip("asl_lightning.webm")     # may skip, so before the thread starts
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    got, stop = [], threading.Event()
    th = threading.Thread(target=listen, args=(sock, got, stop))
    th.start()
    p = subprocess.Popen([sys.executable, "-m", "mangomotion", "live", "--mode", "both", "--source",
                          video, "--port", str(sock.getsockname()[1]), "--stdin-stop",
                          "--record", str(tmp_path), "--name", "rec"], cwd=ROOT, stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try:
        end = time.time() + 30
        while len(got) < 240 and time.time() < end:
            time.sleep(0.1)
        t = time.time()
        p.stdin.close()
        out = p.stdout.read()
        assert p.wait(20) == 0 and time.time() - t < 15
    finally:
        p.poll() is None and p.kill()
        stop.set()
        th.join()
        sock.close()
    ev = [json.loads(x) for x in out.splitlines()]
    assert ev[-1]["event"] == "done" and len(ev[-1]["files"]) == 2
    for f in ev[-1]["files"]:
        assert validate_take(json.load(open(f)))
    assert max(map(len, got)) < 8192
    msgs = [json.loads(g) for g in got]
    body = [m for m in msgs if m["type"] == "body"]
    face = [m for m in msgs if m["type"] == "face"]
    assert len(body) > 50 and len(face) > 50
    for kind, keys in ((body, {"p": 225, "c": 75}), (face, {"w": 52, "head": 3})):
        assert [m["seq"] for m in kind] == list(range(kind[0]["seq"], kind[0]["seq"] + len(kind)))
        assert all(b["t"] > a["t"] for a, b in zip(kind, kind[1:]))
        for m in kind:
            assert m["v"] == 1 and isinstance(m["valid"], bool)
            for k, n in keys.items():
                assert len(m[k]) == n and np.isfinite(m[k]).all()
    assert sum(m["valid"] for m in body) > 40


class FakeCamera:
    """Delivers 3 frames, then fails: stands in for a webcam that is unplugged."""
    opened = 0

    def __init__(self):
        FakeCamera.opened += 1
        self.left = 3

    def isOpened(self):
        return True

    def get(self, _):
        return 30.0

    def read(self):
        time.sleep(0.01)
        self.left -= 1
        return (True, np.zeros((8, 8, 3), np.uint8)) if self.left >= 0 else (False, None)

    def release(self):
        pass


def test_camera_reconnects():
    cap = Capture("0", opener=FakeCamera)  # no real camera is touched
    time.sleep(1.4)
    n = cap.n
    cap.close()
    assert FakeCamera.opened >= 2 and n > 3 and not cap.th.is_alive()


def test_backend_falls_back(monkeypatch, capsys):
    from mangomotion import offline, rtmw3d

    def broken(self):
        raise RuntimeError("no GPU")
    monkeypatch.setattr(rtmw3d.Rtmw3d, "__init__", broken)
    assert offline.load_backend("rtmw3d") is None
    assert "MediaPipe only" in capsys.readouterr().out
    assert offline.load_backend("mediapipe") is None
