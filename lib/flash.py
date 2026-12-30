"""Flash analysis inspired by the general flash threshold of WCAG 2.x (Success Criterion 2.3.1, Three Flashes or Below Threshold).

Definitions used (a documented approximation, not a certified implementation):
  * The frame is reduced to a grid of blocks; each block has a relative luminance in 0..1, from its red, green and blue
    with the weights of WCAG and a gamma of 2.2.
  * A transition is a change of at least `delta` (0.10) in relative luminance against the last extreme,
    where the darker of the two values is below `dark` (0.80).
  * Opposite-direction transitions alternate; the limit is `limit` (7) of them in one second: three and a half flashes, slightly
    stricter than WCAG's "more than three".
  * A block lit only in part averages out to a weaker change. Next to a block that flashes, any block that changes
    direction about as often, by about two gray levels (EDGE) or more, therefore counts whole. The cause is not checked:
    other motion next to a flash counts too. Areas are rounded up, so near the limit the check usually fails.
  * Blocks that alternate in the same 1 s window are united; the check fails if they add up to at least `area` (0.25) of a
    10 degree visual field placed anywhere on the picture. The field is the estimate in Note 1 of the WCAG definition:
    341 x 256 pixels with the content viewed at 1024 x 768, here with the video filling that screen.
Limits: no saturated-red analysis, interlaced video is read by whole frames, so a flash between the two fields of a frame is
missed, areas are rounded up to whole blocks (a finer --grid is more exact), patterns about the size of a block or finer, or faint
ones that fill no block, can average out and be missed, edges that cover less than about a sixth of a block can be missed in
bright, low-contrast flashes, and a video viewed larger than assumed (full screen at 1920 x 1080 CSS pixels, for example)
needs a stricter check.
"""
import bisect, math

SCREEN, FIELD = (1024, 768), (341, 256)
GAMMA = 2.2
EDGE = 0.007  # in gray (0..1), not luminance: just under two of the 255 levels, so that rounding cannot hide a two-level change


def visual_field(width, height, cols, rows):
    """Size in blocks (columns, rows) of a 10 degree visual field on a width x height picture that fills SCREEN."""
    scale = min(SCREEN[0] / float(width), SCREEN[1] / float(height))
    return FIELD[0] / (width * scale) * cols, FIELD[1] / (height * scale) * rows


class Transitions:
    """Times at which each block changes direction by at least delta, with the darker value below dark."""

    def __init__(self, blocks, delta, dark):
        self.delta, self.dark = delta, dark
        self.ref = [None] * blocks
        self.low, self.high = [None] * blocks, [None] * blocks
        self.dir = [0] * blocks
        self.trans = [[] for _ in range(blocks)]

    def feed(self, t, values):
        for i, v in enumerate(values):
            r = self.ref[i]
            if r is None:
                self.ref[i] = self.low[i] = self.high[i] = v
                continue
            if not self.dir[i]:
                # no change yet, so the last extreme may be on either side: take the farthest value seen so far
                self.low[i], self.high[i] = min(self.low[i], v), max(self.high[i], v)
                r = self.low[i] if v - self.low[i] > self.high[i] - v else self.high[i]
            d = v - r
            if abs(d) >= self.delta and min(v, r) < self.dark:
                direction = 1 if d > 0 else -1
                if direction != self.dir[i]:
                    self.trans[i].append(t)
                    self.dir[i] = direction
                self.ref[i] = v
            elif self.dir[i] > 0 and v > r or self.dir[i] < 0 and v < r:
                self.ref[i] = v

    def reach(self, i, least, start, end):
        """Whether block i has at least that many transitions in start <= t < end."""
        ts = self.trans[i]
        return len(ts) >= least and bisect.bisect_left(ts, end) - bisect.bisect_left(ts, start) >= least


class FlashDetector:
    """blocks are fed row by row, cols per row; field is (columns, rows). By default, one row and the whole of it."""

    def __init__(self, blocks, delta=0.10, dark=0.80, limit=7, area=0.25, window=1.0, cols=None, field=None):
        self.n, self.limit, self.area, self.window = blocks, limit, area, window
        self.cols = cols or blocks
        self.field = field or (self.cols, blocks // self.cols)
        self.flashes = Transitions(blocks, delta, dark)
        self.faint = Transitions(blocks, EDGE, math.inf)

    def feed(self, t, lum):
        self.flashes.feed(t, lum)
        # in gray, because a block lit by a third changes by a third there; in luminance it would be by about a tenth
        self.faint.feed(t, [v ** (1 / GAMMA) for v in lum])

    def with_edges(self, hot, t0):
        """hot plus the blocks touching it that change direction about as often, however faintly: the edges of the flashing
        area, or motion next to it."""
        cols, rows, out = self.cols, self.n // self.cols, list(hot)
        for i in (i for i, h in enumerate(hot) if h):
            for y in range(max(0, i // cols - 1), min(rows, i // cols + 2)):
                for x in range(max(0, i % cols - 1), min(cols, i % cols + 2)):
                    j = y * cols + x
                    # one fewer: in a gradual change an edge can cross its threshold just before the window opens
                    out[j] = out[j] or self.faint.reach(j, self.limit - 1, t0, t0 + self.window)
        return out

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

    def retime(self, times):
        """Replace the times fed so far, if they were frame numbers, with the time of each frame."""
        for part in (self.flashes, self.faint):
            part.trans = [[times[i] for i in ts] for ts in part.trans]

    def result(self):
        """worst_area is the flashing fraction of the worst visual field, not of the frame, rounded up to whole blocks."""
        starts = sorted({t for ts in self.flashes.trans for t in ts})
        worst, worst_at = 0.0, None
        for t0 in starts:
            hot = [self.flashes.reach(i, self.limit, t0, t0 + self.window) for i in range(self.n)]
            if not any(hot):
                continue
            frac = min(1.0, self.densest(self.with_edges(hot, t0)) / float(self.field[0] * self.field[1]))
            if frac > worst:
                worst, worst_at = frac, t0
        return {"passed": worst < self.area, "worst_area": round(worst, 4), "at_seconds": worst_at,
                "threshold_area": self.area, "limit_transitions": self.limit}


RED, GREEN, BLUE = ([weight * (byte / 255.0) ** GAMMA for byte in range(256)] for weight in (0.2126, 0.7152, 0.0722))


def luminances(rgb):
    """Relative luminance of each pixel of packed 8-bit RGB. From gray alone, a strong color would come out darker than it is."""
    return [RED[r] + GREEN[g] + BLUE[b] for r, g, b in zip(rgb[0::3], rgb[1::3], rgb[2::3])]
