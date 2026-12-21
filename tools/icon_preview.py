"""Render a comparison sheet of the icon options: icon_preview.png"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).parent.parent))
from battery_tray import icons
from battery_tray.fake import devices

SIZES = [(16, "100%"), (20, "125%"), (24, "150%"), (32, "200%")]
OPTIONS = [("Label", lambda d: d.label),
           ("Percentage", lambda d: "?" if d.reading.percent is None else str(d.reading.percent)),
           ("Symbol", lambda d: "")]
ZOOM = 3


def strip(size, light, text_of, zoom):
    cell = size + size // 2
    devs = devices()
    out = Image.new("RGB", (cell * len(devs) + size // 2, cell + size // 2),
                    (238, 238, 238) if light else (28, 28, 28))
    for i, dev in enumerate(devs):
        r = dev.reading
        icon = icons.render(r.percent, r.charging, r.connected, text=text_of(dev),
                            kind=dev.kind, size=size, light=light)
        out.paste(icon, (size // 2 + i * cell, size // 2), icon)
    return out.resize((out.width * zoom, out.height * zoom), Image.Resampling.NEAREST)


def main():
    font = ImageFont.truetype("segoeui.ttf", 18)
    rows = []
    for title, text_of in OPTIONS:
        for size, dpi in SIZES:
            rows.append((f"{title}\n{size} px ({dpi})",
                         [strip(size, light, text_of, z) for light in (False, True)
                          for z in (1, ZOOM if size < 24 else 2)]))
    widths = [max(r[1][c].width for r in rows) for c in range(4)]
    sheet = Image.new("RGB", (170 + sum(widths) + 15 * 5,
                              sum(max(i.height for i in r[1]) + 12 for r in rows) + 12), "#808080")
    d, y = ImageDraw.Draw(sheet), 12
    for text, imgs in rows:
        x = 170
        d.text((12, y), text, font=font, fill="white")
        for img, w in zip(imgs, widths):
            sheet.paste(img, (x, y))
            x += w + 15
        y += max(i.height for i in imgs) + 12
    sheet.save("icon_preview.png")
    print(sheet.size)


if __name__ == "__main__":
    main()
