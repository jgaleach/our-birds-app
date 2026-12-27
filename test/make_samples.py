"""Draw the made-up crayon birds used by the tests and the app icon.

Nobody's real drawings are in this project. Run it only to change the samples:
    ~/BirdNET-Pi/birdnet/bin/python3 test/make_samples.py
It writes test/samples/*.jpg, test/photo.jpg and static/icon-*.png.
"""
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

HERE = Path(__file__).resolve().parent
RNG = np.random.default_rng(7)


class Page:
    """A sheet of paper. Crayon catches on its grain, so strokes come out broken."""

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.ink = np.ones((h, w, 3), np.float32)
        g = ndi.gaussian_filter(RNG.normal(0, 1, (h, w)), 1.3)
        self.grain = (g - g.min()) / (g.max() - g.min())

    def _lay(self, mask, colour, press):
        m = ndi.gaussian_filter(np.asarray(mask, np.float32) / 255, 1.0)
        a = m * np.clip((press - self.grain) * 5 + .5, .12, 1)
        c = np.array(colour, np.float32) / 255
        self.ink *= 1 - a[..., None] * (1 - c)

    def line(self, pts, colour, width=11, press=.62, wobble=2.5):
        """A smooth, slightly shaky line through the points."""
        pts = np.array(pts, float)
        t = np.linspace(0, len(pts) - 1, max(len(pts) * 14, 30))
        xy = np.stack([np.interp(t, range(len(pts)), pts[:, i]) for i in (0, 1)], 1)
        xy = ndi.gaussian_filter1d(xy, 4, axis=0, mode="nearest")
        xy += ndi.gaussian_filter1d(RNG.normal(0, wobble * 3, xy.shape), 3, axis=0)
        mask = Image.new("L", (self.w, self.h))
        d = ImageDraw.Draw(mask)
        for (x0, y0), (x1, y1) in zip(xy, xy[1:]):
            d.line((x0, y0, x1, y1), fill=255, width=width)
            d.ellipse((x1 - width / 2, y1 - width / 2, x1 + width / 2, y1 + width / 2), fill=255)
        self._lay(mask, colour, press)

    def scribble(self, centre, size, colour, angle=0.5, gap=13, width=12, press=.56):
        """Fill an oval by scribbling back and forth."""
        (cx, cy), (rx, ry) = centre, size
        pts, side = [], 1
        for v in np.arange(-.95, .96, gap / max(rx, ry)):
            half = math.sqrt(1 - v * v) * RNG.uniform(.88, 1.06)
            for s in (side, -side):
                x, y = s * half, v
                pts.append((cx + rx * (x * math.cos(angle) - y * math.sin(angle)),
                            cy + ry * (x * math.sin(angle) + y * math.cos(angle))))
            side = -side
        mask = Image.new("L", (self.w, self.h))
        ImageDraw.Draw(mask).line(pts, fill=255, width=width, joint="curve")
        self._lay(mask, colour, press)

    def photo(self, dark=0.0):
        """As if snapped on a phone: uneven light and a little noise."""
        yy, xx = np.mgrid[0:self.h, 0:self.w]
        light = 1 - dark - .10 * (xx / self.w) - .12 * (yy / self.h - .4) ** 2
        px = self.ink * np.array([214, 207, 190], np.float32) * light[..., None]
        px += RNG.normal(0, 1.6, px.shape)
        return Image.fromarray(np.clip(px, 0, 255).astype(np.uint8))


def oval(cx, cy, rx, ry, a0=0, a1=375, n=26):
    return [(cx + rx * math.cos(math.radians(a)), cy + ry * math.sin(math.radians(a))) for a in np.linspace(a0, a1, n)]


def bird(page, box, line, body, patch, cap=None, beak=(226, 128, 30), legs=(92, 58, 40), facing=1):
    """One plump side-on bird, fitted to box = (left, top, right, bottom)."""
    l, t, r, b = box
    w, h = r - l, b - t
    X = lambda x: l + w * (x if facing > 0 else 1 - x)
    P = lambda *p: [(X(x), t + h * y) for x, y in p]
    k = max(5, round(min(w, h) / 48))
    O = lambda x, y, rx, ry, *a: oval(X(x), t + h * y, facing * w * rx, h * ry, *a)
    fill = dict(gap=k * 1.25, width=k + 1)
    page.scribble((X(.45), t + h * .52), (w * .25, h * .2), body, **fill)
    page.scribble((X(.6), t + h * .53), (w * .13, h * .14), patch, angle=-.6, **fill)
    if cap:
        page.scribble((X(.68), t + h * .15), (w * .13, h * .06), cap, angle=.1, **fill)
    page.line(O(.45, .52, .29, .235), line, k)                                  # body
    page.line(O(.69, .23, .165, .145, 100, 470), line, k)                       # head
    page.line(P((.2, .44), (.03, .3), (.0, .4), (.17, .56)), line, k)           # tail
    page.line(P((.3, .45), (.42, .66), (.56, .5), (.44, .46), (.3, .45)), line, k)   # wing
    page.line(P((.85, .19), (1, .245), (.85, .29)), beak, k + 1, press=.7)
    page.line(O(.725, .2, .014, .012), (30, 28, 32), k + 1, press=.8, wobble=.5)
    for x in (.4, .53):
        page.line(P((x, .75), (x + .01, .95)), legs, k)
        page.line(P((x - .07, .985), (x + .01, .945), (x + .1, .98)), legs, k)


KINDS = {
    "erithacus-rubecula": dict(line=(110, 72, 48), body=(176, 140, 104), patch=(222, 84, 40), legs=(120, 70, 50), beak=(80, 60, 50)),
    "turdus-merula": dict(line=(40, 40, 46), body=(72, 72, 78), patch=(58, 58, 64), beak=(238, 140, 24), facing=-1),
    "cyanistes-caeruleus": dict(line=(38, 82, 160), body=(240, 212, 50), patch=(244, 222, 70), cap=(52, 112, 196), beak=(60, 60, 70)),
}


def main():
    (HERE / "samples").mkdir(exist_ok=True)
    for slug, kind in KINDS.items():
        p = Page(620, 640)
        bird(p, (60, 60, 560, 580), **kind)
        p.photo().save(HERE / "samples" / f"{slug}.jpg", quality=88)

    # The tests crop these places, and expect (.5,.6)-(.9,.9) to be blank.
    p = Page(1854, 2576)
    for slug, (l, t, r, b) in {"erithacus-rubecula": (.20, .13, .41, .38), "turdus-merula": (.52, .13, .86, .49),
                               "cyanistes-caeruleus": (.21, .55, .47, .91)}.items():
        bird(p, (l * p.w, t * p.h, r * p.w, b * p.h), **KINDS[slug])
    p.photo(dark=.14).save(HERE / "photo.jpg", quality=85)

    p = Page(1024, 1024)
    bird(p, (150, 150, 890, 890), **KINDS["cyanistes-caeruleus"])
    icon = Image.fromarray((p.ink * [252, 252, 251]).astype(np.uint8))
    for n in (180, 192, 512):
        icon.resize((n, n), Image.LANCZOS).save(HERE.parent / "static" / f"icon-{n}.png", optimize=True)


if __name__ == "__main__":
    main()
