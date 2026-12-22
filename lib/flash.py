"""Flash analysis inspired by the general flash threshold of WCAG 2.x (Success Criterion 2.3.1, Three Flashes or Below Threshold).

Definitions used (a documented approximation, not a certified implementation):
  * The frame is reduced to a grid of blocks; each block has a relative luminance in 0..1.
  * A transition is a change of at least `delta` (0.10) in relative luminance against the last extreme,
    where the darker of the two values is below `dark` (0.80).
  * Opposite-direction transitions alternate; more than three flashes in one second = at least `limit` (7) alternating transitions.
  * Blocks that alternate in the same 1 s window are united; the check fails if they add up to at least `area` (0.25) of a
    10 degree visual field placed anywhere on the picture. The field is the estimate in Note 1 of the WCAG definition:
    341 x 256 pixels with the content viewed at 1024 x 768, here with the video filling that screen.
Limits: no saturated-red analysis, changes faster than the sampling rate can be missed, luminance is approximated from gray,
areas are rounded to whole blocks (a finer --grid is more exact), and a video viewed larger than assumed needs a stricter check.
"""
import bisect, math

SCREEN, FIELD = (1024, 768), (341, 256)


def visual_field(width, height, cols, rows):
    """Size in blocks (columns, rows) of a 10 degree visual field on a width x height picture that fills SCREEN."""
    scale = min(SCREEN[0] / float(width), SCREEN[1] / float(height))
    return FIELD[0] / (width * scale) * cols, FIELD[1] / (height * scale) * rows


class FlashDetector:
    """blocks are fed row by row, cols per row; field is (columns, rows). By default, one row and the whole of it."""

    def __init__(self, blocks, delta=0.10, dark=0.80, limit=7, area=0.25, window=1.0, cols=None, field=None):
        self.n, self.delta, self.dark, self.limit, self.area, self.window = blocks, delta, dark, limit, area, window
        self.cols = cols or blocks
        self.field = field or (self.cols, blocks // self.cols)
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

    def densest(self, hot):
        """Largest number of hot blocks inside one visual field, wherever it is placed (summed-area table)."""
        cols, rows = self.cols, self.n // self.cols
        # rounded up, so that a field that ends inside a block still sees it
        w, h = (min(size, math.ceil(round(f, 6))) for size, f in zip((cols, rows), self.field))
        table = [[0] * (cols + 1)]
        for y in range(rows):
            line, total = [0], 0
            for x in range(cols):
                total += hot[y * cols + x]
                line.append(table[y][x + 1] + total)
            table.append(line)
        return max(table[y + h][x + w] - table[y][x + w] - table[y + h][x] + table[y][x]
                   for y in range(rows - h + 1) for x in range(cols - w + 1))

    def result(self):
        """worst_area is the flashing fraction of the worst visual field, not of the frame."""
        starts = sorted({t for ts in self.trans for t in ts})
        worst, worst_at = 0.0, None
        for t0 in starts:
            hot = [False] * self.n
            for i, ts in enumerate(self.trans):
                if len(ts) < self.limit:
                    continue
                lo = bisect.bisect_left(ts, t0)
                hi = bisect.bisect_left(ts, t0 + self.window)
                hot[i] = hi - lo >= self.limit
            if not any(hot):
                continue
            frac = min(1.0, self.densest(hot) / float(self.field[0] * self.field[1]))
            if frac > worst:
                worst, worst_at = frac, t0
        return {"passed": worst < self.area, "worst_area": round(worst, 4), "at_seconds": worst_at,
                "threshold_area": self.area, "limit_transitions": self.limit}


def luminance(byte):
    return (byte / 255.0) ** 2.2
