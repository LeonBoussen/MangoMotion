"""Stand-in for the Python tracker, for testing the Unreal panel without phones, cameras or GPU work. Follows docs/MULTICAM.md.
  python tools/dev/fake_studio.py --install DIR     makes DIR a tracker installation that runs this file; point the setting Tracker folder at it
DIR/mode.txt picks a fault: crash (server dies after 12 s), hang (stops answering), nostart (error before it is up), refuse (record fails);
"real" runs the real camera server and fakes only the rest."""
import json, os, secrets, shutil, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))
TRACKER = os.path.join(ROOT, "Plugins", "MangoMotion", "Content", "Python", "Tracker"); REAL = sys.executable     # Python of the real installation
SAMPLES = os.path.join(ROOT, "media", "takes")


def emit(event, **k): print(json.dumps({"event": event, **k}), flush=True)
def opt(args, name, default=None): return args[args.index(name) + 1] if name in args else default


def install(home):
    """The plugin runs `<home>/venv/Scripts/python -m mangomotion ...` in its own Tracker folder. This Python starts us instead of the package."""
    if not os.path.exists(os.path.join(home, "venv", "Scripts", "python.exe")): subprocess.check_call([sys._base_executable, "-m", "venv", "--without-pip", os.path.join(home, "venv")])
    with open(os.path.join(home, "venv", "Lib", "site-packages", "sitecustomize.py"), "w") as f:
        f.write(f"""import os, sys
if "mangomotion" in sys.orig_argv:
    code = 1
    try:
        sys.path.insert(0, {HERE!r}); sys.dont_write_bytecode = True
        import fake_studio
        fake_studio.REAL = {sys.executable!r}; fake_studio.main(sys.orig_argv[sys.orig_argv.index("mangomotion") + 1:]); code = 0
    except SystemExit as e: code = e.code if isinstance(e.code, int) else int(bool(e.code))
    except BaseException:
        import traceback; traceback.print_exc()
    sys.stdout.flush(); os._exit(code)
""")
    shutil.copyfile(os.path.join(os.path.dirname(sys.prefix), "ready.json"), os.path.join(home, "ready.json"))


def mode():
    try: return open(os.path.join(os.path.dirname(sys.prefix), "mode.txt")).read().strip()
    except OSError: return ""


def session_json(folder, name, height, cams):
    os.makedirs(folder, exist_ok=True)
    data = {"version": 1, "kind": "session", "name": name, "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "performer_height_cm": height,
            "cameras": [{"id": c["id"], "label": c["label"], "type": c["type"], "role": c["role"], "file": c["id"] + ".webm", "width": 1920, "height": 1080,
                         "fps": 30.0, "start": 0.01, "start_uncertainty": 0.02} for c in cams]}
    with open(os.path.join(folder, "session.json"), "w") as f: json.dump(data, f)


class Studio:
    def __init__(self, takes, port):
        self.takes, self.t0, self.port, self.lock = takes, time.time(), port, threading.RLock()
        self.token, self.code = secrets.token_urlsafe(16), "K7Q2"
        self.removed, self.edits, self.usb, self.rec, self.stopped, self.last = set(), {}, set(), None, 0, None
        self.join, self.quit = "https://192.168.1.10:8443/j/" + self.code, threading.Event()

    def cameras(self):
        up = 1.0 if not self.stopped else min(1.0, (time.time() - self.stopped) / 4)
        found = [("cam1", "Pixel 7", "phone", .82, 4.0), ("cam2", "Galaxy A52", "phone", .64, 7.0), ("cam3", "Old Moto", "phone", .14, 11.0)]
        found = [c for i, c in enumerate(found) if time.time() - self.t0 > 1 + 1.5 * i] + [(f"usb{i}", f"USB camera {i}", "usb", None, 1.0) for i in sorted(self.usb)]
        return [{"id": i, "label": n, "type": t, "role": "body", "connected": True, "ready": True, "recording": bool(self.rec), "battery": b, "width": 1920,
                 "height": 1080, "fps": 30.0, "sync_ms": s, "upload": up if t == "phone" else 1.0, "error": None, "warnings": [f"{n} battery is low ({b * 100:.0f}%)"] if b and b < .2 else [], "thumb": "/api/thumb/" + i, **self.edits.get(i, {})}
                for i, n, t, b, s in found if i not in self.removed]

    def state(self):
        if self.stopped and time.time() - self.stopped > 4:
            self.last["complete"] = True; self.stopped = 0
        left = self.rec["t"] - time.time() if self.rec else 0
        return {"phase": "countdown" if left > 0 else "recording" if self.rec else "finishing" if self.stopped else "idle", "countdown": max(0, left), "notices": [], "warnings": [],
                "recording": bool(self.rec) and left <= 0, "session": self.rec and self.rec["name"], "join_url": self.join, "elapsed": max(0, -left),
                "cameras": self.cameras(), "last_session": self.last}

    def post(self, path, b):
        if path == "/api/usb": (self.usb.add if b["enabled"] else self.usb.discard)(b["index"])
        elif path == "/api/camera": self.edits.setdefault(b["id"], {}).update({k: b[k] for k in ("label", "role") if k in b})
        elif path == "/api/camera/remove": self.removed.add(b["id"])
        elif path == "/api/record/start":
            if mode() == "refuse": return {"ok": False, "error": "Old Moto is out of storage. Free some space on that phone."}
            if self.rec: return {"ok": False, "error": "Already recording"}
            self.rec = {"name": b["name"], "t": time.time() + max(1, b.get("countdown", 5)), "height": b.get("height_cm")}
        elif path == "/api/record/stop":
            if not self.rec: return {"ok": False, "error": "Nothing is recording"}
            if time.time() < self.rec["t"]: self.rec = None; return {"ok": True}
            folder = os.path.join(self.takes, self.rec["name"]); session_json(folder, self.rec["name"], self.rec["height"], self.cameras())
            self.last = {"name": self.rec["name"], "path": folder, "complete": False, "warnings": []}; self.rec, self.stopped = None, time.time()
        elif path == "/api/shutdown": self.quit.set()
        else: return {"ok": False, "error": "Unknown request"}
        return {"ok": True}

    def picture(self, path):
        import cv2, numpy as np
        if path == "/api/qr.png":
            q = cv2.QRCodeEncoder_create().encode(self.join)
            q = cv2.copyMakeBorder(q, 2, 2, 2, 2, cv2.BORDER_CONSTANT, value=255)
            return cv2.imencode(".png", cv2.resize(q, None, fx=8, fy=8, interpolation=cv2.INTER_NEAREST))[1].tobytes()
        k = int(path[-1]); img = np.full((180, 320, 3), (70 + 30 * k, 90, 120 - 20 * k), np.uint8); x = 160 + int(60 * np.sin(time.time() + k))
        cv2.circle(img, (x, 50), 16, (220, 220, 230), -1); cv2.line(img, (x, 66), (x, 115), (220, 220, 230), 12)
        for dx in (-20, 20): cv2.line(img, (x, 115), (x + dx, 165), (220, 220, 230), 9); cv2.line(img, (x, 75), (x + 2 * dx, 95), (220, 220, 230), 7)
        return cv2.imencode(".jpg", img)[1].tobytes()


def studio(a):
    if mode() == "nostart": emit("error", message="Port 8443 is in use by another program. Close it and try again."); sys.exit(1)
    s = Studio(opt(a, "--takes-dir"), int(opt(a, "--port", 8443)))

    class H(BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def reply(self, code, data, kind="application/json"):
            data = data if isinstance(data, bytes) else json.dumps(data).encode()
            self.send_response(code); self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
        def go(self, body):
            if mode() == "hang" and time.time() - s.t0 > 12: time.sleep(60)
            if self.headers.get("X-MangoMotion-Token") != s.token: return self.reply(403, {"ok": False, "error": "Wrong token"})
            with s.lock:
                if body is not None: return self.reply(200, s.post(self.path, body))
                if self.path == "/api/state": return self.reply(200, s.state())
                if self.path == "/api/usb": return self.reply(200, {"devices": [{"index": 0, "name": "Integrated Camera"}, {"index": 1, "name": "USB HD Webcam"}]})
                self.reply(200, s.picture(self.path), "image/png" if "qr" in self.path else "image/jpeg")
        def do_GET(self): self.go(None)
        def do_POST(self): self.go(json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}"))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H); srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"
    emit("studio", control=url, token=s.token, operator_url=f"{url}/?token={s.token}", join_url=s.join, qr_png="")
    stop = opt(a, "--stop-file")
    while not s.quit.wait(.2) and not (stop and os.path.exists(stop)):
        if mode() == "crash" and time.time() - s.t0 > 12: print("Traceback: fake crash", file=sys.stderr, flush=True); os._exit(3)
    emit("done", files=[])


def videos(a):
    """Positional arguments of `session`."""
    out, i = [], 0
    while i < len(a):
        if a[i].startswith("--"): i += 2
        else: out.append(a[i]); i += 1
    return out


def main(a):
    cmd, a = a[0], a[1:]
    real = cmd == "studio" and mode() == "real"
    if cmd == "studio" and not real: studio(a)
    elif cmd == "devices": emit("devices", devices=[{"index": 0, "name": "Integrated Camera"}])
    elif cmd == "session":
        folder = os.path.join(opt(a, "--out"), opt(a, "--name")); face = opt(a, "--face"); emit("status", message="Copying the videos")
        cams = [{"id": f"cam{i + 1}", "label": os.path.basename(v), "type": "file", "role": "body"} for i, v in enumerate(videos(a))]
        if face: cams.append({"id": f"cam{len(cams) + 1}", "label": os.path.basename(face), "type": "file", "role": "face"})
        session_json(folder, opt(a, "--name"), float(opt(a, "--height", 0)) or None, cams); emit("done", files=[os.path.join(folder, "session.json")])
    elif cmd == "multi":
        cams = json.load(open(os.path.join(opt(a, "--session"), "session.json")))["cameras"]; m = opt(a, "--mode", "both"); files = []
        for i, text in enumerate(["Finding the person in every camera", "Working out where the cameras stand", "Combining the cameras", "Smoothing"]):
            emit("status", message=text)
            for k in range(6): emit("progress", value=(i * 6 + k + 1) / 24); time.sleep(.15)
        emit("quality", score=86, advice=["Camera 'Old Moto' saw the performer only part of the time. Put it a step further back."],
             cameras=[{"id": c["id"], "used": True, "reproj_px": 3.1 + i, "coverage": .97 - .2 * i, "note": ""} for i, c in enumerate(cams)])
        for kind in ("body", "face"):
            if m in (kind, "both"):
                src = next(os.path.join(SAMPLES, f) for f in sorted(os.listdir(SAMPLES)) if f.endswith(f"_{kind}.vmtake.json"))
                files.append(os.path.join(opt(a, "--out-dir"), f"{opt(a, '--name')}_{kind}.vmtake.json")); shutil.copyfile(src, files[-1])
        emit("done", files=files)
    elif cmd in ("export", "offline") or real:       # the real one is quick
        sys.exit(subprocess.call([REAL, "-B", "-m", "mangomotion", cmd, *a], cwd=TRACKER, env={k: v for k, v in os.environ.items() if k != "MANGOMOTION_HOME"}))
    else: emit("error", message=f"The fake tracker has no '{cmd}'"); sys.exit(1)


if __name__ == "__main__":
    install(sys.argv[2]) if sys.argv[1:2] == ["--install"] else main(sys.argv[1:])
