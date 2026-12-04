"""Flash analysis inspired by the general flash threshold of WCAG 2.x (Success Criterion 2.3.1, Three Flashes or Below Threshold).

Definitions used (a conservative, documented reading, not a certified implementation):
  * The frame is reduced to a grid of blocks; each block has a relative luminance in 0..1.
  * A transition is a change of at least `delta` (0.10) in relative luminance against the last extreme,
    where the darker of the two values is below `dark` (0.80).
  * Opposite-direction transitions alternate; more than three flashes in one second = at least `limit` (7) alternating transitions.
  * Blocks that alternate in the same 1 s window are united; the check fails if their area is at least `area` (0.25) of the frame.
Limits: no saturated-red analysis, gradual fades slower than the sampling rate are not seen, luminance is approximated from gray.
"""
import bisect


class FlashDetector:
    def __init__(self, blocks, delta=0.10, dark=0.80, limit=7, area=0.25, window=1.0):
        self.n, self.delta, self.dark, self.limit, self.area, self.window = blocks, delta, dark, limit, area, window
        self.ref = [None] * blocks
        self.dir = [0] * blocks
        self.trans = [[] for _ in range(blocks)]

    def feed(self, t, lum):
        for i, v in enumerate(lum):
            r = self.ref[i]
            if r is None:
                self.ref[i] = v
                continue
            d = v - r
            if abs(d) >= self.delta and min(v, r) < self.dark:
                direction = 1 if d > 0 else -1
                if direction != self.dir[i]:
                    self.trans[i].append(t)
                    self.dir[i] = direction
                self.ref[i] = v
            elif self.dir[i] > 0 and v > r or self.dir[i] < 0 and v < r:
                self.ref[i] = v

    def result(self):
        starts = sorted({t for ts in self.trans for t in ts})
        worst, worst_at = 0.0, None
        for t0 in starts:
            hot = 0
            for ts in self.trans:
                if len(ts) < self.limit:
                    continue
                lo = bisect.bisect_left(ts, t0)
                hi = bisect.bisect_left(ts, t0 + self.window)
                if hi - lo >= self.limit:
                    hot += 1
            frac = hot / float(self.n)
            if frac > worst:
                worst, worst_at = frac, t0
        return {"passed": worst < self.area, "worst_area": round(worst, 4), "at_seconds": worst_at,
                "threshold_area": self.area, "limit_transitions": self.limit}


def luminance(byte):
    return (byte / 255.0) ** 2.2
