# Copyright 2026 Leon Boussen. All Rights Reserved.
"""One recording: collects what the cameras deliver and writes the session folder of docs/MULTICAM.md."""
import base64
import json
import os
import re
import secrets
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import media, usb
from .clock import ClockSync

MAX_CHUNK = 32 << 20
MAX_JSON = 1 << 20
MAX_PARALLEL = 3
MAX_RATE = 12e6          # bytes per second of recording that one phone may store
FIRST_LOOK, SECOND_LOOK = 25.0, 90.0  # seconds of video searched for the thumbnails
RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$", re.I)


class Refused(ValueError):
    """Plain English reason for the person at the PC or phone."""


def clean_label(text, fallback):
    text = "".join(c for c in str(text or "") if c.isprintable()).strip()
    return text[:40] or fallback


def clean_name(text):
    name = str(text or "").strip() or time.strftime("Session_%Y%m%d_%H%M")
    if len(name) > 64 or RESERVED.match(name) or name[0] == "." or name[-1] == "." or \
            any(c in '<>:"/\\|?*' or not c.isprintable() for c in name):
        raise Refused('Please use a simple name without these characters: < > : " / \\ | ? *')
    return name


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, allow_nan=False, indent=None if "t" in data else 1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def number(x, lo, hi, default=None):
    ok = isinstance(x, (int, float)) and not isinstance(x, bool) and np.isfinite(x) and lo <= x <= hi
    return x if ok else default


class PhoneTrack:
    """The footage of one phone in one recording. File names come from our own ids and counters only."""
    type = "phone"

    def __init__(self, cam_id, label, role, clock: ClockSync, folder, owner):
        self.cam_id, self.label, self.role, self.clock, self.owner = cam_id, label, role, clock, owner
        self.rec, self.folder = secrets.token_hex(12), os.path.join(folder, cam_id)
        os.makedirs(self.folder)
        self.sizes, self.meta, self.end = {}, {}, None  # chunk number -> bytes; thumbnails; the closing message
        self.pending, self.progress = 0, time.monotonic()
        self.notes, self.gave_up, self.started = [], False, False

    @property
    def bytes(self):
        return sum(self.sizes.values())

    @property
    def complete(self):
        return self.end is not None and all(i in self.sizes for i in range(self.end["chunks"])) and \
            all(i in self.meta for i in range(self.end["metas"]))

    @property
    def upload(self):
        if self.complete:
            return 1.0
        return min(self.live_upload, 0.99)

    @property
    def live_upload(self):
        """While recording: how much of what exists so far has arrived."""
        return self.bytes / (self.bytes + self.pending) if self.pending else 1.0

    def chunk_path(self, seq):
        return os.path.join(self.folder, f"{int(seq):06d}.part")

    def add_json(self, kind, seq, data):
        if not isinstance(data, dict):
            raise ValueError("object expected")
        self.progress = time.monotonic()
        if kind == "d":
            if self.end:
                return  # said before
            n = number(data.get("chunks"), 0, 200000)
            if n is None:
                raise ValueError("chunks")
            self.end = {"chunks": int(n), "metas": int(number(data.get("metas"), 0, 499, 0)),
                        "interrupted": bool(data.get("interrupted")),
                        "notes": [clean_label(x, "") for x in (data.get("notes") or [])[:10] if isinstance(x, str)]}
        elif len(self.meta) < 500 and seq not in self.meta:
            shots = []
            for s in (data.get("shots") or [])[:12]:
                raw = base64.b64decode(s["d"], validate=True)
                if len(raw) == media.FP ** 2 and number(s["c"], -1e12, 1e12) is not None:
                    shots.append((float(s["c"]), raw))
            self.meta[seq] = {"began": number(data.get("began"), -1e12, 1e12), "shots": shots,
                              "exact": data.get("kind") == "capture"}

    def build(self, warn):
        """Join, repair and time the footage. Returns a camera entry with absolute PC time in `_t`, or None."""
        n = 0
        while n in self.sizes:
            n += 1
        if not self.complete:
            warn(f"{self.label}: not all video arrived" + (", only the first part is saved." if n else "."))
        for x in self.notes + (self.end["notes"] if self.end else []):
            warn(f"{self.label}: {x}")
        if self.end and self.end["interrupted"]:
            warn(f"{self.label}: the page was closed or reloaded, so its video stops early.")
        if not n:
            warn(f"{self.label}: no video was recorded.")
            return None
        raw = os.path.join(self.folder, "all.bin")
        with open(raw, "wb") as out:
            for i in range(n):
                with open(self.chunk_path(i), "rb") as f:
                    shutil.copyfileobj(f, out, 1 << 20)
        path, times, note = media.remux(raw, os.path.join(self.folder, "video"))
        os.remove(raw)
        if note:
            warn(f"{self.label}: {note}.")
        w, h, count = media.probe(path, len(times))
        times = times[:count]
        entry = {"id": self.cam_id, "label": self.label, "type": "phone", "role": self.role, "width": w, "height": h,
                 "_path": path, "_t": None, "_rel": times, "start_uncertainty": None}
        began = next((m["began"] for m in self.meta.values() if m["began"] is not None), None)
        if began is None or not self.clock.best:
            warn(f"{self.label}: its clock is unknown. The start must be found from the movement.")
            return entry
        shots = sorted((c / 1000, d) for m in self.meta.values() for c, d in m["shots"])
        first, unc, ok = began / 1000 + media.USUAL_DELAY, 0.3, False
        for limit in (FIRST_LOOK, SECOND_LOOK):
            pick = [s for s in shots if s[0] - began / 1000 < limit]
            if len(pick) >= 6:
                seen = media.file_fingerprints(path, times, limit + 1)
                first, unc, ok = media.match_start(
                    np.stack([np.frombuffer(d, np.uint8) for _, d in pick]), [c for c, _ in pick], seen, times,
                    began / 1000)
            if ok or times[-1] < limit:
                break
        if not ok:
            warn(f"{self.label}: too little movement to check its timing. Its start is only roughly known.")
        print(f"{self.cam_id}: first frame {1000 * first - began:.0f} ms after the start command, matched={ok}, "
              f"+-{1000 * unc:.1f} ms, clock +-{self.clock.uncertainty_ms:.1f} ms", file=sys.stderr)
        exact = all(m["exact"] for m in self.meta.values() if m["shots"])
        entry["_t"] = self.clock.to_server((first + times) * 1000)
        # a phone reports when the frame reached the browser; how old it was by then is unknown
        entry["start_uncertainty"] = unc + self.clock.uncertainty_ms / 1000 + (0.03 if exact else 0.06)
        return entry


class UsbTrack:
    type = "usb"
    complete, upload, gave_up, started, rec = False, 0.0, False, True, None

    def __init__(self, cam_id, label, role, camera, folder):
        self.cam_id, self.label, self.role, self.camera = cam_id, label, role, camera
        self.path, self.result, self.notes = os.path.join(folder, cam_id + ".mkv"), None, []

    def finish(self, end):
        self.result = self.camera.finish(end)
        self.complete, self.upload = True, 1.0

    def build(self, warn):
        w = self.result
        for x in self.notes:
            warn(f"{self.label}: {x}")
        if w is None or w.error or len(w.times) < 2:
            warn(f"{self.label}: no video was recorded." + (f" ({w.error})" if w and w.error else ""))
            if not (w and len(w.times) >= 2):
                return None
        if w.lost:
            warn(f"{self.label}: {w.lost} frames were lost because this PC could not keep up.")
        path, times, note = media.remux(self.path, os.path.splitext(self.path)[0])
        if note:
            warn(f"{self.label}: {note}.")
        width, height, n = media.probe(path, len(times))
        t = np.array(w.times[:n])
        return {"id": self.cam_id, "label": self.label, "type": "usb", "role": self.role, "width": width,
                "height": height, "_path": path, "_t": t, "_rel": t - t[0], "start_uncertainty": usb.LATENCY}


class Recording:
    def __init__(self, takes_dir, name, height_cm):
        self.name = name = self._free(takes_dir, clean_name(name))
        self.folder, self.height = os.path.join(takes_dir, name), height_cm
        self.incoming = os.path.join(self.folder, "_incoming")
        os.makedirs(self.incoming)
        self.created = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self.tracks, self.notes = [], []
        self.t0 = self.t1 = None         # PC clock
        self.result, self.written = None, 0

    @staticmethod
    def _free(takes_dir, name):
        out, i = name, 2
        while os.path.exists(os.path.join(takes_dir, out)):
            out, i = f"{name}_{i}", i + 1
        return out

    def discard(self):
        """Stopped during the countdown: nothing was filmed yet."""
        shutil.rmtree(self.folder, ignore_errors=True)

    @property
    def settled(self):
        return all(t.complete or t.gave_up for t in self.tracks)

    def write(self):
        """Create or refresh session.json from everything that has arrived. Slow: run it in a worker thread."""
        warnings, cams, failed = list(self.notes), [], False
        complete = all(t.complete for t in self.tracks)

        def build(t):
            said = []
            try:
                return t.build(said.append), said
            except (media.MediaError, OSError, ValueError) as e:
                print(f"{t.cam_id}: {e!r}", file=sys.stderr)
                return None, said + [f"{t.label}: its video could not be saved ({e})."]

        with ThreadPoolExecutor(MAX_PARALLEL) as pool:
            built = list(pool.map(build, self.tracks))
        for c, said in built:
            warnings += said
            if c:
                cams.append(c)
            else:
                failed = True
        known = [c["_t"][0] for c in cams if c["_t"] is not None]
        zero, out = min(known, default=0.0), []
        for c in cams:
            path, t, rel = c.pop("_path"), c.pop("_t"), c.pop("_rel")
            if t is not None:
                rel = t - t[0]
            fps = (len(rel) - 1) / rel[-1]
            missing = usb.gaps(rel)
            if fps < 24:
                warnings.append(f"{c['label']}: only {fps:.0f} pictures per second. More light usually helps.")
            if missing > 0.02 * len(rel):
                warnings.append(f"{c['label']}: about {missing} pictures are missing.")
            if self.t1 is not None and rel[-1] < 0.8 * (self.t1 - self.t0):
                warnings.append(f"{c['label']}: recorded {rel[-1]:.0f} of {self.t1 - self.t0:.0f} seconds.")
            file = c["id"] + os.path.splitext(path)[1]
            os.replace(path, os.path.join(self.folder, file))
            write_json(os.path.join(self.folder, c["id"] + ".times.json"), {"t": [round(float(x), 5) for x in rel]})
            unc = c.pop("start_uncertainty")
            out.append({**c, "file": file, "fps": round(fps, 3), "start": None if t is None else round(t[0] - zero, 5),
                        "start_uncertainty": None if unc is None else round(unc, 4), "times": c["id"] + ".times.json",
                        "frames": len(rel), "missing_frames": missing})
        warnings = list(dict.fromkeys(warnings))
        if not out:
            complete = False
        write_json(os.path.join(self.folder, "session.json"),
                   {"version": 1, "kind": "session", "name": self.name, "created": self.created,
                    "performer_height_cm": self.height, "cameras": out, "complete": complete, "warnings": warnings})
        self.written += 1
        self.result = {"name": self.name, "path": self.folder.replace("\\", "/"), "complete": complete,
                       "warnings": warnings}
        if complete and not failed:  # otherwise keep the raw data: somebody may still rescue it
            shutil.rmtree(self.incoming, ignore_errors=True)
        return self.result
