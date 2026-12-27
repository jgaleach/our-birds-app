"""Turn a phone photo of a crayon drawing into a transparent cut-out.

Uses only numpy, scipy and Pillow, which the bird station already has.
The drawing itself is never redrawn: the paper is measured and removed,
and what is left is the crayon. If asked, a copy can be made stronger so it
shows clearly on the e-ink frame.
"""
import io

import numpy as np
from PIL import Image, ImageOps
from scipy import ndimage as ndi

Image.MAX_IMAGE_PIXELS = 60_000_000
WORK_MAX = 1100      # long side while processing
OUT_MAX = 800        # long side of the finished picture (library pictures are similar)
CREAM = (244, 236, 216)


class DrawingError(Exception):
    """A problem worth showing to the person, in plain words."""


def open_photo(data):
    try:
        im = Image.open(io.BytesIO(data))
        if im.format not in ("JPEG", "PNG", "WEBP"):
            raise DrawingError("That file type isn't supported. Please use a JPEG or PNG photo.")
        return ImageOps.exif_transpose(im).convert("RGB")
    except DrawingError:
        raise
    except Exception:
        raise DrawingError("That photo couldn't be opened. Please try another one.")


def _paper_surface(small):
    """Fit a smooth colour surface to the paper, ignoring the crayon."""
    h, w, _ = small.shape
    yy, xx = np.mgrid[0:h, 0:w]
    x = (xx / max(w - 1, 1) * 2 - 1).ravel()
    y = (yy / max(h - 1, 1) * 2 - 1).ravel()
    A = np.stack([np.ones_like(x), x, y, x * x, x * y, y * y], 1)
    px = small.reshape(-1, 3)
    lum = px.mean(1)
    # Start from the brighter pixels, then keep whatever agrees with the fit.
    keep = lum >= np.percentile(lum, 55)
    coef = None
    for _ in range(12):
        coef, *_ = np.linalg.lstsq(A[keep], px[keep], rcond=None)
        res = px - A @ coef
        dist = np.sqrt((res ** 2).sum(1))
        s = 1.4826 * np.median(dist[keep]) + 1e-3
        new = dist < max(3.0 * s, 6.0)
        if new.sum() < 0.08 * len(px):
            break
        if (new == keep).all():
            break
        keep = new
    return coef, keep


def _eval_surface(coef, h, w):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    x = xx / max(w - 1, 1) * 2 - 1
    y = yy / max(h - 1, 1) * 2 - 1
    A = np.stack([np.ones_like(x), x, y, x * x, x * y, y * y], -1)
    return A @ coef.astype(np.float32)


def cut_out(photo, crop=None, rotate=0, strength=50):
    """photo: RGB image. crop: (left, top, right, bottom) as fractions of the
    rotated photo. strength 0-100: higher keeps fainter crayon."""
    im = photo
    if rotate % 360:
        im = im.rotate(-(rotate % 360), expand=True)
    if crop:
        l, t, r, b = [min(max(float(v), 0.0), 1.0) for v in crop]
        box = (round(l * im.width), round(t * im.height), round(r * im.width), round(b * im.height))
        if box[2] - box[0] < 40 or box[3] - box[1] < 40:
            raise DrawingError("That selection is too small. Draw the box around the whole bird.")
        im = im.crop(box)
    im.thumbnail((WORK_MAX, WORK_MAX), Image.LANCZOS)
    px = np.asarray(im, np.float32)
    h, w, _ = px.shape

    sm = im.copy()
    sm.thumbnail((220, 220), Image.BOX)
    coef, keep = _paper_surface(np.asarray(sm, np.float64))
    paper = np.clip(_eval_surface(coef, h, w), 30, 255)

    # Light evenly: after this the paper is 1.0 everywhere.
    n = px / paper
    diff = n - 1.0
    d = np.sqrt((diff ** 2).sum(-1)) * 140.0
    d = ndi.gaussian_filter(d, 1.0)

    # Paper grain sets the floor, so a noisy photo doesn't leave speckle.
    bg = d[d < np.percentile(d, 60)]
    noise = float(np.median(bg) + 3.2 * 1.4826 * np.median(np.abs(bg - np.median(bg))))
    k = 1.0 - min(max(float(strength), 0), 100) / 100.0      # 0 = keep everything
    lo = noise * 0.75 + 3 + 16 * k
    hi = lo + 22 + 36 * k
    a = np.clip((d - lo) / (hi - lo), 0, 1)
    a = (a * a * (3 - 2 * a)) ** 0.75

    # Drop specks, and drop bits of neighbouring drawings cut by the edge.
    m = a > 0.25
    r = max(3, round(max(h, w) / 90))
    solid = ndi.binary_closing(np.pad(m, r * 2), structure=np.ones((3, 3)), iterations=r)[r * 2:-r * 2, r * 2:-r * 2] | m
    lab, count = ndi.label(solid, structure=np.ones((3, 3)))
    if not count:
        raise DrawingError("No drawing found. Try a brighter photo, or keep fainter crayon with the slider.")
    area = ndi.sum(m, lab, np.arange(1, count + 1))
    big = area.max()
    slices = ndi.find_objects(lab)
    good = np.zeros(count + 1, bool)
    for i, sl in enumerate(slices):
        if area[i] < max(big * 0.006, h * w * 0.00025):
            continue
        edge = sl[0].start <= 1 or sl[1].start <= 1 or sl[0].stop >= h - 1 or sl[1].stop >= w - 1
        if edge and area[i] < 0.35 * big:
            continue
        good[i + 1] = True
    a = a * ndi.binary_dilation(good[lab], iterations=3)
    covered = float((a > 0.5).mean())
    if covered < 0.002:
        raise DrawingError("No drawing found. Try a brighter photo, or keep fainter crayon with the slider.")
    if covered > 0.8:
        raise DrawingError("The paper couldn't be told apart from the drawing. Crop closer to the bird, on plain paper.")

    # Take the paper back out of the half-covered pixels.
    aa = np.maximum(a, 0.02)[..., None]
    ink = np.clip(1.0 + diff / aa, 0, 1) * 255.0

    rgba = np.dstack([ink, a * 255.0]).round().astype(np.uint8)
    ys, xs = np.where(a > 0.05)
    pad = 12
    y0, y1 = max(ys.min() - pad, 0), min(ys.max() + pad + 1, h)
    x0, x1 = max(xs.min() - pad, 0), min(xs.max() + pad + 1, w)
    rgba = rgba[y0:y1, x0:x1]
    rgba[rgba[..., 3] == 0] = 0
    out = Image.fromarray(rgba, "RGBA")
    out.thumbnail((OUT_MAX, OUT_MAX), Image.LANCZOS)
    return out


def on_paper(cut):
    base = Image.new("RGBA", cut.size, CREAM + (255,))
    base.alpha_composite(cut)
    return base.convert("RGB")


# ---- making a drawing clearer on the e-ink frame -------------------------
# The drawing is kept as it is. These work on a copy, from the kept one each time.

LOOK = ("contrast", "lines", "colour")
GREY = np.array([.299, .587, .114], np.float32)
# The frame has six inks and makes every other colour from dots of these
# (the same values as the station's own frame preview).
INKS = ((236, 234, 223), (26, 26, 28), (165, 60, 56), (198, 176, 74), (49, 71, 130), (58, 110, 72))


def _thicken(ink, a, reach):
    """Let each dark line spread by up to `reach` pixels. ink is already multiplied by a."""
    n = int(np.ceil(reach))
    h, w = a.shape
    pi, pa = np.pad(ink, ((n, n), (n, n), (0, 0))), np.pad(a, n)
    dark = pa - pi @ GREY
    here = dark[n:n + h, n:n + w]
    best, new, na = here.copy(), ink.copy(), a.copy()
    for dy in range(-n, n + 1):
        for dx in range(-n, n + 1):
            k = min(max(reach + 1 - np.hypot(dy, dx), 0), 1)     # soft edge, so small steps show
            if k <= 0 or dy == dx == 0:
                continue
            at = (slice(n + dy, n + dy + h), slice(n + dx, n + dx + w))
            d = here + (dark[at] - here) * k
            m = d > best + .02
            best[m] = d[m]
            new[m] = ink[m] + (pi[at][m] - ink[m]) * k
            na[m] = a[m] + (pa[at][m] - a[m]) * k
    return new, na


def adjust(cut, contrast=0, lines=0, colour=0):
    """Each is 0-100. All at 0 gives back exactly the same picture."""
    if not (contrast or lines or colour):
        return cut
    px = np.asarray(cut.convert("RGBA"), np.float32) / 255
    rgb, a = px[..., :3], px[..., 3]
    if lines:
        ink, a = _thicken(rgb * a[..., None], a, lines / 100 * 3 * max(a.shape) / OUT_MAX)
        rgb = np.clip(ink / np.maximum(a, 1e-3)[..., None], 0, 1)
    if colour:      # grey and black crayon have no colour to strengthen, so leave them grey
        grey = (rgb @ GREY)[..., None]
        has = np.clip((np.ptp(rgb, -1, keepdims=True) - .1) / .2, 0, 1)
        rgb = np.clip(grey + (rgb - grey) * (1 + 1.2 * colour / 100 * has), 0, 1)
    if contrast:    # like pressing harder with the same crayon
        c = contrast / 100
        rgb = rgb ** (1 + 1.6 * c)
        a = 1 - (1 - a) ** (1 + 2 * c)
    out = (np.dstack([rgb, a]) * 255).round().astype(np.uint8)
    out[out[..., 3] == 0] = 0
    return Image.fromarray(out)


def on_frame(cut, height=560):
    """Roughly how the e-ink frame will show it."""
    base = Image.new("RGBA", cut.size, INKS[0] + (255,))
    base.alpha_composite(cut.convert("RGBA"))
    k = height / max(cut.size)
    im = base.convert("RGB").resize((max(round(cut.width * k), 1), max(round(cut.height * k), 1)), Image.LANCZOS)
    pal = Image.new("P", (1, 1))
    pal.putpalette([v for ink in INKS + INKS[:1] * 250 for v in ink])
    return im.quantize(palette=pal, dither=Image.Dither.FLOYDSTEINBERG).convert("RGB")


def png_bytes(im):
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()
