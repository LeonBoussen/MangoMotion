"""Studio without a browser: clock, timing, files, and what the network must not be able to do."""
import asyncio
import base64
import http.client
import json
import os
import socket
import ssl
import threading
import time
import types
import urllib.error
import urllib.request

import cv2
import numpy as np
import pytest

from mangomotion.studio import cert, media, net, server, session, usb
from mangomotion.studio.clock import ClockSync

NO_CHECK = ssl._create_unverified_context()


# ---------------------------------------------------------------- pieces
def test_clock_ignores_slow_trips_and_follows_drift():
    rng, c, true = np.random.default_rng(1), ClockSync(), lambda ms: (ms * (1 + 40e-6) + 5e6) / 1000
    for t in np.arange(0, 300000, 700.0):
        up, down = 2 + rng.exponential(8), 2 + rng.exponential(8)  # ms, both ways differ
        c.add(t, true(t + up), t + up + down)
    at = np.array([0.0, 150000.0, 299000.0])
    assert np.abs(c.to_server(at) - true(at)).max() < 0.002
    assert abs(c.to_phone(c.to_server(1234.5)) - 1234.5) < 1e-3
    assert 0.5 < c.uncertainty_ms < 8


def test_clock_refuses_nonsense():
    c = ClockSync()
    assert not c.add(10, 1.0, 5) and not c.add(0, float("nan"), 1) and not c.add(0, 1.0, 99999)
    assert c.uncertainty_ms is None


def moving(n, seed=0, still=False):
    bg = np.random.default_rng(seed).integers(60, 200, (media.FP, media.FP)).astype(np.uint8)
    out = []
    for i in range(n):
        im, t = bg.copy(), 0 if still else i / 30
        cv2.circle(im, (int(24 + 14 * np.sin(1.7 * t)), int(24 + 10 * np.sin(2.3 * t))), 6, 255, -1)
        out.append(im.ravel())
    return np.array(out)


@pytest.mark.parametrize("late", (0.02, 0.31, 0.9))
def test_start_is_found_from_thumbnails(late):
    rng = np.random.default_rng(3)
    F, times = moving(400), np.arange(400) / 30 + rng.uniform(0, .006, 400)
    times -= times[0]
    pick = np.sort(rng.choice(300, 60, False))
    shots = np.clip(F[pick] * .9 + 8 + rng.normal(0, 4, (60, F.shape[1])), 0, 255)
    shown = pick.copy()
    shown[::7] -= 1  # now and then the page already shows the next frame
    start, unc, ok = media.match_start(shots, 100 + late + times[np.maximum(shown, 0)], F, times, 100.0)
    assert ok and abs(start - 100 - late) < 0.004 and unc < 0.01


def test_start_is_honest_when_nothing_moves():
    F, times = moving(300, still=True), np.arange(300) / 30
    start, unc, ok = media.match_start(F[30:90], 50.1 + times[30:90], F, times, 50.0)
    assert not ok and unc >= 0.1 and abs(start - 50.1) <= unc


def test_missing_frames():
    t = np.cumsum(np.tile([31, 47, 31, 31, 32, 31, 30], 60)) / 1000  # a coarse clock, nothing missing
    assert usb.gaps(t) == 0
    assert usb.gaps(np.delete(np.arange(300) / 30, [50, 51, 120])) == 3


def write_video(path, n=60, fps=30, size=(320, 240), fmt=None, codec="libx264", drop=()):
    import av
    from fractions import Fraction
    with av.open(str(path), "w", format=fmt) as out:
        st = out.add_stream(codec, rate=fps)
        cc = st.codec_context
        cc.width, cc.height, cc.pix_fmt, cc.time_base = *size, "yuv420p", Fraction(1, 1000)
        for i in range(n):
            if i in drop:
                continue
            im = np.zeros((size[1], size[0], 3), np.uint8)
            cv2.circle(im, (20 + 4 * i, 120), 20, (0, 200, 255), -1)
            f = av.VideoFrame.from_ndarray(im, format="bgr24")
            f.pts, f.time_base = round(i * 1000 / fps), Fraction(1, 1000)
            out.mux(st.encode(f))
        out.mux(st.encode(None))
    return str(path)


def positions(path):
    cap, out = cv2.VideoCapture(path), []
    while cap.read()[0]:
        out.append(cap.get(cv2.CAP_PROP_POS_MSEC) / 1000)
    return np.array(out)


@pytest.mark.parametrize("codec,ext", (("libx264", ".mp4"), ("libvpx", ".webm")))
def test_remux_keeps_irregular_times(tmp_path, codec, ext):
    raw = write_video(tmp_path / "raw.bin", fmt="webm" if codec == "libvpx" else "matroska", codec=codec, drop=(10, 11, 30))
    path, times, note = media.remux(raw, str(tmp_path / "out"))
    assert path.endswith(ext) and note is None and len(times) == 57 and times[0] == 0
    assert media.probe(path, 57) == (320, 240, 57)
    assert np.abs(positions(path) - times).max() < 0.002
    assert abs(times[10] - times[9] - 0.1) < 0.002


def test_remux_survives_a_cut_file_and_rejects_rubbish(tmp_path):
    raw = write_video(tmp_path / "raw.bin", n=200, fmt="matroska")
    data = open(raw, "rb").read()
    open(raw, "wb").write(data[:len(data) * 2 // 3])
    _, times, _ = media.remux(raw, str(tmp_path / "cut"))
    assert 60 < len(times) < 200
    open(raw, "wb").write(os.urandom(5000))
    with pytest.raises(media.MediaError):
        media.remux(raw, str(tmp_path / "bad"))


def test_remux_keeps_the_rotation_of_an_upright_phone(tmp_path):
    """Safari stores sideways pictures plus a rotation."""
    raw = write_video(tmp_path / "raw.mp4", size=(320, 240))
    data = bytearray(open(raw, "rb").read())
    at = data.index(b"tkhd") + 4 + 40
    one = (0x10000).to_bytes(4, "big")
    data[at:at + 36] = b"".join([bytes(4), one, bytes(4), (-0x10000 & 0xFFFFFFFF).to_bytes(4, "big"), bytes(12),
                                 bytes(4), (0x40000000).to_bytes(4, "big")])
    open(raw, "wb").write(data)
    path, times, _ = media.remux(raw, str(tmp_path / "out"))
    assert media.probe(path, len(times))[:2] == (240, 320)


def test_names():
    assert session.clean_name(" My Scene 2 ") == "My Scene 2"
    for bad in ("../x", "a\\b", "a/b", "c:", "con", "NUL.txt", "..", ".x", "x.", "a" * 65, "a\nb", "a*"):
        with pytest.raises(session.Refused):
            session.clean_name(bad)


def test_adapter_choice():
    def a(ip, gw=None, virtual=False, metric=25):
        return {"ip": ip, "gateway": gw, "virtual": virtual, "metric": metric}
    wifi = a("192.168.1.20", "192.168.1.1", metric=50)
    others = [a("192.168.56.1", virtual=True), a("172.23.128.1", virtual=True), a("169.254.1.2"), a("10.8.0.2", "10.8.0.1", True, 1)]
    assert net.pick([*others, wifi]) is wifi
    assert net.pick(others[:1])["ip"] == "192.168.56.1" and net.pick([]) is None


def test_firewall_notice(monkeypatch):
    from mangomotion import cli_doctor
    from mangomotion.studio import server
    exe, rule = r"C:\Py\python.exe", (r"v2.33|Action=Allow|Active=TRUE|Dir=In|Protocol=6|Profile=Private|LPort=8443|RA4=LocalSubnet|"
                                      r"App=C:\Py\python.exe|Name=x|")
    monkeypatch.setattr(cli_doctor, "host_exe", lambda: exe)
    for category, rules, want in (("Private", [rule], None), ("Private", [], "allow_phones.bat"), ("Public", [rule], "Public"),
                                  ("Private", [rule, rule.replace("Allow", "Block")], "blocks")):
        info = {"nets": [{"name": "Home", "category": category, "ips": ["192.168.1.5"]}], "firewall": []}
        monkeypatch.setattr(cli_doctor, "probe", lambda: info)
        monkeypatch.setattr(cli_doctor, "lan", lambda i: ("192.168.1.5", i["nets"][0]))
        monkeypatch.setattr(cli_doctor, "firewall_rules", lambda: rules)
        note = server.firewall_notice(8443)
        assert note is None if want is None else want in note
    assert "8444" in server.firewall_notice(8444)


def test_certificate_is_reused(tmp_path):
    a = cert.ensure("192.168.1.10", str(tmp_path))
    first = open(a[0]).read()
    assert cert.ensure("192.168.1.10", str(tmp_path)) == a and open(a[0]).read() == first
    assert cert.ensure("192.168.1.11", str(tmp_path)) != a
    open(a[1], "w").write("damaged")
    cert.ensure("192.168.1.10", str(tmp_path))
    cert.ssl_context("192.168.1.10", str(tmp_path))


# ---------------------------------------------------------------- the running server, spoken to by hand
class Live:
    def __init__(self, tmp, cams=()):
        self.opened = []

        def opener(i):
            self.opened.append(i)
            return usb.FileCamera(cams[i][1])
        a = types.SimpleNamespace(takes_dir=str(tmp / "takes"), host="127.0.0.1", port=0, control_port=0, stop_file=None,
                                  stdin_stop=False)
        up = threading.Event()

        def ready(st):
            self.st, self.loop = st, asyncio.get_running_loop()
            up.set()
        self.th = threading.Thread(target=lambda: asyncio.run(server.serve(
            a, lambda: [{"index": i, "name": n} for i, (n, _) in enumerate(cams)], opener, ready)))
        self.th.start()
        assert up.wait(20)
        self.lan = self.st.join_url.split("/j/")[0]
        self.ctl = f"http://127.0.0.1:{self.st.control_port}"

    def close(self):
        self.loop.call_soon_threadsafe(self.st.closing.set)
        self.th.join(60)
        assert not self.th.is_alive()

    def req(self, url, body=None, headers=None, method=None):
        r = urllib.request.Request(url, body, headers or {}, method=method)
        try:
            with urllib.request.urlopen(r, timeout=20, context=NO_CHECK if url.startswith("https") else None) as f:
                return f.status, f.read(), f.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read(), e.headers

    def api(self, path, body=None, **headers):
        code, raw, _ = self.req(f"{self.ctl}/api/{path}", None if body is None else json.dumps(body).encode(),
                                {"X-MangoMotion-Token": self.st.token, **headers})
        return code, json.loads(raw)

    def wait(self, test, timeout=20):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            s = self.api("state")[1]
            if test(s):
                return s
            time.sleep(0.05)
        raise AssertionError(s)

    def phone(self):
        return FakePhone(self)


class FakePhone:
    def __init__(self, live):
        self.live, self.offset, self.prev, self.rec, self.got = live, 777.0, None, None, []
        m = json.loads(live.req(live.lan + "/p/join", json.dumps({"code": live.st.code}).encode())[1])
        self.secret, self.id = m["secret"], m["id"]
        self.h = {"X-Cam-Secret": self.secret}
        self.poll(hello="page1")
        for _ in range(6):
            self.poll()

    def now(self):
        return time.perf_counter() * 1000 - self.offset

    def poll(self, **extra):
        msgs = [{"t": "sync", "c": self.now(), "prev": self.prev},
                {"t": "status", "ready": True, "w": 1920, "h": 1080, "fps": 30, "battery": .1, "rec": self.rec}]
        code, raw, _ = self.live.req(self.live.lan + "/p/poll", json.dumps({"msgs": msgs, **extra}).encode(), self.h)
        t = self.now()
        assert code == 200, raw
        for m in json.loads(raw)["msgs"]:
            self.got.append(m)
            if m["t"] == "sync":
                self.prev = [m["c"], m["s"], t]
            if m["t"] == "rec":
                self.rec, self.at = m["rec"], m["at"]

    def up(self, kind, seq, body, rec=None):
        return self.live.req(f"{self.live.lan}/p/up?rec={rec or self.rec}&kind={kind}&seq={seq}", body, self.h)[0]


@pytest.fixture
def live(tmp_path, monkeypatch):
    monkeypatch.setenv("MANGOMOTION_STUDIO_DIR", str(tmp_path / "data"))
    x = Live(tmp_path)
    yield x
    x.close()


def test_control_needs_token_host_and_origin(live):
    url = live.ctl + "/api/state"
    good = {"X-MangoMotion-Token": live.st.token}
    assert live.req(url, headers=good)[0] == 200
    assert live.req(url)[0] == 401
    assert live.req(url, headers={"X-MangoMotion-Token": "wrong"})[0] == 401
    assert live.req(url, headers={**good, "Host": "evil.example"})[0] == 403                     # DNS rebinding
    assert live.req(url, headers={**good, "Origin": "https://evil.example"})[0] == 403           # another web site
    assert live.req(live.ctl + "/api/shutdown", b"{}", {"Content-Type": "text/plain"})[0] == 401  # a plain form
    code, page, head = live.req(live.ctl + "/")
    assert code == 200 and live.st.token.encode() not in page and live.st.code.encode() not in page
    assert "default-src 'none'" in head["Content-Security-Policy"] and head["X-Frame-Options"] == "DENY"


def test_phones_cannot_reach_control(live):
    h = {"X-MangoMotion-Token": live.st.token}
    for path in ("/api/state", "/api/record/start", "/api/shutdown", "/", "/s/operator.js", "/s/operator.html"):
        assert live.req(live.lan + path, headers=h)[0] == 404
        assert live.req(live.lan + path, b"{}", h)[0] in (404, 405)
    host = live.ctl.split(":")[-1]
    assert live.st.join_url.startswith("https://127.0.0.1:") and host not in live.st.join_url


def test_no_path_reaches_the_disk(live):
    port = int(live.lan.rsplit(":", 1)[1])
    for path in ("/s/../server.py", "/s/..%2f..%2fserver.py", "/s/%2e%2e%5cserver.py", "/j/../../x", "/s/phone.html",
                 "/s/C:%5CWindows%5Cwin.ini", "//s/phone.js"):
        c = http.client.HTTPSConnection("127.0.0.1", port, context=NO_CHECK)
        c.request("GET", path)
        assert c.getresponse().status in (400, 403, 404), path
        c.close()


def test_wrong_codes_are_refused_and_slowed_down(live):
    assert live.req(live.st.join_url)[0] == 200
    codes = [live.req(live.lan + "/p/join", b'{"code":"guess"}')[0] for _ in range(25)]
    assert codes[0] == 401 and codes[-1] == 429
    assert not live.st.cams


def test_bad_requests_from_a_phone(live):
    p = live.phone()
    assert live.req(live.lan + "/p/poll", b"{}", {"X-Cam-Secret": "x"})[0] == 401
    assert live.req(live.lan + "/p/poll", b"[1,2]", p.h)[0] == 400
    assert live.req(live.lan + "/p/poll", b'{"msgs":[1,{"t":"status","w":"x","left":[]}]}', p.h)[0] == 400
    assert live.req(live.lan + "/p/poll", b'{"msgs":[{"t":"sync","c":1e999,"prev":["a",{},null]}]}', p.h)[0] == 200
    assert live.req(live.lan + "/p/thumb", b"<svg onload=alert(1)>", p.h)[0] == 415
    assert live.req(live.lan + "/p/thumb", b"\xff\xd8\xff" + bytes(300 << 10), p.h)[0] == 413
    assert live.req(live.lan + "/p/poll", b"{" + b" " * (2 << 20), p.h)[0] == 413
    assert p.up("v", 0, b"x", rec="../../etc") == 410
    with socket.create_connection(("127.0.0.1", int(live.lan.rsplit(":", 1)[1]))) as s:  # not even TLS
        s.sendall(b"GET / HTTP/1.1\r\n\r\n")
    p.poll()
    assert live.api("state")[1]["cameras"][0]["warnings"] == ["Phone 1 battery is low (10%)"]


def test_nothing_connected(live):
    assert live.api("record/stop", {}) == (200, {"ok": True})
    code, m = live.api("record/start", {"name": "x"})
    assert code == 200 and not m["ok"] and "No camera is ready" in m["error"]
    assert live.api("camera/remove", {"id": "cam9"})[1]["ok"] is False
    assert not os.listdir(live.st.takes)


def test_labels_are_cleaned_and_shown_as_text(live):
    p = live.phone()
    live.api("camera", {"id": p.id, "label": "  <b>Left</b>\n\x00 " + "x" * 99, "role": "face"})
    c = live.api("state")[1]["cameras"][0]
    assert c["role"] == "face" and len(c["label"]) == 40 and c["label"].startswith("<b>Left</b>") and "\n" not in c["label"]
    p.poll()
    assert any(m["t"] == "you" and m["role"] == "face" for m in p.got)
    js = open(os.path.join(server.WEB, "operator.js")).read() + open(os.path.join(server.WEB, "phone.js")).read()
    assert "innerHTML" not in js and "http://" not in js.replace("http://www.w3.org/2000/svg", "")


def footage(tmp_path):
    data = open(write_video(tmp_path / "f.bin", n=90, fmt="matroska"), "rb").read()
    k = len(data) // 3 + 1
    return [data[i:i + k] for i in range(0, len(data), k)]


def test_recording_with_late_and_repeated_parts(live, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "STALL", 1.0)
    p, parts = live.phone(), footage(tmp_path)
    assert live.api("record/start", {"name": "Take", "height_cm": 178, "countdown": 1})[1] == {"ok": True, "name": "Take"}
    assert live.api("record/start", {"name": "Take"})[1]["ok"] is False
    p.poll()
    assert abs(p.at - (live.st.active.t0 * 1000 - p.offset)) < 2
    live.wait(lambda s: s["recording"])
    began = p.now()
    assert p.up("m", 0, json.dumps({"began": began, "kind": "capture", "shots": []}).encode()) == 200
    assert p.up("m", 1, json.dumps({"shots": [{"c": 1, "d": "!!"}]}).encode()) == 400
    assert p.up("v", 0, parts[0]) == 200 and p.up("v", 0, b"changed") == 200                     # a repeat changes nothing
    for seq in ("-1", "1.5", "9999999", "..", "%2e%2e%2fx", "\u0661".encode().hex()):
        assert p.up("v", seq, b"x") == 400
    assert p.up("v", 1, b"") == 400
    time.sleep(1)
    live.api("record/stop", {})
    s = live.wait(lambda s: s["phase"] == "idle")["last_session"]                                # the phone stays away
    assert s["complete"] is False and any("only the first part" in w for w in s["warnings"])
    assert json.load(open(s["path"] + "/session.json"))["complete"] is False
    assert p.up("v", 2, parts[2]) == 200 and p.up("d", 0, b'{"chunks":3}') == 200 and p.up("v", 1, parts[1]) == 200
    s = live.wait(lambda s: s["last_session"]["complete"])["last_session"]
    d = json.load(open(s["path"] + "/session.json"))
    assert sorted(os.listdir(s["path"])) == ["cam1.mp4", "cam1.times.json", "session.json"]
    c = d["cameras"][0]
    assert d["performer_height_cm"] == 178 and d["kind"] == "session" and c["frames"] == 90 and c["width"] == 320
    assert c["type"] == "phone" and c["role"] == "body" and c["start"] == 0 and c["start_uncertainty"] >= 0.25
    for kind, body in (("v", b"more"), ("m", b'{"shots":[]}'), ("d", b'{"chunks":9}')):              # too late: no effect
        assert p.up(kind, 3, body) == 200
    time.sleep(0.5)
    assert json.load(open(s["path"] + "/session.json")) == d
    assert live.api("record/start", {"name": "Take", "countdown": 1})[1]["name"] == "Take_2"
    live.api("record/stop", {})
    assert live.wait(lambda s: s["phase"] == "idle")["last_session"]["name"] == "Take"           # cancelled in time
    assert os.listdir(live.st.takes) == ["Take"]


def test_too_much_data(live, monkeypatch):
    monkeypatch.setattr(server, "MAX_CHUNK", 1000)
    p = live.phone()
    live.api("record/start", {"name": "big", "countdown": 1})
    p.poll()
    assert p.up("v", 0, bytes(5000)) == 413
    monkeypatch.setattr(server, "MAX_RATE", 10)
    assert p.up("v", 0, bytes(900)) == 413
    monkeypatch.setattr(server, "MIN_FREE", 1 << 60)
    live.api("record/stop", {})
    live.wait(lambda s: s["phase"] == "idle")
    assert "almost full" in live.api("record/start", {"name": "big"})[1]["error"]
    assert not any(f.endswith(".part") for _, _, fs in os.walk(live.st.takes) for f in fs)


def test_usb_cameras(tmp_path, monkeypatch):
    monkeypatch.setenv("MANGOMOTION_STUDIO_DIR", str(tmp_path / "data"))
    video = write_video(tmp_path / "cam.mp4", n=300, size=(640, 360))
    x = Live(tmp_path, [("Webcam", video), ("Broken", str(tmp_path / "none.mp4"))])
    try:
        assert [d["name"] for d in x.api("usb")[1]["devices"]] == ["Webcam", "Broken"] and x.opened == []
        assert x.api("usb", {"index": 7, "enabled": True})[1]["ok"] is False
        assert x.api("usb", {"index": 0, "enabled": True})[1]["ok"] and x.api("usb", {"index": 1, "enabled": True})[1]["ok"]
        s = x.wait(lambda s: s["cameras"][0]["ready"] and s["cameras"][0]["fps"] > 20 and s["cameras"][1]["error"])
        assert "does not open" in s["cameras"][1]["error"]
        code, jpg, _ = x.req(x.ctl + "/api/thumb/cam1", headers={"X-MangoMotion-Token": x.st.token})
        assert code == 200 and jpg[:2] == b"\xff\xd8"
        x.api("record/start", {"name": "u", "countdown": 1})
        x.wait(lambda s: s["elapsed"] > 2)
        x.api("record/stop", {})
        last = x.wait(lambda s: s["last_session"] and s["last_session"]["complete"])["last_session"]
        assert last["warnings"] == ["Broken was not ready and is not in this recording."]
        d = json.load(open(last["path"] + "/session.json"))
        t = np.array(json.load(open(last["path"] + "/cam1.times.json"))["t"])
        assert d["cameras"][0]["type"] == "usb" and abs(d["cameras"][0]["fps"] - 30) < 1 and d["cameras"][0]["missing_frames"] == 0
        assert len(t) == d["cameras"][0]["frames"] and np.abs(positions(last["path"] + "/cam1.mp4") - t).max() < 0.002
        x.api("record/start", {"name": "no", "countdown": 30})                  # stopping a countdown does not wait for its end
        begin = time.monotonic()
        x.api("record/stop", {})
        assert x.wait(lambda s: s["phase"] == "idle")["last_session"]["name"] == "u" and time.monotonic() - begin < 5
        assert x.api("usb", {"index": 0, "enabled": False})[1]["ok"] and len(x.api("state")[1]["cameras"]) == 1
    finally:
        x.close()


def test_slow_encoder_is_reported():
    w = usb.Writer("unused", (64, 64))
    for i in range(usb.QUEUE + 5):
        w.put(i / 30, None)
    assert w.lost == 5


def test_qr_code_and_event():
    from studio_tools import Server
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        s = Server(d)
        try:
            im = cv2.imread(s.ready["qr_png"])
            assert cv2.QRCodeDetector().detectAndDecode(im)[0] == s.ready["join_url"]
            assert s.ready["operator_url"] == f"{s.control}/?token={s.token}"
        finally:
            assert s.close() == 0
        assert not os.path.exists(s.ready["qr_png"])
