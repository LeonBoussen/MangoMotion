"""Shared by the studio tests: a studio process, a minimal Chrome driver, and a reader for the frame number that the
fake camera shows. All tabs of one Chrome share that fake camera, so equal numbers were taken at the same moment."""
import asyncio
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

import aiohttp
import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHROMES = [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
           r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"]


def chrome_path():
    return next((p for p in CHROMES if os.path.exists(p)), None) or shutil.which("chromium")


class Server:
    """`python -m vidmocap studio` on 127.0.0.1 only, so that Windows Firewall has no reason to ask anything."""

    def __init__(self, folder, usb="", port=0):
        self.takes = os.path.join(str(folder), "takes")
        env = {**os.environ, "VIDMOCAP_FAKE_USB": usb, "VIDMOCAP_STUDIO_DIR": os.path.join(str(folder), "data")}
        self.p = subprocess.Popen([sys.executable, "-m", "vidmocap", "studio", "--takes-dir", self.takes, "--host",
                                   "127.0.0.1", "--port", str(port), "--stdin-stop"], cwd=ROOT, env=env,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        while True:
            self.ready = json.loads(self.p.stdout.readline())
            if self.ready["event"] == "studio":
                break
        self.control, self.token = self.ready["control"], self.ready["token"]

    def api(self, path, body=None):
        r = urllib.request.Request(f"{self.control}/api/{path}", None if body is None else json.dumps(body).encode(),
                                   {"X-VidMocap-Token": self.token, "Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=20) as f:
            return json.loads(f.read())

    def wait(self, test, timeout=30):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            s = self.api("state")
            if test(s):
                return s
            time.sleep(0.1)
        raise AssertionError(f"timeout, state: {json.dumps(s)}")

    def close(self):
        self.p.stdin.close()
        try:
            return self.p.wait(40)
        except subprocess.TimeoutExpired:
            self.p.kill()
            raise


class Chrome:
    """Headless Chrome with its own profile and a fake camera, driven over the DevTools socket."""

    def __init__(self, video=None, extra=()):
        self.profile = tempfile.mkdtemp(prefix="vmchrome_", dir=os.environ.get("VIDMOCAP_TEST_TMP"))
        args = [chrome_path(), "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={self.profile}",
                "--no-first-run", "--no-default-browser-check", "--use-fake-device-for-media-stream",
                "--use-fake-ui-for-media-stream", "--disable-background-timer-throttling", "--mute-audio",
                "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding", *extra]
        if video:
            args.append(f"--use-file-for-fake-video-capture={os.path.abspath(video)}")
        self.p = subprocess.Popen([*args, "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.n, self.waiting, self.log = 0, {}, []

    async def __aenter__(self):
        port = os.path.join(self.profile, "DevToolsActivePort")
        for _ in range(200):
            if os.path.exists(port) and os.path.getsize(port) > 10:
                break
            await asyncio.sleep(0.1)
        lines = open(port).read().split()
        self.http = aiohttp.ClientSession()
        self.ws = await self.http.ws_connect(f"ws://127.0.0.1:{lines[0]}{lines[1]}", max_msg_size=0)
        self.reader = asyncio.ensure_future(self._read())
        return self

    async def __aexit__(self, *_):
        try:
            await asyncio.wait_for(self.cmd("Browser.close"), 5)
        except (asyncio.TimeoutError, ConnectionError, RuntimeError):
            pass
        self.reader.cancel()
        await self.http.close()
        try:
            await asyncio.to_thread(self.p.wait, 10)
        except subprocess.TimeoutExpired:
            self.p.kill()
        shutil.rmtree(self.profile, ignore_errors=True)

    async def _read(self):
        async for raw in self.ws:
            m = json.loads(raw.data)
            if m.get("id") in self.waiting:
                self.waiting.pop(m["id"]).set_result(m)
            elif m.get("method") == "Page.javascriptDialogOpening":  # "leave this page?"
                await self.ws.send_json({"id": 0, "method": "Page.handleJavaScriptDialog",
                                         "params": {"accept": True}, "sessionId": m["sessionId"]})
            elif m.get("method") in ("Runtime.exceptionThrown", "Log.entryAdded", "Runtime.consoleAPICalled"):
                self.log.append(json.dumps(m["params"])[:600])

    async def cmd(self, method, session=None, **params):
        self.n += 1
        fut = self.waiting[self.n] = asyncio.get_running_loop().create_future()
        await self.ws.send_json({"id": self.n, "method": method, "params": params,
                                 **({"sessionId": session} if session else {})})
        m = await asyncio.wait_for(fut, 40)
        if "error" in m:
            raise RuntimeError(m["error"])
        return m["result"]

    async def tab(self, url, w=844, h=390, scale=1, mobile=True, separate=True, inject=None):
        """A window with its own storage, like another phone."""
        ctx = {"browserContextId": (await self.cmd("Target.createBrowserContext"))["browserContextId"]} if separate else {}
        t = await self.cmd("Target.createTarget", url="about:blank", newWindow=True, **ctx)
        s = (await self.cmd("Target.attachToTarget", targetId=t["targetId"], flatten=True))["sessionId"]
        tab = Tab(self, s, t["targetId"])
        for d in ("Page", "Runtime", "Log", "Network"):
            await tab.cmd(d + ".enable")
        await tab.cmd("Security.setIgnoreCertificateErrors", ignore=True)
        await tab.cmd("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=scale, mobile=mobile)
        if inject:
            await tab.cmd("Page.addScriptToEvaluateOnNewDocument", source=inject)
        if url:
            await tab.cmd("Page.navigate", url=url)
            await tab.until("document.readyState === 'complete' && location.href !== 'about:blank'")
        return tab


class Tab:
    def __init__(self, chrome, session, target):
        self.chrome, self.session, self.target = chrome, session, target

    async def cmd(self, method, **params):
        return await self.chrome.cmd(method, self.session, **params)

    async def js(self, code):
        r = await self.cmd("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True, userGesture=True)
        if "exceptionDetails" in r:
            raise RuntimeError(json.dumps(r["exceptionDetails"])[:800])
        return r["result"].get("value")

    async def until(self, code, timeout=25):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if await self.js(code):
                return
            await asyncio.sleep(0.1)
        raise AssertionError(f"timeout: {code}; page: {await self.js('document.body.innerText')}; {self.chrome.log[-5:]}")

    async def shot(self, path):
        r = await self.cmd("Page.captureScreenshot", format="png")
        with open(path, "wb") as f:
            f.write(base64.b64decode(r["data"]))

    async def offline(self, on):
        """Cuts the network for every window of this Chrome."""
        await self.cmd("Network.emulateNetworkConditions", offline=on, latency=0, downloadThroughput=-1,
                       uploadThroughput=-1)

    async def start_camera(self):
        await self.js("document.getElementById('go').click()")
        await self.until("document.getElementById('state').textContent === 'READY'")


def clock_video(path, seconds=20, w=640, h=360, fps=30):
    """MJPEG with movement and, along the bottom, the frame number as 16 black or white blocks."""
    bg = cv2.resize(np.random.default_rng(0).integers(60, 150, (9, 16, 3), np.uint8), (w, h),
                    interpolation=cv2.INTER_CUBIC)
    k = w // 24
    with open(path, "wb") as f:
        for n in range(fps * seconds):
            im, t = bg.copy(), n / fps
            cv2.circle(im, (int(w * (.5 + .3 * np.sin(t * 1.7))), int(h * (.45 + .2 * np.sin(t * 2.3)))), h // 7,
                       (230, 200, 60), -1)
            for b in range(-1, 17):
                on = b == -1 or (b < 16 and n >> b & 1)
                cv2.rectangle(im, (k * (b + 4), h - k), (k * (b + 5), h), (255,) * 3 if on else (0,) * 3, -1)
            f.write(cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes())
    return str(path)


def frame_numbers(path):
    """The number shown in every frame of a recorded file."""
    cap, out = cv2.VideoCapture(path), []
    while True:
        ok, im = cap.read()
        if not ok:
            return np.array(out)
        k, h = im.shape[1] / 24, im.shape[0]
        bits = [im[int(h - k * .7):int(h - k * .3), int(k * (b + 4.3)):int(k * (b + 4.7))].mean() > 128 for b in range(16)]
        out.append(sum(v << b for b, v in enumerate(bits)))


def session_clocks(folder):
    """{camera: (session time of every frame, number shown)}"""
    with open(os.path.join(folder, "session.json"), encoding="utf-8") as f:
        s = json.load(f)
    out = {}
    for c in s["cameras"]:
        with open(os.path.join(folder, c["times"])) as f:
            t = np.array(json.load(f)["t"])
        n = frame_numbers(os.path.join(folder, c["file"]))
        assert len(n) == len(t), (c["id"], len(n), len(t))
        out[c["id"]] = (c["start"] + t, n)
    return s, out


def sync_errors(clocks):
    """Milliseconds between the times that different files give to the same number, for each pair (median, worst)."""
    ids, out = list(clocks), {}
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            ta, tb = ({n: t for t, n in zip(*clocks[x])} for x in (a, b))
            d = np.array([ta[n] - tb[n] for n in ta if n in tb]) * 1000
            out[a, b] = (round(float(np.median(d)), 2), round(float(np.abs(d).max()), 2)) if len(d) else None
    return out
