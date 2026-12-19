#!/usr/bin/env python3
"""Chain badges for BICON001 (this project's own drawings, no brand logos): a coloured
tile in the chain's colours with its name in plain letters (or a small picture). Needs Pillow.

    python3 make.py OUTDIR
"""
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
COND = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
KEY = (255, 0, 255)                      # transparent corners (tRNS), as factory icon 2 does
W, K = (255, 255, 255), (40, 40, 40)
# file name, tile colour, ink colour, text lines or a picture.  Colours follow each chain's
# own colours (Marek 2026-12-18); the lettering and pictures are ours, never a chain's logo.
BADGES = [
    ("orlen", (226, 0, 26), W, ["ORLEN"]),
    ("bp", (0, 127, 0), (255, 230, 0), ["BP"]),
    ("shell", (255, 213, 0), (221, 29, 33), ["SHELL"]),
    ("maxburgers", (210, 20, 30), W, ["MAX"]),
    ("mcdonalds", (218, 41, 28), (255, 199, 44), ["McD"]),
    ("burgerking", (214, 35, 0), (245, 235, 220), ["BK"]),
    ("lidl", (0, 80, 170), (255, 240, 0), ["LIDL"]),
    ("biedronka", W, (227, 6, 19), "ladybird"),
    ("zabka", W, (0, 166, 81), "frog"),
    ("dino", (0, 140, 60), W, ["DINO"]),
    ("kaufland", (225, 9, 21), W, ["KAUF", "LAND"]),
    ("ikea", (0, 81, 186), (255, 218, 26), ["IKEA"]),
    ("greenway", (0, 166, 81), W, ["GREEN", "WAY"]),
    ("inpost", (255, 204, 0), K, ["IN", "POST"]),
]


def fit(draw, text, width, height):
    for size in range(16, 6, -1):
        for path in (BOLD, COND):
            f = ImageFont.truetype(path, size)
            box = draw.textbbox((0, 0), text, font=f)
            if box[2] - box[0] <= width and box[3] - box[1] <= height:
                return f, box
    return f, box


def frog(d, s):
    """A green frog's face, our own drawing (no chain logo)."""
    g, dk = (70, 185, 60), (20, 90, 25)
    d.ellipse((5 * s, 11 * s, 27 * s, 27 * s), fill=g, outline=dk, width=s)       # head
    for cx in (10, 22):
        d.ellipse(((cx - 5) * s, 5 * s, (cx + 5) * s, 15 * s), fill=g, outline=dk, width=s)
        d.ellipse(((cx - 3) * s, 7 * s, (cx + 3) * s, 13 * s), fill=(255, 255, 255))
        d.ellipse(((cx - 1.5) * s, 8.5 * s, (cx + 1.5) * s, 11.5 * s), fill=(0, 0, 0))
    d.arc((10 * s, 14 * s, 22 * s, 23 * s), 20, 160, fill=dk, width=int(1.5 * s))     # smile
    for cx in (14, 18):
        d.ellipse(((cx - .7) * s, 16 * s, (cx + .7) * s, 17.4 * s), fill=dk)        # nostrils


def ladybird(d, s):
    """A ladybird seen from above, our own drawing (no chain logo)."""
    k, r = (0, 0, 0), (225, 30, 35)
    d.ellipse((11 * s, 4 * s, 21 * s, 12 * s), fill=k)                               # head
    for x0, x1 in ((12, 9), (20, 23)):
        d.line((x0 * s, 6 * s, x1 * s, 2.5 * s), fill=k, width=s)                    # antennae
    d.ellipse((6 * s, 8 * s, 26 * s, 29 * s), fill=r, outline=k, width=s)            # wings
    d.line((16 * s, 8 * s, 16 * s, 29 * s), fill=k, width=s)
    for cx, cy, rr in ((11, 14, 2.2), (21, 14, 2.2), (10, 21, 2), (22, 21, 2), (13.5, 26, 1.6), (18.5, 26, 1.6)):
        d.ellipse(((cx - rr) * s, (cy - rr) * s, (cx + rr) * s, (cy + rr) * s), fill=k)
    for cx in (14, 18):
        d.ellipse(((cx - 1) * s, 6 * s, (cx + 1) * s, 8 * s), fill=(255, 255, 255))  # eyes


PICTURES = {"frog": frog, "ladybird": ladybird}


def badge(col, ink, lines):
    if isinstance(lines, str):                          # a picture on a white tile
        s = 8
        im = Image.new("RGBA", (32 * s, 32 * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, 32 * s - 1, 32 * s - 1), radius=6 * s, fill=col + (255,),
                            outline=ink + (255,), width=2 * s)
        PICTURES[lines](d, s)
        return im.resize((32, 32), Image.LANCZOS)
    s = 4                                   # draw at 4x, scale down
    im = Image.new("RGBA", (32 * s, 32 * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, 32 * s - 1, 32 * s - 1), radius=6 * s, fill=col + (255,),
                        outline=(255, 255, 255, 255), width=2 * s)
    small = Image.new("RGBA", (32, 32))
    im = im.resize((32, 32), Image.LANCZOS)
    d = ImageDraw.Draw(im)
    h = 24 // len(lines)
    fonts = [fit(d, t, 26, h - 1) for t in lines]
    size = min(f.size for f, _ in fonts)
    y0 = 16 - (len(lines) * h) // 2
    for i, t in enumerate(lines):
        f = ImageFont.truetype(fonts[i][0].path, size)
        box = d.textbbox((0, 0), t, font=f)
        x = 16 - (box[0] + box[2]) / 2
        y = y0 + i * h + (h - (box[3] - box[1])) / 2 - box[1]
        d.text((x, y), t, font=f, fill=ink + (255,))
    del small
    return im


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for name, col, ink, lines in BADGES:
        im = badge(col, ink, lines)
        rgb = Image.new("RGB", im.size, KEY)
        rgb.paste(im, mask=im.split()[3].point(lambda a: 255 if a >= 128 else 0))
        if isinstance(lines, str):          # pictures: 32-colour palette PNG (type 3, as the
            pal = rgb.quantize(32)          # factory generic icons), so they fit a slot's room
            key = pal.getpixel((0, 0))       # a corner: the transparent key colour
            pal.save(out / (name + ".png"), optimize=True, transparency=key)
        else:
            rgb.save(out / (name + ".png"), optimize=True, transparency=KEY)
    print(len(BADGES), "badges in", out)


if __name__ == "__main__":
    main()
