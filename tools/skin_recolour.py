#!/usr/bin/env python3
"""Recolour the player skin of a ZE0 card image and put new images in (EXP H152).

The player skin is ``\\SystemSD2\\SkinChange\\001\\substance.skn`` on the TFAT16
tail volume (docs/format/skins.md).  Its images are listed by 28-byte records
in the object tree::

    +0  u24 size (28), u8 type (0 or 128)
    +4  07 01 00 00 (or 07 41 / 07 81)
    +8  u16, u8 format (0x20 PNG, 0x37 zlib RGB565, 0x07/0x17 raw), u8 0
    +12 u16 width, u16 height
    +16 ff ff ff ff (PNG) / 00 ff ff 00 (RGB565)
    +20 u32 0
    +24 u32 file offset of the asset's length word in section 3

This tool permutes the colour channels of every PNG and RGB565 asset, packs
section 3 again, rewrites each record's offset word and keeps the file length,
so the file's cluster chain on the card is written back in place.  A channel
permutation is done on the PNG's filtered bytes (PNG filters work per channel),
so every row keeps its filter and the stream packs to about its old size.

``--list`` prints every image with its number; ``--replace DIR`` puts the
files ``DIR/NNNN.png`` in place of the images with those numbers (same width
and height; 8-bit RGB or RGBA; an RGB565 image is converted).  ``--perm rgb``
keeps the colours of the rest.

Standard library only.  Vendor data is never committed; the self-test builds
its own skin.
"""
import argparse
import array
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import skn_info  # noqa: E402

TFAT_OFFSET = 0x1C8400400
PNG_SIG = b"\x89PNG\r\n\x1a\n"
DROP = (b"iCCP", b"pHYs", b"tEXt", b"cHRM")   # profiles and comments: room for the rest
FMT_PNG, FMT_RGB565 = 0x20, 0x37


def png_chunks(b):
    o = 8
    while o + 12 <= len(b):
        n, t = struct.unpack_from(">I4s", b, o)
        yield t, b[o + 8:o + 8 + n]
        o += 12 + n


def png_chunk(t, d):
    return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))


def png_perm(blob, perm):
    """PNG with its channels in the order `perm` (new channel i = old perm[i])."""
    cs = list(png_chunks(blob))
    w, h, depth, ctype, _, _, lace = struct.unpack(">IIBBBBB", cs[0][1])
    if depth != 8 or lace or ctype not in (2, 3, 6):
        return blob
    out = []
    if ctype == 3:
        for t, d in cs:
            if t == b"PLTE":
                p = bytearray(d)
                for i in range(3):
                    p[i::3] = d[perm[i]::3]
                d = bytes(p)
            out.append((t, d))
        return PNG_SIG + b"".join(png_chunk(t, d) for t, d in out)
    bpp = 3 if ctype == 2 else 4
    stride = 1 + w * bpp
    raw = zlib.decompress(b"".join(d for t, d in cs if t == b"IDAT"))
    if len(raw) != stride * h:
        return blob
    new = bytearray(raw)
    for y in range(h):
        base = y * stride + 1
        row = raw[base:base + w * bpp]
        for i in range(3):
            new[base + i:base + w * bpp:bpp] = row[perm[i]::bpp]
    z = zlib.compress(bytes(new), 9)
    done = False
    for t, d in cs:
        if t == b"IDAT":
            if not done:
                out.append((t, z))
                done = True
        elif t not in DROP:
            out.append((t, d))
    return PNG_SIG + b"".join(png_chunk(t, d) for t, d in out)


def rgb565_perm(blob, perm):
    """zlib stream of little-endian RGB565 pixels with its channels permuted."""
    v = array.array("H", zlib.decompress(blob))
    if sys.byteorder == "big":
        v.byteswap()
    out = array.array("H", bytes(2 * len(v)))
    for k, x in enumerate(v):
        c = ((x >> 11 & 31) * 2, x >> 5 & 63, (x & 31) * 2)     # all as 6 bits
        out[k] = (c[perm[0]] >> 1) << 11 | c[perm[1]] << 5 | c[perm[2]] >> 1
    if sys.byteorder == "big":
        out.byteswap()
    return zlib.compress(out.tobytes(), 6)      # level 6 keeps the factory's 78 9c header


def png_pixels(blob):
    """(width, height, RGB bytes) of an 8-bit RGB or RGBA PNG, not interlaced."""
    cs = list(png_chunks(blob))
    if blob[:8] != PNG_SIG or not cs or cs[0][0] != b"IHDR":
        raise ValueError("not a PNG")
    w, h, depth, ctype, _, _, lace = struct.unpack(">IIBBBBB", cs[0][1])
    if depth != 8 or lace or ctype not in (2, 6):
        raise ValueError("only 8-bit RGB or RGBA PNG without interlace")
    bpp = 3 if ctype == 2 else 4
    stride = w * bpp
    raw = zlib.decompress(b"".join(d for t, d in cs if t == b"IDAT"))
    if len(raw) != (stride + 1) * h:
        raise ValueError("PNG data is %d bytes, not %d" % (len(raw), (stride + 1) * h))
    prev, out = bytearray(stride), bytearray()
    for y in range(h):
        f = raw[y * (stride + 1)]
        row = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = row[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if f == 1:
                row[i] = (row[i] + a) & 255
            elif f == 2:
                row[i] = (row[i] + b) & 255
            elif f == 3:
                row[i] = (row[i] + (a + b) // 2) & 255
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                row[i] = (row[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
            elif f:
                raise ValueError("PNG filter %d" % f)
        prev = row
        for i in range(0, stride, bpp):
            out += row[i:i + 3]
    return w, h, bytes(out)


def _unfilter(raw, w, h, bpp):
    """Rows of a PNG's filtered bytes -> (filter types, unfiltered rows)."""
    stride = w * bpp
    prev, types, rows = bytearray(stride), [], []
    for y in range(h):
        f = raw[y * (stride + 1)]
        row = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        if f == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 255
        elif f == 2:
            row = bytearray((a + b) & 255 for a, b in zip(row, prev))
        elif f == 3:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + (a + prev[i]) // 2) & 255
        elif f == 4:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                row[i] = (row[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        elif f:
            raise ValueError("PNG filter %d" % f)
        types.append(f)
        rows.append(row)
        prev = row
    return types, rows


def _filter(types, rows, bpp):
    """The inverse of _unfilter: every row keeps its filter type."""
    out = bytearray()
    prev = bytes(len(rows[0])) if rows else b""
    zero = bytes(bpp)
    for f, row in zip(types, rows):
        out.append(f)
        if f == 0:
            out += row
        elif f == 1:
            out += bytes((x - a) & 255 for x, a in zip(row, zero + row))
        elif f == 2:
            out += bytes((x - b) & 255 for x, b in zip(row, prev))
        elif f == 3:
            out += bytes((x - (a + b) // 2) & 255 for x, a, b in zip(row, zero + row, prev))
        else:
            for x, a, b, c in zip(row, zero + row, prev, zero + prev):
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                out.append((x - (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255)
        prev = row
    return bytes(out)


def png_green(blob):
    """PNG with blue turned green and orange left alone: green = max(g, b), blue = min(g, b).

    Every row keeps its filter type, so the stream packs to about its old size."""
    cs = list(png_chunks(blob))
    w, h, depth, ctype, _, _, lace = struct.unpack(">IIBBBBB", cs[0][1])
    if depth != 8 or lace or ctype not in (2, 3, 6):
        return blob
    out = []
    if ctype == 3:
        for t, d in cs:
            if t == b"PLTE":
                p = bytearray(d)
                p[1::3] = bytes(map(max, d[1::3], d[2::3]))
                p[2::3] = bytes(map(min, d[1::3], d[2::3]))
                d = bytes(p)
            out.append((t, d))
        return PNG_SIG + b"".join(png_chunk(t, d) for t, d in out)
    bpp = 3 if ctype == 2 else 4
    raw = zlib.decompress(b"".join(d for t, d in cs if t == b"IDAT"))
    if len(raw) != (1 + w * bpp) * h:
        return blob
    types, rows = _unfilter(raw, w, h, bpp)
    for row in rows:
        g, b = bytes(row[1::bpp]), bytes(row[2::bpp])
        row[1::bpp] = bytes(map(max, g, b))
        row[2::bpp] = bytes(map(min, g, b))
    z = zlib.compress(_filter(types, rows, bpp), 9)
    done = False
    for t, d in cs:
        if t == b"IDAT":
            if not done:
                out.append((t, z))
                done = True
        elif t not in DROP:
            out.append((t, d))
    return PNG_SIG + b"".join(png_chunk(t, d) for t, d in out)


KEY565 = 0x03FF    # colour key of the RGB565 assets (0,124,248): drawn as transparent


def rgb565_green(blob):
    """Blue -> green like png_green; the colour key 0x03ff stays, else it shows as a block."""
    v = array.array("H", zlib.decompress(blob))
    if sys.byteorder == "big":
        v.byteswap()
    for k, x in enumerate(v):
        g, b = x >> 5 & 63, (x & 31) << 1
        if b > g and x != KEY565:
            v[k] = x & 0xF800 | b << 5 | g >> 1
    if sys.byteorder == "big":
        v.byteswap()
    return zlib.compress(v.tobytes(), 6)


GREEN = "green"     # in place of a channel order


def png_size(blob):
    if blob[:8] != PNG_SIG:
        raise ValueError("not a PNG")
    return struct.unpack_from(">II", blob, 16)


def rgb565_from_png(blob):
    """zlib stream of little-endian RGB565 pixels made from a PNG."""
    w, h, px = png_pixels(blob)
    out = array.array("H", (px[i] >> 3 << 11 | px[i + 1] >> 2 << 5 | px[i + 2] >> 3 for i in range(0, len(px), 3)))
    if sys.byteorder == "big":
        out.byteswap()
    return zlib.compress(out.tobytes(), 6)


def png_rgba(blob):
    """The same picture as an 8-bit RGBA PNG with every pixel opaque.

    Every PNG of the factory skin is RGBA (3 of 3,004 are paletted).  The
    firmware draws an RGB PNG (colour type 2) as if it had an alpha channel
    it never fills: the emulator, whose RAM starts at zero, shows such an
    image as transparent black, and the head unit shows random coloured dots
    and pieces of earlier screens through it (the title bar and the bottom
    bar of the green skin, 2026-12-21)."""
    w, h, px = png_pixels(blob)
    rows = [bytearray(b"".join(px[i:i + 3] + b"\xff" for i in range(y * w * 3, (y + 1) * w * 3, 3)))
            for y in range(h)]
    z = zlib.compress(_filter([1] * h, rows, 4), 9)
    return (PNG_SIG + png_chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + png_chunk(b"IDAT", z) + png_chunk(b"IEND", b""))


def png_colour_type(blob):
    return blob[25] if blob[:8] == PNG_SIG and len(blob) > 25 else None


def replacements(folder):
    """{image number: PNG bytes} from files named NNNN.png (NNNN = the number `--list` prints)."""
    repl = {}
    for name in sorted(os.listdir(folder)):
        stem, ext = os.path.splitext(name)
        if ext.lower() == ".png" and stem.isdigit():
            with open(os.path.join(folder, name), "rb") as f:
                repl[int(stem)] = f.read()
    return repl


def images(d):
    """[(number, asset offset, format, width, height, length)] in file order."""
    secs = skn_info.skn_parse(bytes(d))["sections"]
    s2, s3, s4 = secs["sec2"], secs["sec3"], secs["sec4"]
    recs = image_records(d, s2)
    out, o = [], s3 + 8
    while o + 4 <= s4:
        ln = skn_info.u32(d, o)
        if not ln or o + 4 + ln > s4 or o not in recs:
            break
        r = recs[o][0]
        out.append((len(out), o, d[r + 10], struct.unpack_from("<H", d, r + 12)[0],
                    struct.unpack_from("<H", d, r + 14)[0], ln))
        o = (o + 4 + ln + 3) & ~3
    return out


def image_records(d, s2):
    """asset offset -> [record offsets] for the 28-byte image records."""
    recs, o = {}, 0x30
    while o + 4 <= s2:
        sz = skn_info.u24(d, o)
        if sz < 4:
            break
        if sz == 28 and d[o + 20:o + 24] == b"\0\0\0\0":
            recs.setdefault(skn_info.u32(d, o + 24), []).append(o)
        o += sz
    return recs


def recolour(d, perm, repl=None):
    """Return (new skn bytes, stats).  The length does not change.

    `perm` None keeps the colours; `repl` {image number: PNG bytes} puts new
    images in (same width and height as the record says; an RGB565 image is
    converted from the PNG)."""
    repl = dict(repl or {})
    d = bytearray(d)
    secs = skn_info.skn_parse(bytes(d))["sections"]
    s2, s3, s4 = secs["sec2"], secs["sec3"], secs["sec4"]
    recs = image_records(d, s2)
    out, moved = bytearray(), {}
    st = {"png": 0, "rgb565": 0, "kept": 0, "replaced": 0, "made_rgba": 0}
    o, num = s3 + 8, -1
    while o + 4 <= s4:
        ln = skn_info.u32(d, o)
        if not ln or o + 4 + ln > s4:
            break
        if len(recs.get(o, ())) != 1:
            raise ValueError("asset at %#x has %d image records" % (o, len(recs.get(o, ()))))
        blob = bytes(d[o + 4:o + 4 + ln])
        fmt = d[recs[o][0] + 10]
        num += 1
        if num in repl:
            new = repl.pop(num)
            size = struct.unpack_from("<HH", d, recs[o][0] + 12)
            if fmt not in (FMT_PNG, FMT_RGB565) or tuple(png_size(new)) != size:
                raise ValueError("image %d is %dx%d format %#x, the new one is %dx%d"
                                 % ((num,) + size + (fmt,) + tuple(png_size(new))))
            if fmt == FMT_RGB565:
                new = rgb565_from_png(new)
            elif png_colour_type(new) == 2:
                new = png_rgba(new)            # the firmware needs the alpha channel
                st["made_rgba"] += 1
            st["replaced"] += 1
        elif perm is None:
            new = blob
            st["kept"] += 1
        elif blob[:8] == PNG_SIG:
            new = png_green(blob) if perm == GREEN else png_perm(blob, perm)
            st["png"] += 1
        elif fmt == FMT_RGB565 and blob[:1] == b"\x78" and perm == GREEN and len(zlib.decompress(blob)) != 2 * int.from_bytes(d[recs[o][0] + 12:recs[o][0] + 14], "little") * int.from_bytes(d[recs[o][0] + 14:recs[o][0] + 16], "little"):
            new = blob          # not width x height pixels (EU 2011: image 3118); left alone
            st["kept"] += 1
        elif fmt == FMT_RGB565 and blob[:1] == b"\x78":
            new = rgb565_green(blob) if perm == GREEN else rgb565_perm(blob, perm)
            st["rgb565"] += 1
        else:
            new = blob
            st["kept"] += 1
        moved[o] = s3 + 8 + len(out)
        out += struct.pack("<I", len(new)) + new + bytes(-len(new) % 4)
        o = (o + 4 + ln + 3) & ~3
    if repl:
        raise ValueError("no image numbered %s" % ", ".join(map(str, sorted(repl))))
    room = s4 - (s3 + 8)
    if len(out) > room:
        raise ValueError("the images need %d bytes, section 3 has %d" % (len(out), room))
    d[s3 + 8:s4] = out + bytes(room - len(out))
    for old, new in moved.items():
        struct.pack_into("<I", d, recs[old][0] + 24, new)
    st["bytes"], st["room"] = len(out), room
    return bytes(d), st


def card_skn(image):
    fat = skn_info.Fat16(image, TFAT_OFFSET)
    try:
        e = [x for x in skn_info.tfat_walk(fat) if x["path"].lower().endswith("/001/substance.skn")][0]
        chain = fat.chain(e["clus"])
        return fat.read(e["clus"])[:e["size"]], chain, fat.data_off, fat.clus
    finally:
        fat.close()


def write_back(image, new, chain, data_off, clus):
    with open(image, "r+b") as f:
        for i, c in enumerate(chain):
            part = new[i * clus:(i + 1) * clus]
            if part:
                f.seek(data_off + (c - 2) * clus)
                f.write(part)


# --------------------------------------------------------------------------
# Self-test (synthetic skin; no vendor data)
# --------------------------------------------------------------------------

def _png(w, h, rgba):
    raw = b"".join(b"\0" + bytes(rgba) * w for _ in range(h))
    return (PNG_SIG + png_chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + png_chunk(b"tEXt", b"k\0v") + png_chunk(b"IDAT", zlib.compress(raw, 9)) + png_chunk(b"IEND", b""))


def _skn(assets):
    """assets: [(format, w, h, bytes)] -> a small .skn with one record each."""
    head = struct.pack("<II", skn_info.SECTION_BASE, skn_info.FIXED_WORD) + bytes(0x28)
    tree_len = 28 * len(assets)
    s2 = 0x30 + tree_len
    s3 = (s2 + 8 + 3) & ~3
    body, offs = bytearray(), []
    for _, _, _, b in assets:
        offs.append(s3 + 8 + len(body))
        body += struct.pack("<I", len(b)) + b + bytes(-len(b) % 4)
    body += bytes(64)                      # spare room, as the factory file has
    tree = b"".join(struct.pack("<I", 28) + b"\x07\x01\0\0" + bytes([0, 1, fmt, 0]) + struct.pack("<HH", w, h)
                    + b"\xff\xff\xff\xff" + bytes(4) + struct.pack("<I", off)
                    for (fmt, w, h, _), off in zip(assets, offs))
    d = (head + tree + struct.pack("<II", skn_info.SECTION_TAG | 2, 0) + bytes(s3 - s2 - 8)
         + struct.pack("<II", skn_info.SECTION_TAG | 3, len(body)) + body
         + struct.pack("<I", skn_info.SECTION_TAG | 4) + b"XxX-yYyY-Zz".ljust(16, b"\0") + b"SKINSK10TEST.000")
    return d


def selftest():
    ok = True

    def check(name, cond):
        nonlocal ok
        print("  %-58s %s" % (name, "PASS" if cond else "FAIL"))
        ok = ok and cond

    blue = _png(5, 3, (10, 20, 200, 255))
    buf = zlib.compress(struct.pack("<4H", 0x001F, 0x07E0, 0xF800, 0x0003), 6)
    raw7 = b"\x12\x34" * 6
    d = _skn([(FMT_PNG, 5, 3, blue), (FMT_RGB565, 2, 2, buf), (0x07, 3, 2, raw7)])
    new, st = recolour(d, (0, 2, 1))        # new green = old blue
    check("file length unchanged", len(new) == len(d))
    check("counts: 1 PNG, 1 RGB565, 1 kept", (st["png"], st["rgb565"], st["kept"]) == (1, 1, 1))
    secs = skn_info.skn_parse(new)["sections"]
    recs = image_records(new, secs["sec2"])
    blobs = []
    for off in sorted(recs):
        ln = skn_info.u32(new, off)
        blobs.append(new[off + 4:off + 4 + ln])
    check("every record points at an asset", len(blobs) == 3 and blobs[0][:8] == PNG_SIG)
    px = zlib.decompress(b"".join(c for t, c in png_chunks(blobs[0]) if t == b"IDAT"))
    check("PNG pixel (10,20,200) became (10,200,20), alpha kept", px[1:5] == bytes((10, 200, 20, 255)))
    check("comment chunk dropped", all(t != b"tEXt" for t, _ in png_chunks(blobs[0])))
    check("RGB565 blue became green", struct.unpack("<4H", zlib.decompress(blobs[1]))[:3] == (0x07C0, 0x001F, 0xF800))
    check("RGB565 stream keeps the 78 9c header", blobs[1][:2] == b"\x78\x9c")
    check("raw asset untouched", blobs[2] == raw7)
    check("trailer untouched", new[-32:] == d[-32:])
    again, _ = recolour(new, (0, 2, 1))
    back = image_records(again, secs["sec2"])
    off = sorted(back)[0]
    px2 = zlib.decompress(b"".join(c for t, c in png_chunks(again[off + 4:off + 4 + skn_info.u32(again, off)]) if t == b"IDAT"))
    check("the swap twice gives the first pixels back", px2[1:5] == bytes((10, 20, 200, 255)))
    # negative controls
    bad = bytearray(d)
    struct.pack_into("<I", bad, 0x30 + 24, 0x7777)
    try:
        recolour(bytes(bad), (0, 2, 1))
        check("an asset no record names is refused", False)
    except ValueError:
        check("an asset no record names is refused", True)
    red, _ = recolour(d, (2, 1, 0))
    off = sorted(image_records(red, secs["sec2"]))[0]
    px3 = zlib.decompress(b"".join(c for t, c in png_chunks(red[off + 4:off + 4 + skn_info.u32(red, off)]) if t == b"IDAT"))
    check("permutation bgr: (10,20,200) became (200,20,10)", px3[1:5] == bytes((200, 20, 10, 255)))
    global png_perm
    keep = png_perm
    png_perm = lambda b, perm: b + bytes(200)      # an image that grows past the spare room
    try:
        recolour(d, (0, 2, 1))
        check("a skin whose images do not fit is refused", False)
    except ValueError:
        check("a skin whose images do not fit is refused", True)
    finally:
        png_perm = keep
    # --perm green
    for ft in range(5):
        rows0 = [bytearray((10, 20, 200, 255, 250, 140, 0, 255, 7, 9, 8, 1)), bytearray((1, 2, 3, 4, 90, 80, 70, 60, 0, 255, 0, 9))]
        raw_f = _filter([ft, ft], rows0, 4)
        check("PNG filter %d: filter then unfilter gives the rows back" % ft, _unfilter(raw_f, 3, 2, 4)[1] == rows0)
    mix = (PNG_SIG + png_chunk(b"IHDR", struct.pack(">IIBBBBB", 3, 2, 8, 6, 0, 0, 0))
           + png_chunk(b"IDAT", zlib.compress(_filter([4, 1], rows0, 4), 9)) + png_chunk(b"IEND", b""))
    gr = png_green(mix)
    gt, grows = _unfilter(zlib.decompress(b"".join(c for t, c in png_chunks(gr) if t == b"IDAT")), 3, 2, 4)
    check("green: blue (10,20,200) became (10,200,20), orange (250,140,0) stayed", bytes(grows[0][:8]) == bytes((10, 200, 20, 255, 250, 140, 0, 255)))
    check("green: every row keeps its filter type", gt == [4, 1])
    check("green: RGB565 blue became green, red stayed", struct.unpack("<4H", zlib.decompress(rgb565_green(buf)))[:3] == (0x07C0, 0x07E0, 0xF800))
    check("green: RGB565 colour key 0x03ff kept", struct.unpack("<H", zlib.decompress(rgb565_green(zlib.compress(struct.pack("<H", KEY565)))))[0] == KEY565)
    # replacements
    new_png = _png(5, 3, (1, 2, 3, 255))
    two = (PNG_SIG + png_chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
           + png_chunk(b"IDAT", zlib.compress(b"\0\xff\0\0\0\xff\0" + b"\2\0\0\xff\0\1\0", 9)) + png_chunk(b"IEND", b""))
    check("PNG decoder: rows with filter 0 and Up", png_pixels(two) == (2, 2, bytes((255, 0, 0, 0, 255, 0, 255, 0, 255, 0, 0, 0))))
    rep, st2 = recolour(d, None, {0: new_png, 1: two})
    rr = sorted(image_records(rep, secs["sec2"]))
    got = [rep[o + 4:o + 4 + skn_info.u32(rep, o)] for o in rr]
    check("replaced PNG goes in as given", got[0] == new_png and st2["replaced"] == 2)
    check("replaced RGB565 is made from the PNG", struct.unpack("<4H", zlib.decompress(got[1])) == (0xF800, 0x07E0, 0xF81F, 0))
    check("without a permutation the rest is untouched", got[2] == raw7 and len(rep) == len(d))
    rgb_png = (PNG_SIG + png_chunk(b"IHDR", struct.pack(">IIBBBBB", 5, 3, 8, 2, 0, 0, 0))
               + png_chunk(b"IDAT", zlib.compress(b"".join(b"\0" + bytes((1, 2, 3)) * 5 for _ in range(3)), 9))
               + png_chunk(b"IEND", b""))
    rep3, st3 = recolour(d, None, {0: rgb_png})
    o3 = sorted(image_records(rep3, secs["sec2"]))[0]
    got3 = rep3[o3 + 4:o3 + 4 + skn_info.u32(rep3, o3)]
    _, rows3 = _unfilter(zlib.decompress(b"".join(c for t, c in png_chunks(got3) if t == b"IDAT")), 5, 3, 4)
    check("an RGB replacement PNG goes in as opaque RGBA", png_colour_type(got3) == 6 and st3["made_rgba"] == 1
          and all(bytes(r) == bytes((1, 2, 3, 255)) * 5 for r in rows3))
    check("an RGBA replacement PNG is not touched", st2["made_rgba"] == 0)
    for label, bad_repl in (("a new image of another size is refused", {0: two}), ("a number past the last image is refused", {9: new_png})):
        try:
            recolour(d, None, bad_repl)
            check(label, False)
        except ValueError:
            check(label, True)
    check("images() lists number, format and size", [(n, f, w, h) for n, _, f, w, h, _ in images(d)] == [(0, FMT_PNG, 5, 3), (1, FMT_RGB565, 2, 2), (2, 0x07, 3, 2)])
    print("selftest:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("image", nargs="?", help="card image")
    ap.add_argument("--perm", default="rbg", help="channel order of the new image, e.g. rbg: new green = old blue; "
                    "or 'green': blue turns green, orange stays (green = max(g, b), blue = min(g, b))")
    ap.add_argument("--from-skn", help="start from this .skn (a factory copy) instead of the card's")
    ap.add_argument("--save-skn", help="write the card's current .skn here before anything else")
    ap.add_argument("--replace", metavar="DIR", help="put the images NNNN.png of this folder in (after the recolour)")
    ap.add_argument("--list", action="store_true", help="print number, size and format of every image and stop")
    ap.add_argument("--out-skn", help="also write the new .skn here")
    ap.add_argument("--write", action="store_true", help="write the recoloured skin into the image")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.image or (a.perm != GREEN and sorted(a.perm) != ["b", "g", "r"]):
        ap.error("need an image and a --perm made of r, g and b, or --perm green")
    cur, chain, data_off, clus = card_skn(a.image)
    if a.save_skn:
        with open(a.save_skn, "wb") as f:
            f.write(cur)
    src = cur
    if a.from_skn:
        with open(a.from_skn, "rb") as f:
            src = f.read()
        if len(src) != len(cur):
            raise SystemExit("%s is %d bytes, the card's skin is %d" % (a.from_skn, len(src), len(cur)))
    if a.list:
        for n, off, fmt, w, h, ln in images(src):
            print("%04d  %4dx%-4d  format %#04x  %7d bytes  at %#x" % (n, w, h, fmt, ln, off))
        return 0
    perm = None if a.perm == "rgb" else GREEN if a.perm == GREEN else tuple("rgb".index(c) for c in a.perm)
    new, st = recolour(src, perm, replacements(a.replace) if a.replace else None)
    if a.out_skn:
        with open(a.out_skn, "wb") as f:
            f.write(new)
    chk = skn_info.skn_parse(new)["assets"]
    print("recoloured: %d PNG, %d RGB565, %d kept, %d replaced; section 3 uses %d of %d bytes" %
          (st["png"], st["rgb565"], st["kept"], st["replaced"], st["bytes"], st["room"]))
    if st["made_rgba"]:
        print("made RGBA: %d replacement PNG had no alpha channel (the firmware needs one)" % st["made_rgba"])
    print("check: %d assets, %d complete PNG, %d zlib streams" % (chk["count"], chk["png_complete"], chk["zlib_ok"]))
    if a.write:
        write_back(a.image, new, chain, data_off, clus)
        print("written: %d clusters" % len(chain))
    return 0


if __name__ == "__main__":
    sys.exit(main())
