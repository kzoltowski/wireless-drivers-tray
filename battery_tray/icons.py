"""Ring icon rendering.

The ring's look (dim track, clockwise arc with rounded ends, colours, breathing curve,
box downscale) follows HaloBattery v1.18.0, halo/icons.py, MIT. See NOTICE.
"""
import math
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

AMBER = (255, 185, 0)
RED = (232, 17, 35)
GREEN = (16, 196, 80)

SCALE = 8                    # supersampling
RING = 1.5 / 16              # ring thickness as a share of the icon size
BREATH_FRAMES = 24
BREATH_SECONDS = 3.0


# The owner's devices. Pulsar and ATK: measured from product photos. Vaxee: estimated.
LETTERS = {
    "pulsar-xlite": (140, 152, 154),    # "Rock" grey
    "pulsar-x3": (184, 176, 132),       # "Desert"
    "atk-f1": (166, 184, 236),          # "Pearl Blue"
    "atk-z1": (255, 255, 255),
    "vaxee": (52, 152, 226),
    "razer-dav3pro": (16, 16, 16),
    "hyperx": (16, 16, 16),             # with red ear cups
}
HYPERX_RED = (226, 24, 54)


def ring_color(percent, charging, low, critical, ink):
    if charging:
        return GREEN
    if percent < critical:
        return RED
    if percent < low:
        return AMBER
    return ink


def breath(phase):
    """Arc opacity for phase 0..1, lingering at the bright end."""
    return 0.25 + 0.75 * (0.5 + 0.5 * math.cos(2 * math.pi * phase)) ** 0.7


@lru_cache(maxsize=64)
def _font(size):
    try:
        font = ImageFont.truetype("bahnschrift.ttf", size)
        font.set_variation_by_name("Bold SemiCondensed")
        return font
    except (OSError, ValueError):
        return ImageFont.truetype("segoeuib.ttf", size)


def _text(d, s, text, fill):
    """Draw text centred by its ink, as large as the ring's inside allows."""
    width, height = s * 0.594, s * 0.45
    x0, y0, x1, y1 = d.textbbox((0, 0), text, font=_font(s))
    size = int(s * min(width / (x1 - x0), height / (y1 - y0)))
    font = _font(size)
    x0, y0, x1, y1 = d.textbbox((0, 0), text, font=font)
    d.text(((s - x0 - x1) / 2, (s - y0 - y1) / 2), text, font=font, fill=fill)


def _symbol(d, s, kind, fill, accent=None):
    def box(x0, y0, x1, y1):
        return [s * x0, s * y0, s * x1, s * y1]
    w = round(s * 0.075)
    if kind == "headset":
        d.arc(box(.27, .25, .73, .75), 180, 360, fill=fill, width=w)
        d.rounded_rectangle(box(.25, .48, .39, .72), s * .05, fill=accent or fill)
        d.rounded_rectangle(box(.61, .48, .75, .72), s * .05, fill=accent or fill)
    elif kind == "keyboard":
        # on the 16-pixel grid, so it stays sharp at 100% scaling
        p = s / 16
        d.rounded_rectangle([3 * p, 5 * p, 13 * p - 1, 11 * p - 1], p, outline=fill, width=round(p))
        for x0, x1, y in ((5, 6, 7), (7, 9, 7), (10, 11, 7), (6, 10, 9)):
            d.rectangle([x0 * p, y * p, x1 * p - 1, (y + 1) * p - 1], fill=fill)
    else:
        d.rounded_rectangle(box(.33, .23, .67, .77), s * .17, outline=fill, width=w)
        d.rectangle(box(.465, .33, .535, .47), fill=fill)


def render(percent, charging=False, connected=True, *, text="", kind="", size=16,
           light=False, low=30, critical=15, opacity=1.0, color=None):
    """One tray icon. `text` goes inside the ring, or else the symbol for `kind`.

    An offline device keeps its ring; only its text or symbol is dimmed. `color` is the
    colour of the text or symbol, instead of white or black.
    """
    s = size * SCALE
    ink = (0, 0, 0) if light else (255, 255, 255)
    img = Image.new("RGBA", (s, s))
    d = ImageDraw.Draw(img)
    width = round(s * RING)
    box = [0, 0, s - 1, s - 1]
    grey = (110, 110, 110) if light else (150, 150, 150)
    if percent is None:                 # never read: an empty ring
        d.ellipse(box, outline=grey + (170,), width=width)
    else:
        arc = ring_color(percent, charging, low, critical, ink)
        d.ellipse(box, outline=ink + (65,), width=width)
        fill = arc + (round(255 * opacity),)
        if percent >= 100:
            d.ellipse(box, outline=fill, width=width)
        else:                           # even 0 % keeps a sliver, so its red shows
            end = -90 + 3.6 * max(percent, 3)
            d.arc(box, -90, end, fill=fill, width=width)
            r, cap = (s - width) / 2, width / 2
            for angle in (math.radians(-90), math.radians(end)):
                x, y = s / 2 + r * math.cos(angle), s / 2 + r * math.sin(angle)
                d.ellipse([x - cap, y - cap, x + cap, y + cap], fill=fill)
    if color is None:
        center = (ink if connected else grey) + (255,)
    else:
        center = color + (255 if connected else 170,)
        if abs(sum(color) - sum(ink)) > 600:    # black on a dark taskbar, or white on a light one
            inset = width * 2
            d.ellipse([inset, inset, s - 1 - inset, s - 1 - inset],
                      fill=ink + (190 if connected else 110,))
            center = color + (255,)
    if text:
        _text(d, s, text, center)
    else:
        _symbol(d, s, kind, center, color and HYPERX_RED + (255 if connected else 170,))
    return img.resize((size, size), Image.Resampling.BOX)
