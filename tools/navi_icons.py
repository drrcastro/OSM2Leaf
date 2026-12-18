#!/usr/bin/env python3
"""Map icons inside Navi.exe (CE ROM image A): list, recolour in place (EXP H154).

The POI category icons drawn on the map (parking, fuel, food, shop, hotel,
the EV charger ...) are not PNG and not in the skin: they are raw records in
``Navi.exe`` sec0, 16-byte header then big-endian RGB555 pixels::

    +0  u32 0
    +4  u32 0x00000065          (BE; the record type)
    +8  u16 a, u16 b            (BE; for the 22 x 24 map set the stride is b)
    +12 a*b big-endian RGB555 pixels, then 4 bytes

0x7c00 (pure red) is the colour key around the glyph.  Found by dumping the
emulator's RAM, finding the icon rows in the 2DG display list and searching
the card for the same rows (EXP H154).

Image A is stored twice (0x200000 and 0x2000000) with a SUM4 word each
(``tools/rom_png.py``, ``tools/ze0_consent.py``); this tool writes both and
fixes both sums.  Pixels are changed in place, so nothing moves.

Usage:
  navi_icons.py CARD.img list
  navi_icons.py CARD.img green [--write]
  navi_icons.py CARD.img replace DIR [--write]    # DIR/NNN.png, own drawings (skins/green-grid/map-icons)
  navi_icons.py --selftest

``green``: the 22 x 24 map POI set: grey glyph -> theme green (#3cff78 for
white), key left alone; every other record: blue -> green
(green = max(g, b), blue = min(g, b)) as ``skin_recolour.py --perm green``.
Red warning signs and the key stay red.

Stdlib only.
"""
import argparse
import os
import re
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rom_png as P  # noqa: E402

SIG = re.compile(rb"\x00\x00\x00\x00\x00\x00\x00\x65")
KEY = 0x7C00
MAP_SET = (22, 24)


def records(data, base):
    """[(offset in the copy, a, b)] of the icon records of one image-A copy."""
    n = P.u32(data, base + P.NKOK_LEN)
    lo, hi = base + 0x200, base + 0x200 + n
    out = []
    for m in SIG.finditer(data, lo, hi):
        a, b = struct.unpack_from(">HH", data, m.end())
        if 4 <= a <= 200 and 4 <= b <= 200 and m.end() + 4 + 2 * a * b <= hi:
            out.append((m.start() - base, a, b))
    # keep only records that chain (next record right after this one's pixels + 4 bytes)
    keep = []
    for i, (o, a, b) in enumerate(out):
        end = o + 16 + 2 * a * b
        prev_ok = i and out[i - 1][0] + 16 + 2 * out[i - 1][1] * out[i - 1][2] == o
        next_ok = i + 1 < len(out) and out[i + 1][0] == end
        if prev_ok or next_ok:
            keep.append((o, a, b))
    return keep


def _tint(lum):
    return (lum * 60 // 255) << 10 | lum << 5 | (lum * 120 // 255)


def _glyph(v):
    """Grey glyph -> theme green, 1.5 x brighter (the factory glyphs are mid grey); key kept.

    A pixel that already has the theme tint is left alone, so a second run changes nothing."""
    if v == KEY:
        return v
    r, g, b = v >> 10 & 31, v >> 5 & 31, v & 31
    if v == _tint(g) and (g or not (r or b)):
        return v
    return _tint(min(31, max(r, g, b) * 3 // 2))


def _gmax(v):
    r, g, b = v >> 10 & 31, v >> 5 & 31, v & 31
    return (v & 0x8000) | r << 10 | max(g, b) << 5 | min(g, b)


def png_rgba(blob):
    """(width, height, RGBA rows) of an 8-bit RGBA PNG without interlace (stdlib)."""
    cs = list(P.R.png_chunks(blob))
    w, h, depth, ctype, _, _, lace = struct.unpack(">IIBBBBB", cs[0][1])
    if depth != 8 or lace or ctype != 6:
        raise ValueError("need an 8-bit RGBA PNG")
    raw = zlib.decompress(b"".join(d for t, d in cs if t == b"IDAT"))
    return w, h, P.R._unfilter(raw, w, h, 4)[1]


def rgba_to_555(w, h, rows):
    """Big-endian RGB555 words; alpha < 128 -> the key 0x7c00, other pure red nudged off the key."""
    out = []
    for row in rows:
        for i in range(0, 4 * w, 4):
            r, g, b, a = row[i:i + 4]
            if a < 128:
                out.append(KEY)
                continue
            v = (r >> 3) << 10 | (g >> 3) << 5 | (b >> 3)
            out.append(v ^ 1 if v == KEY else v)
    return out


def replace(data, table, folder):
    """Put NNN.png (record number as in `list`) into its record; the PNG is the picture as drawn
    (width = the record's second u16, height = the first)."""
    done = 0
    for name in sorted(os.listdir(folder)):
        m = re.fullmatch(r"(\d+)\.png", name)
        if not m:
            continue
        i = int(m.group(1))
        if i >= len(table):
            raise SystemExit("navi_icons: %s: no record %d" % (name, i))
        o, a, b = table[i]
        with open(os.path.join(folder, name), "rb") as f:
            w, h, rows = png_rgba(f.read())
        if (w, h) != (b, a):
            raise SystemExit("navi_icons: %s is %dx%d, record %d needs %dx%d" % (name, w, h, i, b, a))
        new = struct.pack(">%dH" % (a * b), *rgba_to_555(w, h, rows))
        for c in P.COPIES:
            data[c + o + 12:c + o + 12 + 2 * a * b] = new
        done += 1
    for c in P.COPIES:
        struct.pack_into("<I", data, c + P.NKOK_SUM4, P.sum4(data, c))
    return done


def recolour(data, table):
    done = 0
    for o, a, b in table:
        fn = _glyph if (a, b) == MAP_SET else _gmax
        p = P.COPIES[0] + o + 12
        px = struct.unpack_from(">%dH" % (a * b), data, p)
        new = struct.pack(">%dH" % (a * b), *map(fn, px))
        for c in P.COPIES:
            data[c + o + 12:c + o + 12 + 2 * a * b] = new
        done += 1
    for c in P.COPIES:
        struct.pack_into("<I", data, c + P.NKOK_SUM4, P.sum4(data, c))
    return done


def check(data):
    for c in P.COPIES:
        if data[c + P.NKOK_TAG:c + P.NKOK_TAG + 4] != b"SUM4":
            raise SystemExit("navi_icons: no SUM4 tag at 0x%x" % c)
        if P.sum4(data, c) != P.u32(data, c + P.NKOK_SUM4):
            raise SystemExit("navi_icons: SUM4 of copy 0x%x does not match" % c)
    a, b = (records(data, c) for c in P.COPIES)
    if a != b:
        raise SystemExit("navi_icons: the two copies hold different icon tables")
    return a


def selftest():
    bad = 0

    def ok(name, cond):
        nonlocal bad
        print(("ok   " if cond else "FAIL ") + name)
        bad += 0 if cond else 1
    size = 0x4000
    data = bytearray(P.COPIES[1] + 0x200 + size)
    white, blue = 0x7FFF, 0x001F
    body = bytearray(size)
    o = 64
    for a, b, colour in ((22, 24, white), (4, 4, blue)):
        body[o:o + 12] = b"\0\0\0\0\0\0\0\x65" + struct.pack(">HH", a, b)
        body[o + 12:o + 12 + 2 * a * b] = struct.pack(">%dH" % (a * b), *([KEY] + [colour] * (a * b - 1)))
        o += 16 + 2 * a * b
    for c in P.COPIES:
        data[c + 0x200:c + 0x200 + size] = body
        struct.pack_into("<I", data, c + P.NKOK_LEN, size)
        data[c + P.NKOK_TAG:c + P.NKOK_TAG + 4] = b"SUM4"
        struct.pack_into("<I", data, c + P.NKOK_SUM4, P.sum4(data, c))
    t = check(data)
    ok("two records", [(a, b) for _, a, b in t] == [(22, 24), (4, 4)])
    ok("recoloured", recolour(data, t) == 2)
    t2 = check(data)
    ok("SUM4 fixed, table kept", t2 == t)
    px = struct.unpack_from(">2H", data, P.COPIES[0] + t[0][0] + 12)
    ok("key kept, white glyph -> theme green", px == (KEY, 7 << 10 | 31 << 5 | 14))
    recolour(data, t2)
    px2 = struct.unpack_from(">2H", data, P.COPIES[0] + t[0][0] + 12)
    ok("a second run changes nothing", px2 == px)
    px = struct.unpack_from(">H", data, P.COPIES[1] + t[1][0] + 14)[0]
    ok("blue -> green", px == 31 << 5)
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        row = b"\x00" + bytes([0, 255, 0, 255] * 23 + [0, 0, 0, 0])
        ih = struct.pack(">IIBBBBB", 24, 22, 8, 6, 0, 0, 0)
        png = P.R.PNG_SIG + P.R.png_chunk(b"IHDR", ih) + P.R.png_chunk(b"IDAT", zlib.compress(row * 22)) + P.R.png_chunk(b"IEND", b"")
        with open(os.path.join(td, "000.png"), "wb") as f:
            f.write(png)
        ok("replace one record", replace(data, t, td) == 1)
        px = struct.unpack_from(">24H", data, P.COPIES[1] + t[0][0] + 12)
        ok("green pixel and transparent -> key", px[0] == 31 << 5 and px[23] == KEY)
        ok("SUM4 still right", check(data) == t)
    print("selftest:", "PASS" if not bad else "FAIL")
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("image", nargs="?")
    ap.add_argument("cmd", nargs="?", choices=("list", "green", "replace"))
    ap.add_argument("dir", nargs="?", help="replace: folder with NNN.png")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.image or not a.cmd:
        ap.error("CARD and a command are needed")
    data = P.load(a.image)
    table = check(data)
    if a.cmd == "list":
        for i, (o, w, h) in enumerate(table):
            print("%03d  0x%07x  %dx%d" % (i, o, w, h))
        print("%d records" % len(table))
        return 0
    if a.cmd == "replace":
        if not a.dir:
            ap.error("replace needs a folder")
        done = replace(data, table, a.dir)
        print("replaced %d icon records" % done)
    else:
        done = recolour(data, table)
        print("recoloured %d icon records" % done)
    if a.write:
        with open(a.image, "r+b") as f:
            for c in P.COPIES:
                n = P.u32(data, c + P.NKOK_LEN)
                f.seek(c)
                f.write(data[c:c + 0x200 + n])
        print("written: both copies, SUM4 fixed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
