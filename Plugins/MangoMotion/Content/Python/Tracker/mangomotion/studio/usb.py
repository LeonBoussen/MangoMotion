# Copyright 2026 Leon Boussen. All Rights Reserved.
"""USB cameras: one thread reads, one thread writes, so that a slow disk or encoder cannot delay a time stamp."""
import queue
import sys
import threading
import time
from collections import deque
from fractions import Fraction

import cv2
import numpy as np

QUEUE = 60            # frames waiting for the encoder (about 370 MB at 1080p) before we have to drop
LATENCY = 0.04        # typical time from light to frame arrival; unknown per camera, so it is part of the uncertainty


def open_dshow(index):
    cap = cv2.VideoCapture(index, cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY)
    for prop, value in ((cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG")), (cv2.CAP_PROP_FRAME_WIDTH, 1920),
                        (cv2.CAP_PROP_FRAME_HEIGHT, 1080), (cv2.CAP_PROP_FPS, 30)):
        cap.set(prop, value)
    return cap


class FileCamera:
    """A video file that behaves like a camera, repeated for ever: for tests and demonstrations."""

    def __init__(self, path):
        self.path, self.cap, self.k, self.t0 = path, cv2.VideoCapture(path), 0, time.perf_counter()
        fps = self.cap.get(cv2.CAP_PROP_FPS)
        self.fps = fps if 5 <= fps <= 60 else 30.0

    def isOpened(self):
        return self.cap.isOpened()

    def grab(self):
        self.k += 1
        time.sleep(max(0.0, self.t0 + self.k / self.fps - time.perf_counter()))
        if self.cap.grab():
            return True
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        return self.cap.grab()

    def retrieve(self):
        return self.cap.retrieve()

    def release(self):
        self.cap.release()


def fake_cameras(spec):
    """MANGOMOTION_FAKE_USB="Name=video.mp4;Other=video2.mp4" replaces the real cameras. Returns (devices, opener)."""
    pairs = [p.split("=", 1) for p in spec.split(";") if "=" in p]
    return ([{"index": i, "name": n.strip()} for i, (n, _) in enumerate(pairs)],
            lambda index: FileCamera(pairs[index][1].strip()))


class Writer(threading.Thread):
    """H.264 with the real time of every frame. Near-lossless and fast; closes the file even after an error."""

    def __init__(self, path, size):
        super().__init__(daemon=True)
        self.path, self.size = path, size
        self.q, self.times, self.lost, self.error = queue.Queue(QUEUE), [], 0, None

    def put(self, t, bgr):
        try:
            self.q.put_nowait((t, bgr))
        except queue.Full:
            self.lost += 1

    def finish(self):
        self.q.put(None)
        self.join()

    def run(self):
        import av
        try:
            with av.open(self.path, "w", format="matroska") as out:
                w, h = self.size[0] // 2 * 2, self.size[1] // 2 * 2
                st = out.add_stream("libx264", rate=30, options={"preset": "superfast", "crf": "17", "bf": "0"})
                cc, tick = st.codec_context, Fraction(1, 90000)  # not st.time_base: the container changes that one
                cc.width, cc.height, cc.pix_fmt, cc.time_base, cc.gop_size = w, h, "yuv420p", tick, 60
                last = -1
                while (item := self.q.get()) is not None:
                    t, bgr = item
                    if (bgr.shape[1], bgr.shape[0]) != self.size:
                        bgr = cv2.resize(bgr, self.size)
                    first = self.times[0] if self.times else t
                    f = av.VideoFrame.from_ndarray(np.ascontiguousarray(bgr[:h, :w]), format="bgr24")
                    last = max(last + 90, int(round((t - first) * 90000)))
                    f.pts, f.time_base = last, tick
                    out.mux(st.encode(f))
                    self.times.append(t)
                out.mux(st.encode(None))
        except Exception as e:
            self.error = str(e)
            while self.q.get() is not None:  # keep emptying, so that finish() never blocks
                pass


class UsbCamera(threading.Thread):
    def __init__(self, index, name, opener=open_dshow, clock=time.perf_counter):
        super().__init__(daemon=True)
        self.index, self.device, self.opener, self.clock = index, name, opener, clock
        self.stop_flag, self.lock = threading.Event(), threading.Lock()
        self.stamps, self.size, self.jpeg, self.error = deque(maxlen=60), (0, 0), None, None
        self.writer, self.span, self.done = None, None, None
        self.start()

    @property
    def fps(self):
        s = list(self.stamps)
        return (len(s) - 1) / (s[-1] - s[0]) if len(s) > 5 and s[-1] > s[0] else 0.0

    @property
    def ready(self):
        return bool(self.stamps) and self.clock() - self.stamps[-1] < 2 and self.error is None

    def record(self, path, begin):
        """Write every frame that arrives from `begin` (session clock) on."""
        with self.lock:
            self.done, self.span, self.writer = None, [begin, float("inf")], Writer(path, self.size)
            self.writer.start()

    def finish(self, end):
        """Stop at `end`; blocks until the file is closed. Returns the writer (times, lost, error)."""
        with self.lock:
            if self.writer is None:
                return None
            self.span[1] = end
        while self.is_alive() and self.clock() < end + 0.2:
            time.sleep(0.02)
        with self.lock:
            w, self.writer = self.writer, None
        w.finish()
        return w

    def close(self):
        self.stop_flag.set()
        self.join(timeout=5)

    def run(self):
        ever, tries = False, 0
        while not self.stop_flag.is_set():
            cap = self.opener(self.index)
            try:
                preview = 0.0
                while cap.isOpened() and not self.stop_flag.is_set():
                    if not cap.grab():
                        break
                    t = self.clock()  # before decoding, as close to the arrival as possible
                    ok, bgr = cap.retrieve()
                    if not ok or bgr is None:
                        break
                    ever, tries, self.error = True, 0, None
                    self.size = (bgr.shape[1], bgr.shape[0])
                    self.stamps.append(t)
                    with self.lock:
                        if self.writer and self.span[0] <= t <= self.span[1]:
                            self.writer.put(t, bgr.copy() if bgr.base is not None else bgr)
                    if t - preview >= 0.25:
                        preview = t
                        small = cv2.resize(bgr, (480, max(2, round(480 * bgr.shape[0] / bgr.shape[1]))),
                                           interpolation=cv2.INTER_AREA)
                        self.jpeg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 75])[1].tobytes()
            except cv2.error as e:
                print(f"usb camera {self.index}: {e}", file=sys.stderr)
            finally:
                cap.release()
            if self.stop_flag.is_set():
                return
            tries += 1
            self.error = ("The camera was unplugged or stopped answering. Trying again." if ever else
                          "The camera does not open. Another program may be using it, or Windows privacy settings block it.")
            self.stop_flag.wait(min(1.0 * tries, 5))


def gaps(times):
    """Frames that should have been there. Single intervals of a phone vary a lot (31, 47, 31 ms), so the usual interval
    is an average without the real holes, and the count is made per second."""
    d, missing = np.diff(times), 0
    if len(d) < 3:
        return 0
    step = d[d < 1.8 * np.median(d)].mean()
    for i in range(0, len(d), 30):
        part = d[i:i + 30]
        missing += max(0, round(part.sum() / step) - len(part))
    return int(missing)
