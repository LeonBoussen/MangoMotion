# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Relates a phone's clock (performance.now(), milliseconds) to the PC's clock (time.perf_counter(), seconds).

One exchange gives (sent, server time, received). The true offset lies within half a round trip of the midpoint
estimate, so exchanges with the shortest round trip are the ones worth keeping: waiting in a Wi-Fi queue or behind a
busy thread only ever makes the trip longer."""
from collections import deque

import numpy as np

BUCKET = 5000.0       # ms of phone time per bucket; the best exchange of each is kept
DRIFT_SPAN = 40000.0  # do not believe in a drift measured over less than this
MAX_DRIFT = 200e-6


class ClockSync:
    def __init__(self):
        self.recent = deque(maxlen=60)   # (mid, offset ms, rtt)
        self.best = {}                   # bucket -> the same, shortest round trip
        self._fit = None

    def add(self, sent, server, received):
        """sent/received: phone ms; server: PC seconds."""
        rtt = received - sent
        if not (0 <= rtt < 5000 and np.isfinite([sent, server, received]).all()):
            return False
        mid = (sent + received) / 2
        s = (mid, server * 1000 - mid, rtt)
        self.recent.append(s)
        b = int(mid // BUCKET)
        if b not in self.best or rtt < self.best[b][2]:
            self.best[b] = s
            if len(self.best) > 2000:
                del self.best[min(self.best)]
        self._fit = None
        return True

    @property
    def ready(self):
        return len(self.recent) >= 5

    def _solve(self):
        if self._fit is None:
            a = np.array(list(self.best.values()))
            low = a[:, 2].min()
            a = a[a[:, 2] <= 1.5 * low + 1.0]
            ref, slope = a[a[:, 2].argmin()], 0.0
            t0, base, spread = ref[0], ref[1], 0.0
            if len(a) >= 5 and np.ptp(a[:, 0]) >= DRIFT_SPAN:
                w = 1 / (a[:, 2] + 0.5)
                slope, base = np.polyfit(a[:, 0] - t0, a[:, 1], 1, w=w)
                if abs(slope) > MAX_DRIFT:  # not a crystal: the phone clock was paused or adjusted
                    slope, base = 0.0, ref[1]
            if len(a) > 1:
                spread = float(np.std(a[:, 1] - base - slope * (a[:, 0] - t0)))
            self._fit = (t0, base, slope, low / 2 + spread)
        return self._fit

    def to_server(self, phone_ms):
        """PC seconds for a phone time (number or array)."""
        t0, base, slope, _ = self._solve()
        phone_ms = np.asarray(phone_ms, float)
        out = (phone_ms + base + slope * (phone_ms - t0)) / 1000
        return float(out) if out.ndim == 0 else out

    def to_phone(self, server_s):
        t0, base, slope, _ = self._solve()
        return float((server_s * 1000 - base + slope * t0) / (1 + slope))

    @property
    def uncertainty_ms(self):
        """Half the shortest round trip (what an unequal way there and back can hide) plus the scatter."""
        return self._solve()[3] if self.best else None
