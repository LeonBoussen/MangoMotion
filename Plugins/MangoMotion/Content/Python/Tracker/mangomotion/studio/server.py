# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Two listeners. LAN: HTTPS, phones only, every request needs the join code or the phone's own secret.
Control: plain HTTP on 127.0.0.1, every call needs the token. They share the Studio object but no routes."""
import asyncio
import io
import json
import os
import secrets
import shutil
import sys
import threading
import time
from collections import deque

from aiohttp import WSMsgType, web

from . import net, usb
from .clock import ClockSync
from ..events import emit, status
from .session import (MAX_CHUNK, MAX_JSON, MAX_RATE, PhoneTrack, Recording, Refused, UsbTrack, clean_label, number)

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
ROLES = ("body", "face")
MAX_CAMERAS = 6
AWAY = 5.0               # seconds without a message before a phone counts as gone
STALL = 60.0             # seconds without upload progress before a session is closed without the missing part
MIN_FREE = 2 << 30       # refuse to start with less disk space
STOP_FREE = 500 << 20    # stop recording with less
MAX_THUMB = 200 << 10


def same(a, b):
    return secrets.compare_digest(str(a or "").encode(), str(b or "").encode())


class Limiter:
    """At most `count` events per `per` seconds for each key."""

    def __init__(self, count, per):
        self.count, self.per, self.log = count, per, {}

    def blocked(self, key):
        q = self.log.get(key)
        while q and q[0] < time.monotonic() - self.per:
            q.popleft()
        return bool(q) and len(q) >= self.count

    def hit(self, key):
        if len(self.log) > 1000:
            self.log = {k: v for k, v in self.log.items() if v and v[-1] > time.monotonic() - self.per}
        self.log.setdefault(key, deque(maxlen=self.count)).append(time.monotonic())


class Phone:
    type = "phone"

    def __init__(self, cam_id, label, role):
        self.id, self.label, self.role = cam_id, label, role
        self.secret = secrets.token_urlsafe(24)
        self.clock, self.page = ClockSync(), None
        self.ws, self.outbox, self.seen = None, deque(maxlen=20), 0.0
        self.info, self.jpeg, self.jpeg_at, self.uploads = {}, None, 0.0, 0
        self.tracks = {}         # recording id -> (PhoneTrack, Recording)
        self.current = None      # recording id while recording
        self.lost_note = 0.0

    @property
    def connected(self):
        return time.monotonic() - self.seen < AWAY

    @property
    def ready(self):
        return self.connected and bool(self.info.get("ready"))

    def track(self):
        return self.tracks[self.current][0] if self.current else None


class Usb:
    type = "usb"
    connected = True

    def __init__(self, cam_id, camera):
        self.id, self.label, self.role, self.camera = cam_id, clean_label(camera.device, "USB camera"), "body", camera

    @property
    def ready(self):
        return self.camera.ready

    @property
    def jpeg(self):
        return self.camera.jpeg


class Studio:
    def __init__(self, takes_dir, devices, opener, clock=time.perf_counter):
        self.takes, self.devices, self.opener, self.clock = os.path.abspath(takes_dir), devices, opener, clock
        self.code, self.token = secrets.token_urlsafe(9), secrets.token_urlsafe(24)
        self.cams, self.count = {}, 0
        self.active = None       # Recording that runs or still receives uploads
        self.last, self.before, self.writing = None, None, asyncio.Lock()
        self.join_url, self.qr, self.notices = "", b"", []
        self.closing = asyncio.Event()
        self.jobs = set()
        self.busy_usb = asyncio.Lock()

    # ---- state ----
    def phase(self):
        a = self.active
        if a is None:
            return "idle"
        if a.t1 is not None:
            return "finishing"
        return "countdown" if self.clock() < a.t0 else "recording"

    def camera_state(self, c):
        track = next((t for t in self.active.tracks if t.cam_id == c.id), None) if self.active else None
        now, live = self.clock(), self.phase() == "recording"
        out = {"id": c.id, "label": c.label, "type": c.type, "role": c.role, "connected": c.connected, "ready": c.ready,
               "recording": False, "battery": None, "width": 0, "height": 0, "fps": 0.0, "sync_ms": None,
               "upload": 1.0, "error": None, "thumb": f"/api/thumb/{c.id}", "warnings": []}
        warn = out["warnings"].append
        if c.type == "usb":
            cam = c.camera
            out.update(width=cam.size[0], height=cam.size[1], fps=round(cam.fps, 1), sync_ms=0.0, error=cam.error,
                       recording=bool(track) and live and c.ready, index=cam.index)
            if track and cam.writer and cam.writer.lost:
                warn(f"{c.label} has lost {cam.writer.lost} pictures: this PC is too busy")
        else:
            i = c.info
            unc = c.clock.uncertainty_ms if c.clock.ready else None
            out.update(battery=i.get("battery"), width=i.get("w") or 0, height=i.get("h") or 0, fps=i.get("fps") or 0.0,
                       sync_ms=None if unc is None else round(unc, 1), error=i.get("error"),
                       recording=live and bool(track) and i.get("rec") == track.rec,
                       upload=round(track.live_upload if track and self.active.t1 is None else
                                    min((t.upload for t, _ in c.tracks.values()), default=1.0), 3))
            if not c.connected:
                out["error"] = "Not connected. " + ("It keeps recording by itself; its video arrives when it is back."
                                                    if track and not track.complete else
                                                    "Open the page on the phone again, or scan the code again.")
            else:
                if i.get("hidden"):
                    warn(f"{c.label}: the camera page is not on the screen of the phone")
                if i.get("battery") is not None and i["battery"] < 0.2 and not i.get("charging"):
                    warn(f"{c.label} battery is low ({i['battery'] * 100:.0f}%)")
                if i.get("full"):
                    warn(f"{c.label} is almost out of storage")
                if c.ready and unc is not None and unc > 25:
                    warn(f"{c.label} has a slow Wi-Fi connection, so its timing is less exact")
                if track and live and now > self.active.t0 + 3 and i.get("rec") != track.rec:
                    warn(f"{c.label} is not recording")
        if c.ready:
            if 0 < out["width"] < out["height"] and c.role == "body":
                warn(f"{c.label} is not in landscape")
            if 0 < max(out["width"], out["height"]) < 1280:
                warn(f"{c.label} has a low resolution ({out['width']} x {out['height']})")
            if 1 < out["fps"] < 24:
                warn(f"{c.label} gives only {out['fps']:.0f} pictures per second: more light usually helps")
        return out

    def state(self):
        a, phase, now = self.active, self.phase(), self.clock()
        cams = [self.camera_state(c) for c in self.cams.values()]
        up = [t.upload for t in a.tracks] if a else []
        notices = list(self.notices)
        if self.free() < MIN_FREE:
            notices.append(f"The disk is almost full ({self.free() / 2**30:.1f} GB free).")
        return {"recording": phase == "recording", "session": a.name if a else None, "join_url": self.join_url,
                "elapsed": round(max(0.0, (a.t1 or now) - a.t0), 2) if a else 0.0, "cameras": cams,
                "last_session": self.last, "phase": phase,
                "countdown": round(max(0.0, a.t0 - now), 2) if phase == "countdown" else 0.0,
                "upload": round(sum(up) / len(up), 3) if up else 1.0,
                "warnings": [w for c in cams for w in c["warnings"]], "notices": notices}

    def free(self):
        try:
            return shutil.disk_usage(self.takes).free
        except OSError:
            return 0

    # ---- cameras ----
    def _room(self):
        if len(self.cams) >= MAX_CAMERAS:
            gone = next((c for c in self.cams.values() if not c.connected and not self._in_use(c)), None)
            if gone is None:
                raise Refused(f"There are already {MAX_CAMERAS} cameras. Remove one first.")
            del self.cams[gone.id]
        self.count += 1
        return f"cam{self.count}"

    def _in_use(self, c):
        return (self.active and any(t.cam_id == c.id for t in self.active.tracks)) or \
            (c.type == "phone" and any(not t.complete for t, _ in c.tracks.values()))

    def join(self, label, role):
        cam_id = self._room()
        used = {c.label for c in self.cams.values()}
        n = next(i for i in range(1, 99) if f"Phone {i}" not in used)
        p = Phone(cam_id, clean_label(label, f"Phone {n}"), role if role in ROLES else "body")
        self.cams[cam_id] = p
        status(f"{p.label} joined")
        return p

    def by_secret(self, secret):
        return next((c for c in self.cams.values() if c.type == "phone" and same(c.secret, secret)), None)

    async def set_usb(self, index, enabled):
        async with self.busy_usb:
            have = next((c for c in self.cams.values() if c.type == "usb" and c.camera.index == index), None)
            if enabled and not have:
                dev = next((d for d in await asyncio.to_thread(self.devices) if d["index"] == index), None)
                if dev is None:
                    raise Refused("That camera is not connected.")
                cam_id = self._room()
                self.cams[cam_id] = Usb(cam_id, usb.UsbCamera(index, dev["name"], self.opener, self.clock))
            elif have and not enabled:
                await self.remove(have.id)

    async def remove(self, cam_id):
        c = self.cams.get(cam_id)
        if c is None:
            raise Refused("That camera is not in the list.")
        if self._in_use(c) and (self.active or c.connected):
            raise Refused("This camera is busy with a recording. Try again when its video has arrived.")
        del self.cams[cam_id]
        if c.type == "usb":
            await asyncio.to_thread(c.camera.close)
        else:
            self.send(c, {"t": "bye"})

    def edit(self, c, label=None, role=None):
        if label is not None:
            c.label = clean_label(label, c.label)
        if role in ROLES:
            c.role = role
        if c.type == "phone":
            self.send(c, self.you(c))

    # ---- recording ----
    async def start(self, name, height, countdown):
        if self.active:
            raise Refused("A recording is still running." if self.active.t1 is None else
                          "The last recording is still coming in. Please wait a moment.")
        cams = [c for c in self.cams.values() if c.ready]
        if not cams:
            raise Refused("No camera is ready yet. Scan the code with a phone or switch on a USB camera.")
        if height is not None and number(height, 40, 300) is None:
            raise Refused("Please give the height in centimetres, for example 178.")
        os.makedirs(self.takes, exist_ok=True)
        if self.free() < MIN_FREE:
            raise Refused(f"The disk is almost full ({self.free() / 2**30:.1f} GB free). Make some room first.")
        try:
            r = Recording(self.takes, name, height)
        except OSError as e:
            raise Refused(f"Cannot create the folder for this recording ({e.strerror}).") from e
        r.t0 = self.clock() + max(1.0, countdown)
        r.notes = [f"{c.label} was not ready and is not in this recording." for c in self.cams.values() if not c.ready]
        for c in cams:
            if c.type == "usb":
                t = UsbTrack(c.id, c.label, c.role, c.camera, r.incoming)
                c.camera.record(t.path, r.t0)
            else:
                t = PhoneTrack(c.id, c.label, c.role, c.clock, r.incoming, c)
                c.tracks[t.rec], c.current = (t, r), t.rec
            r.tracks.append(t)
        self.active, self.before, self.last = r, self.last, None
        for c in cams:
            if c.type == "phone":
                self.send(c, self.rec_message(c))
        status(f"Recording {r.name} with {len(cams)} camera{'s' * (len(cams) > 1)}")
        return r

    def rec_message(self, c):
        track, r = c.tracks[c.current]
        now = self.clock()
        return {"t": "rec", "rec": track.rec, "name": r.name, "in": round((r.t0 - now) * 1000, 1),
                "at": round(c.clock.to_phone(r.t0), 2) if c.clock.best else None}

    async def stop(self, note=None):
        r = self.active
        if r is None or r.t1 is not None:
            return
        if self.clock() < r.t0:
            return await self.cancel(r)
        r.t1 = self.clock()
        if note:
            r.notes.append(note)
        self.last = {"name": r.name, "path": r.folder.replace("\\", "/"), "complete": False, "warnings": []}
        for t in r.tracks:
            if t.type == "phone":
                t.progress = time.monotonic()
                t.owner.current = None
                self.send(t.owner, {"t": "stop", "rec": t.rec})
        self.spawn(self._finish_usb(r))
        status("Receiving the videos")

    async def cancel(self, r):
        r.t1 = min(r.t0, self.clock())      # now, or a USB camera would wait for the countdown to end
        for t in r.tracks:
            if t.type == "phone":
                t.owner.current = None
                t.owner.tracks.pop(t.rec, None)
                self.send(t.owner, {"t": "cancel", "rec": t.rec})
        await self._finish_usb(r)
        await asyncio.to_thread(r.discard)
        self.active, self.last = None, self.before
        status("Recording cancelled")

    async def _finish_usb(self, r):
        await asyncio.gather(*(asyncio.to_thread(t.finish, r.t1) for t in r.tracks if t.type == "usb"))

    async def write(self, r):
        async with self.writing:
            before = r.written
            try:
                result = await asyncio.to_thread(r.write)
            except OSError as e:
                result = {"name": r.name, "path": r.folder.replace("\\", "/"), "complete": False,
                          "warnings": [f"The recording could not be written: {e.strerror}"]}
        if self.active is r:
            self.active = None
        if self.active is None and (self.last is None or self.last["name"] == r.name or before == 0):
            self.last = result
        emit("session", **result)

    def spawn(self, coro):
        t = asyncio.ensure_future(coro)
        self.jobs.add(t)
        t.add_done_callback(self.jobs.discard)
        return t

    async def run(self):
        """Housekeeping, four times per second."""
        busy = None
        while True:
            await asyncio.sleep(0.25)
            r = self.active
            if r and r.t1 is None and self.free() < STOP_FREE:
                await self.stop("Recording stopped because the disk is full.")
            if r and r.t1 is not None and r.t1 > r.t0 and busy is not r:
                for t in r.tracks:
                    if t.type == "phone" and not t.complete:
                        idle, o = time.monotonic() - t.progress, t.owner
                        empty = o.connected and o.info.get("rec") != t.rec and not t.pending  # nothing left to send
                        t.gave_up = idle > (min(STALL, 10) if empty else STALL)
                if r.settled:
                    busy = r
                    self.spawn(self.write(r))

    def arrived(self, track, r):
        """A phone that had been given up delivered the rest after all."""
        if track.gave_up and track.complete:
            track.gave_up = False
            self.spawn(self.write(r))

    # ---- talking to phones ----
    def send(self, p, msg):
        if p.ws is not None and not p.ws.closed:
            self.spawn(self._send(p.ws, msg))
        else:
            p.outbox.append(msg)

    @staticmethod
    async def _send(ws, msg):
        try:
            await ws.send_json(msg)
        except (ConnectionError, RuntimeError):
            pass

    def you(self, p):
        return {"t": "you", "id": p.id, "label": p.label, "role": p.role}

    def hello(self, p, page):
        """The phone (re)opened a connection. A new page has a new clock."""
        if page != p.page:
            p.page, p.clock, p.info = page, ClockSync(), {}
        p.seen = time.monotonic()
        out = [self.you(p)]
        if p.current and self.active and self.active.t1 is None and p.info.get("rec") is None:
            if p.track().clock is p.clock:
                out.append(self.rec_message(p))
        return out

    def handle(self, p, m, arrived):
        """One message from a phone; returns the replies."""
        kind, p.seen = m.get("t"), time.monotonic()
        if kind == "sync":
            prev, c0 = m.get("prev"), number(m.get("c"), -1e12, 1e12)
            if isinstance(prev, list) and len(prev) == 3 and all(number(x, -1e12, 1e12) is not None for x in prev):
                p.clock.add(*prev)
            if c0 is None:
                return []
            return [{"t": "sync", "c": c0, "s": (arrived + self.clock()) / 2, "rec": p.current}]
        if kind == "status":
            i = {k: bool(m.get(k)) for k in ("ready", "hidden", "charging", "full")}
            for k, hi in (("w", 16384), ("h", 16384), ("fps", 1000), ("battery", 1)):
                i[k] = number(m.get(k), 0, hi)
            i["error"] = clean_label(m["error"], None) if isinstance(m.get("error"), str) else None
            i["rec"] = m.get("rec") if m.get("rec") in p.tracks else None
            p.info = i
            left = m.get("left")
            if isinstance(left, dict):
                for rec, (t, _) in p.tracks.items():
                    t.pending = number(left.get(rec), 0, 1e12, 0)
        elif kind == "set":
            self.edit(p, m.get("label"), m.get("role"))
        return []


# ---------------------------------------------------------------- HTTP helpers
def fail(code, text):
    return web.json_response({"ok": False, "error": text}, status=code)


def page_file(name):
    with open(os.path.join(WEB, name), "rb") as f:
        return f.read()


def guard(hosts, scheme, csp):
    """Refuse other host names (DNS rebinding) and other web sites (CSRF); add the protective headers."""
    @web.middleware
    async def middleware(req, handler):
        origin = req.headers.get("Origin")
        if req.headers.get("Host", "").lower() not in hosts() or \
                (origin is not None and origin.lower() not in {f"{scheme}://{h}" for h in hosts()}):
            return web.Response(status=403, text="Forbidden")
        try:
            res = await handler(req)
        except Refused as e:
            res = web.json_response({"ok": False, "error": str(e)})
        except web.HTTPException as e:
            res = web.Response(status=e.status, text=e.reason)
        except (ValueError, KeyError, TypeError, AttributeError):
            res = fail(400, "The request was not understood.")
        if not res.prepared:
            res.headers.update({
                "Content-Security-Policy": csp(), "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
                "Cross-Origin-Resource-Policy": "same-origin", "Cross-Origin-Opener-Policy": "same-origin",
                "Permissions-Policy": "camera=(self), microphone=(), geolocation=()"})
        return res
    return middleware


CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; media-src 'self' blob:; "
       "connect-src 'self'{}; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def static(names):
    cache = {}

    async def handler(req):
        name = req.match_info["name"]
        if name not in names:  # a fixed list: the name never reaches the file system
            raise web.HTTPNotFound()
        if name not in cache:
            cache[name] = page_file(name)
        return web.Response(body=cache[name], content_type=TYPES[os.path.splitext(name)[1]], charset="utf-8")
    return handler


async def json_body(req, limit=MAX_JSON):
    raw = await read(req, limit)
    data = json.loads(raw or b"{}")
    if not isinstance(data, dict):
        raise ValueError("object expected")
    return data


async def read(req, limit):
    if (req.content_length or 0) > limit:
        raise web.HTTPRequestEntityTooLarge(limit, req.content_length)
    out = bytearray()
    async with asyncio.timeout(60):
        async for part in req.content.iter_any():
            out += part
            if len(out) > limit:
                raise web.HTTPRequestEntityTooLarge(limit, len(out))
    return bytes(out)


# ---------------------------------------------------------------- phones
def phone_app(st: Studio, host):
    bad = Limiter(20, 60)
    joins = Limiter(20, 60)
    app = web.Application(middlewares=[guard(lambda: {host()}, "https",
                                             lambda: CSP.format(f" wss://{host()}"))], client_max_size=MAX_JSON)

    def check(req, ok):
        if bad.blocked(req.remote):
            raise web.HTTPTooManyRequests()
        if not ok:
            bad.hit(req.remote)
        return ok

    def who(req):
        p = st.by_secret(req.headers.get("X-Cam-Secret"))
        if not check(req, p is not None):
            raise web.HTTPUnauthorized()
        return p

    async def page(req):
        if not check(req, same(req.match_info["code"], st.code)):
            return web.Response(status=404, text="This link is no longer valid. Please scan the code on the PC again.")
        return web.Response(body=page_file("phone.html"), content_type="text/html", charset="utf-8")

    async def join(req):
        m = await json_body(req, 4096)
        if not check(req, same(m.get("code"), st.code)):
            raise web.HTTPUnauthorized()
        if joins.blocked(req.remote):
            raise web.HTTPTooManyRequests()
        joins.hit(req.remote)
        p = st.join(m.get("label"), m.get("role"))
        return web.json_response({"ok": True, "id": p.id, "label": p.label, "role": p.role, "secret": p.secret})

    async def socket(req):
        ws = web.WebSocketResponse(max_msg_size=64 << 10)
        if bad.blocked(req.remote):
            raise web.HTTPTooManyRequests()
        await ws.prepare(req)
        p, rate = None, Limiter(200, 10)
        try:
            first = await ws.receive_json(timeout=5)
            p = st.by_secret(first.get("secret"))
            if p is None:
                bad.hit(req.remote)
                await ws.send_json({"t": "unknown"})
                return ws
            old, p.ws = p.ws, ws
            if old is not None:
                st.spawn(old.close(code=4001))
            for m in st.hello(p, str(first.get("page"))[:64]) + [p.outbox.popleft() for _ in range(len(p.outbox))]:
                await ws.send_json(m)
            async for raw in ws:
                now = st.clock()
                if raw.type != WSMsgType.TEXT or rate.blocked(0):
                    break
                rate.hit(0)
                m = json.loads(raw.data)
                if p.id not in st.cams:
                    await ws.send_json({"t": "bye"})
                    break
                for reply in st.handle(p, m, now):
                    await ws.send_json(reply)
        except (ValueError, TypeError, AttributeError, asyncio.TimeoutError, ConnectionError):
            pass
        finally:
            if p is not None and p.ws is ws:
                p.ws = None
                p.seen = min(p.seen, time.monotonic() - AWAY + 1.5)  # a short grace for a quick reconnect
            await ws.close()
        return ws

    async def poll(req):
        """The same messages without a WebSocket: iOS refuses those for a certificate it does not know."""
        now, p = st.clock(), who(req)
        m = await json_body(req, 64 << 10)
        out = st.hello(p, str(m["hello"])[:64]) if "hello" in m else []
        for x in list(m.get("msgs") or [])[:20]:
            out += st.handle(p, x, now)
        return web.json_response({"msgs": out + [p.outbox.popleft() for _ in range(len(p.outbox))]})

    async def thumb(req):
        p = who(req)
        if time.monotonic() - p.jpeg_at < 0.1:
            raise web.HTTPTooManyRequests()
        raw = await read(req, MAX_THUMB)
        if raw[:3] != b"\xff\xd8\xff":
            raise web.HTTPUnsupportedMediaType()
        p.jpeg, p.jpeg_at = raw, time.monotonic()
        return web.json_response({"ok": True})

    async def upload(req):
        p, q = who(req), req.query
        kind, seq, item = q.get("kind"), q.get("seq", ""), p.tracks.get(q.get("rec"))
        if item is None:
            return fail(410, "That recording is closed.")
        if kind not in ("v", "m", "d") or not (seq.isascii() and seq.isdigit()) or len(seq) > 6:
            return fail(400, "The request was not understood.")
        (track, r), seq = item, int(seq)
        if track.complete:  # a repeat whose first answer got lost
            return web.json_response({"ok": True, "seq": seq})
        if kind != "v":
            track.add_json(kind, seq, await json_body(req))
        elif seq not in track.sizes:
            allowed = (max(0.0, (r.t1 or st.clock()) - r.t0) + 60) * MAX_RATE
            if track.end and seq >= track.end["chunks"] or track.bytes + (req.content_length or 0) > allowed:
                return fail(413, "Too much data.")
            if st.free() < STOP_FREE // 2:
                return fail(507, "The disk of the PC is full.")
            if p.uploads >= 6:
                raise web.HTTPTooManyRequests()
            p.uploads += 1
            try:
                async with asyncio.timeout(60):  # a phone that lost its Wi-Fi must not keep a place for ever
                    await store(req, track, seq)
            except asyncio.TimeoutError:
                raise web.HTTPRequestTimeout() from None
            finally:
                p.uploads -= 1
        st.arrived(track, r)
        return web.json_response({"ok": True, "seq": seq})

    async def store(req, track, seq):
        final, tmp, size = track.chunk_path(seq), track.chunk_path(seq) + "." + secrets.token_hex(4), 0
        try:
            with open(tmp, "wb") as f:
                async for part in req.content.iter_chunked(1 << 18):
                    size += len(part)
                    track.progress = time.monotonic()
                    if size > MAX_CHUNK:
                        raise web.HTTPRequestEntityTooLarge(MAX_CHUNK, size)
                    await asyncio.to_thread(f.write, part)
            if size == 0 or req.content_length not in (None, size):
                raise ValueError("incomplete")
            os.replace(tmp, final)
            track.sizes[seq] = size
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)

    app.add_routes([web.get("/j/{code}", page), web.get("/s/{name}", static({"phone.js", "phone.css"})),
                    web.post("/p/join", join), web.get("/p/ws", socket), web.post("/p/poll", poll),
                    web.post("/p/thumb", thumb), web.post("/p/up", upload)])
    return app


# ---------------------------------------------------------------- the PC
def control_app(st: Studio, port):
    def hosts():
        return {f"127.0.0.1:{port()}", f"localhost:{port()}"}

    @web.middleware
    async def token(req, handler):
        if req.path.startswith("/api/") and not same(req.headers.get("X-MangoMotion-Token"), st.token):
            return fail(401, "The token is missing or wrong.")
        return await handler(req)

    app = web.Application(middlewares=[guard(hosts, "http", lambda: CSP.format("")), token], client_max_size=MAX_JSON)

    def ok(**kw):
        return web.json_response({"ok": True, **kw})

    async def page(req):
        return web.Response(body=page_file("operator.html"), content_type="text/html", charset="utf-8")

    async def state(req):
        return web.json_response(st.state())

    async def thumb(req):
        c = st.cams.get(req.match_info["id"])
        if c is None or not c.jpeg:
            raise web.HTTPNotFound()
        return web.Response(body=c.jpeg, content_type="image/jpeg")

    async def qr(req):
        return web.Response(body=st.qr, content_type="image/png")

    async def usb_list(req):
        on = {c.camera.index for c in st.cams.values() if c.type == "usb"}
        return web.json_response({"devices": [{**d, "enabled": d["index"] in on}
                                              for d in await asyncio.to_thread(st.devices)]})

    async def usb_set(req):
        m = await json_body(req)
        index = number(m.get("index"), 0, 99)
        if index is None or not isinstance(m.get("enabled"), bool):
            raise ValueError("index, enabled")
        await st.set_usb(int(index), m["enabled"])
        return ok()

    async def camera(req):
        m = await json_body(req)
        c = st.cams.get(str(m.get("id")))
        if c is None:
            raise Refused("That camera is not in the list.")
        if m.get("role") not in (None, *ROLES):
            raise Refused("The role is body or face.")
        st.edit(c, m.get("label"), m.get("role"))
        return ok()

    async def remove(req):
        await st.remove(str((await json_body(req)).get("id")))
        return ok()

    async def start(req):
        m = await json_body(req)
        r = await st.start(m.get("name"), m.get("height_cm"), number(m.get("countdown"), 0, 60, 5.0))
        return ok(name=r.name)

    async def stop(req):
        await st.stop()
        return ok()

    async def shutdown(req):
        st.closing.set()
        return ok()

    app.add_routes([web.get("/", page), web.get("/s/{name}", static({"operator.js", "operator.css"})),
                    web.get("/api/state", state), web.get("/api/thumb/{id}", thumb), web.get("/api/qr.png", qr),
                    web.get("/api/usb", usb_list), web.post("/api/usb", usb_set), web.post("/api/camera", camera),
                    web.post("/api/camera/remove", remove), web.post("/api/record/start", start),
                    web.post("/api/record/stop", stop), web.post("/api/shutdown", shutdown)])
    return app


# ---------------------------------------------------------------- running
async def listen(app, host, port, tls=None):
    """Bind to the wanted port, or the next free one. Returns (runner, port)."""
    runner = web.AppRunner(app, access_log=None, handle_signals=False, shutdown_timeout=2)
    await runner.setup()
    for p in ([port + i for i in range(10)] if port else [0]):
        site = web.TCPSite(runner, host, p, ssl_context=tls)
        try:
            await site.start()
            return runner, site._server.sockets[0].getsockname()[1]
        except OSError:
            await site.stop()
    await runner.cleanup()
    raise RuntimeError(f"No free port on {host} from {port} on. Is this PC still connected to the network?")


def watch_stdin(loop, event):
    try:
        while sys.stdin.buffer.read(1):
            pass
    except (OSError, ValueError, AttributeError):
        pass
    loop.call_soon_threadsafe(event.set)


def firewall_notice(port):
    """Plain advice when Windows would keep phones out, else None. Same check as `doctor`."""
    from .. import cli_doctor
    if port != cli_doctor.PORT:
        return (f"Port {cli_doctor.PORT} is in use, so this run uses {port}, which Windows Firewall keeps closed for phones. "
                "Close the other Mango Motion window (or restart the PC) and start again.")
    r = cli_doctor.check_firewall(cli_doctor.probe())
    return None if r["ok"] else f"{r['message']}. {r['fix']}."


def quiet(loop, context):
    """A phone that vanishes is normal; asyncio on Windows would print a traceback for it."""
    if not isinstance(context.get("exception"), ConnectionError):
        loop.default_exception_handler(context)


async def serve(a, devices, opener, ready=None):
    import segno

    from . import cert
    asyncio.get_running_loop().set_exception_handler(quiet)
    st = Studio(a.takes_dir, devices, opener)
    os.makedirs(st.takes, exist_ok=True)
    ip = a.host or net.lan_ip()
    ports = {}
    lan, ports["lan"] = await listen(phone_app(st, lambda: f"{ip}:{ports['lan']}"), ip, a.port, cert.ssl_context(ip))
    ctl, ports["ctl"] = await listen(control_app(st, lambda: ports["ctl"]), "127.0.0.1", a.control_port)
    st.join_url = f"https://{ip}:{ports['lan']}/j/{st.code}"
    buf = io.BytesIO()
    segno.make(st.join_url, error="m").save(buf, kind="png", scale=12, border=3)
    st.qr = buf.getvalue()
    qr_file = os.path.join(cert.data_dir(), f"qr_{ports['ctl']}.png")
    with open(qr_file, "wb") as f:
        f.write(st.qr)
    if not a.host and ip.startswith(("127.", "169.254.")):
        st.notices.append("This PC is not connected to a network, so phones cannot join. Connect it to your Wi-Fi first.")

    async def check_firewall():  # takes a few seconds, so the page opens first
        note = await asyncio.to_thread(firewall_notice, ports["lan"])
        if note:
            st.notices.append(note)
    advice = None if ip.startswith("127.") else asyncio.ensure_future(check_firewall())
    st.control_port = ports["ctl"]
    base = f"http://127.0.0.1:{ports['ctl']}"
    emit("studio", control=base, token=st.token, operator_url=f"{base}/?token={st.token}", join_url=st.join_url,
         qr_png=qr_file.replace("\\", "/"))
    if ready:
        ready(st)
    if a.stdin_stop:
        threading.Thread(target=watch_stdin, args=(asyncio.get_running_loop(), st.closing), daemon=True).start()
    keeper = asyncio.ensure_future(st.run())
    try:
        while not st.closing.is_set() and not (a.stop_file and os.path.exists(a.stop_file)):
            if keeper.done():
                keeper.result()
            try:
                await asyncio.wait_for(st.closing.wait(), 0.3)
            except asyncio.TimeoutError:
                pass
        await st.stop()
        end = time.monotonic() + 30  # let the last videos arrive, then save what there is
        while st.active and time.monotonic() < end + 60:
            if time.monotonic() > end:
                for t in st.active.tracks:
                    t.gave_up = True
            await asyncio.sleep(0.1)
    finally:
        keeper.cancel()
        if advice:
            advice.cancel()
        for c in list(st.cams.values()):
            if c.type == "usb":
                await asyncio.to_thread(c.camera.close)
        await lan.cleanup()
        await ctl.cleanup()
        if os.path.exists(qr_file):
            os.remove(qr_file)
    return st
