#!/usr/bin/env python3
"""PNG pictures inside CE ROM image A on the card: list, recolour in place (EXP H154).

Image A (``Navi.exe`` and the application DLLs) is stored twice on the card,
NB00 at 0x200000 and NB01 at 0x2000000.  Each copy has a 512-byte ``NKOK``
header: u32 length at +0x00, ``SUM4`` at +0x30, u32 checksum at +0x34 over the
little-endian u32 words of ``[base+0x200, base+0x200+length)``
(``tools/ze0_consent.py``, docs/format/validation.md).

The map pictures that are not in the player skin live here as plain 8-bit
RGBA PNG files, uncompressed in the ROM and 4-byte aligned: the car position
arrow (95 x 95, 64 headings x 2 shades), the car arrow of the 3D view
(95 x 56, 24 x 2), the lane arrows (height 124), junction views, 3D
landmarks.  A PNG is replaced only by one of the same size or shorter (the
rest of its room is zeroed), so no address in the ROM moves; both copies and
both SUM4 words are written.

Usage:
  rom_png.py CARD.img list
  rom_png.py CARD.img extract DIR                 # NNN.png, for looking only (vendor data, never commit)
  rom_png.py CARD.img green [--set car,lanes] [--write]
  rom_png.py CARD.img replace DIR [--write]       # DIR/NNN.png replaces picture NNN (same size, must fit)
  rom_png.py --selftest

``green`` sets (the pictures are chosen by size):
  car    95x95 and 95x56: red and green channels swapped, so the red 3D arrow
         turns green with the same shading (same packed size).
  lanes  height 124: white -> theme green #3cff78, grey -> darker green;
         re-packed, kept only where it fits its room.

Stdlib only.
"""
import argparse
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import skin_recolour as R  # noqa: E402

COPIES = (0x200000, 0x2000000)
NKOK_LEN, NKOK_TAG, NKOK_SUM4 = 0x00, 0x30, 0x34
IEND = b"IEND\xaeB`\x82"


def u32(d, o):
    return struct.unpack_from("<I", d, o)[0]


def sum4(data, base):
    n = u32(data, base + NKOK_LEN)
    body = memoryview(data)[base + 0x200:base + 0x200 + n]
    return sum(struct.unpack("<%dI" % (n // 4), body)) & 0xFFFFFFFF


def pngs(data, base):
    """[(offset in the copy, length, width, height)] of the PNG files of one copy."""
    n = u32(data, base + NKOK_LEN)
    lo, hi, out = base + 0x200, base + 0x200 + n, []
    p = data.find(R.PNG_SIG, lo, hi)
    while p >= 0:
        e = data.find(IEND, p, hi)
        if e < 0:
            break
        if data[p + 12:p + 16] == b"IHDR":
            w, h = struct.unpack_from(">II", data, p + 16)
            out.append((p - base, e + 8 - p, w, h))
        p = data.find(R.PNG_SIG, e, hi)
    return out


def load(path):
    with open(path, "rb") as f:
        return bytearray(f.read(COPIES[1] + 0x1E00000))


def check_copies(data):
    for b in COPIES:
        if data[b + NKOK_TAG:b + NKOK_TAG + 4] != b"SUM4":
            raise SystemExit("rom_png: no SUM4 tag at 0x%x (not a ZE0 card?)" % b)
        if sum4(data, b) != u32(data, b + NKOK_SUM4):
            raise SystemExit("rom_png: SUM4 of copy 0x%x does not match; fix the card first" % b)
    a, b = (pngs(data, c) for c in COPIES)
    if a != b:
        raise SystemExit("rom_png: the two copies hold different PNG tables")
    return a


def _best_filters(rows, bpp):
    """Per row the filter type with the smallest sum of |signed bytes| (the usual heuristic)."""
    types, prev = [], bytes(len(rows[0]))
    for row in rows:
        best = None
        for f in range(5):
            b = R._filter([f], [row], bpp) if f in (0, 1) else R._filter([2, f], [prev, row], bpp)[len(row) + 1:]
            cost = sum(x if x < 128 else 256 - x for x in b[1:])
            if best is None or cost < best[0]:
                best = (cost, f)
        types.append(best[1])
        prev = row
    return types


def _pack(ihdr, types, rows, bpp):
    """Smallest PNG over a few filter choices and deflate settings."""
    h = len(rows)
    best = None
    for tt in (types, _best_filters(rows, bpp), [0] * h, [1] * h, [2] * h, [4] * h):
        raw = R._filter(tt, rows, bpp)
        for strat in (zlib.Z_DEFAULT_STRATEGY, zlib.Z_FILTERED):
            for mem in (8, 9):
                c = zlib.compressobj(9, zlib.DEFLATED, 15, mem, strat)
                z = c.compress(raw) + c.flush()
                if best is None or len(z) < len(best):
                    best = z
    return R.PNG_SIG + R.png_chunk(b"IHDR", ihdr) + R.png_chunk(b"IDAT", best) + R.png_chunk(b"IEND", b"")


def _recode(blob, fn, q=1):
    cs = list(R.png_chunks(blob))
    w, h, depth, ctype, _, _, lace = struct.unpack(">IIBBBBB", cs[0][1])
    if depth != 8 or lace or ctype != 6:
        return blob
    raw = zlib.decompress(b"".join(d for t, d in cs if t == b"IDAT"))
    types, rows = R._unfilter(raw, w, h, 4)
    for row in rows:
        fn(row)
        if q > 1:   # coarser colour steps pack smaller; alpha stays exact
            for c in range(3):
                row[c::4] = bytes(min(255, (v + q // 2) // q * q) for v in row[c::4])
    return _pack(cs[0][1], types, rows, 4)


def _swap(row):
    r, g = bytes(row[0::4]), bytes(row[1::4])
    row[0::4], row[1::4] = g, r


def _lane(row):
    lum = bytes(max(a, b, c) for a, b, c in zip(row[0::4], row[1::4], row[2::4]))
    row[0::4] = bytes(v * 60 // 255 for v in lum)
    row[1::4] = lum
    row[2::4] = bytes(v * 120 // 255 for v in lum)


def png_swap_rg(blob, q=1):
    """Red and green channels swapped: the red arrow turns green, shading kept."""
    return _recode(blob, _swap, q)


def png_lane_green(blob, q=1):
    """White -> #3cff78, grey g -> (g*60/255, g, g*120/255); alpha kept."""
    return _recode(blob, _lane, q)


SETS = {
    "car": (lambda w, h: (w, h) in ((95, 95), (95, 56)), png_swap_rg),
    "lanes": (lambda w, h: h == 124, png_lane_green),
}


def _already_green(data, table, pick):
    """The red/green swap is its own inverse: refuse a second run (first picked PNG greener than red)."""
    for off, ln, w, h in table:
        if pick(w, h):
            _, _, rgb = R.png_pixels(bytes(data[COPIES[0] + off:COPIES[0] + off + ln]))
            return sum(rgb[1::3]) > sum(rgb[0::3])
    return False


def recolour(data, table, names):
    done = kept = 0
    for name in names:
        pick, fn = SETS[name]
        if name == "car" and _already_green(data, table, pick):
            print("car arrows are already green: left as they are")
            continue
        for i, (off, ln, w, h) in enumerate(table):
            if not pick(w, h):
                continue
            # room = the PNG plus the zero bytes before the next one (alignment)
            room = ln
            end = table[i + 1][0] if i + 1 < len(table) else off + ln
            while room < end - off and room < ln + 64 and data[COPIES[0] + off + room] == 0:
                room += 1
            old = bytes(data[COPIES[0] + off:COPIES[0] + off + ln])
            for q in (1, 2, 4, 8, 16):    # colour step: exact first, coarser only when it does not fit
                new = fn(old, q)
                if len(new) <= room:
                    break
            if len(new) > room:
                kept += 1
                continue
            for b in COPIES:
                data[b + off:b + off + room] = new + bytes(room - len(new))
            done += 1
    for b in COPIES:
        struct.pack_into("<I", data, b + NKOK_SUM4, sum4(data, b))
    return done, kept


def _room(data, table, i):
    """Bytes picture i may take: its PNG plus the zero bytes before the next one (alignment)."""
    off, ln = table[i][0], table[i][1]
    end = table[i + 1][0] if i + 1 < len(table) else off + ln
    room = ln
    while room < end - off and room < ln + 64 and data[COPIES[0] + off + room] == 0:
        room += 1
    return room


def replace(data, table, files):
    """files: {index: PNG bytes}. Same width and height required; refused when it does not fit."""
    done, refused = 0, []
    for i, new in sorted(files.items()):
        off, ln, w, h = table[i]
        if new[:8] != R.PNG_SIG or struct.unpack_from(">II", new, 16) != (w, h):
            refused.append("%03d: not a %dx%d PNG" % (i, w, h))
            continue
        room = _room(data, table, i)
        if len(new) > room:
            refused.append("%03d: %d bytes for a room of %d" % (i, len(new), room))
            continue
        for b in COPIES:
            data[b + off:b + off + room] = new + bytes(room - len(new))
        done += 1
    for b in COPIES:
        struct.pack_into("<I", data, b + NKOK_SUM4, sum4(data, b))
    return done, refused


def selftest():
    ok = 0

    def check(name, cond):
        nonlocal ok
        print(("ok   " if cond else "FAIL ") + name)
        ok += 0 if cond else 1

    def png(w, h, px, level=9):
        raw = b"".join(b"\x00" + bytes(px[y * w * 4:(y + 1) * w * 4]) for y in range(h))
        ih = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
        return R.PNG_SIG + R.png_chunk(b"IHDR", ih) + R.png_chunk(b"IDAT", zlib.compress(raw, level)) + R.png_chunk(b"IEND", b"")
    car = png(95, 95, [200, 30, 30, 255] * (95 * 95))
    lane = png(25, 124, [255, 255, 255, 255, 0, 0, 0, 0] * (25 * 62), level=0)
    size = 0x8000
    data = bytearray(COPIES[1] + 0x200 + size)
    for b in COPIES:
        body = bytearray(size)
        body[16:16 + len(car)] = car
        p = (16 + len(car) + 3) & ~3
        body[p:p + len(lane)] = lane
        data[b + 0x200:b + 0x200 + size] = body
        struct.pack_into("<I", data, b + NKOK_LEN, size)
        data[b + NKOK_TAG:b + NKOK_TAG + 4] = b"SUM4"
        struct.pack_into("<I", data, b + NKOK_SUM4, sum4(data, b))
    t = check_copies(data)
    check("finds both PNGs", [(w, h) for _, _, w, h in t] == [(95, 95), (25, 124)])
    done, kept = recolour(data, t, ["car", "lanes"])
    check("both replaced", (done, kept) == (2, 0))
    t2 = check_copies(data)
    check("table unchanged, SUM4 fixed", t2 is not None and [o for o, _, _, _ in t2] == [o for o, _, _, _ in t])
    w, h, rgb = R.png_pixels(bytes(data[COPIES[0] + t[0][0]:COPIES[0] + t[0][0] + t[0][1]]))
    check("car turns green", rgb[:3] == bytes((30, 200, 30)))
    o = COPIES[1] + t[1][0]
    w, h, rgb = R.png_pixels(bytes(data[o:o + t[1][1]]))
    check("lane white -> theme green", rgb[:3] == bytes((60, 255, 120)))
    recolour(data, t2, ["car"])
    w, h, rgb = R.png_pixels(bytes(data[COPIES[0] + t[0][0]:COPIES[0] + t[0][0] + t[0][1]]))
    check("a second run leaves the car arrow green", rgb[:3] == bytes((30, 200, 30)))
    check("copies identical", data[COPIES[0]:COPIES[0] + 0x200 + size] == data[COPIES[1]:COPIES[1] + 0x200 + size])
    t3 = check_copies(data)
    mine = png(95, 95, [1, 2, 3, 255] * (95 * 95))
    done, refused = replace(data, t3, {0: mine, 1: mine})
    check("replace: same-size picture written, wrong size refused", done == 1 and len(refused) == 1)
    w, h, rgb = R.png_pixels(bytes(data[COPIES[1] + t3[0][0]:COPIES[1] + t3[0][0] + len(mine)]))
    check("replace: both copies hold the new picture", rgb[:3] == bytes((1, 2, 3))
          and [o for o, _, _, _ in check_copies(data)] == [o for o, _, _, _ in t3])
    print("selftest:", "PASS" if not ok else "FAIL")
    return 1 if ok else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("image", nargs="?")
    ap.add_argument("cmd", nargs="?", choices=("list", "extract", "green", "replace"))
    ap.add_argument("dir", nargs="?")
    ap.add_argument("--set", default="car,lanes")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.image or not a.cmd:
        ap.error("CARD and a command are needed")
    data = load(a.image)
    table = check_copies(data)
    if a.cmd == "list":
        for i, (off, ln, w, h) in enumerate(table):
            print("%03d  0x%07x  %6d bytes  %dx%d" % (i, off, ln, w, h))
        return 0
    if a.cmd == "extract":
        os.makedirs(a.dir, exist_ok=True)
        for i, (off, ln, w, h) in enumerate(table):
            with open(os.path.join(a.dir, "%03d_%dx%d.png" % (i, w, h)), "wb") as f:
                f.write(data[COPIES[0] + off:COPIES[0] + off + ln])
        print("extracted %d PNG to %s" % (len(table), a.dir))
        return 0
    if a.cmd == "replace":
        files = {}
        for n in sorted(os.listdir(a.dir)):
            stem = n.split(".")[0].split("_")[0]
            if n.endswith(".png") and stem.isdigit() and int(stem) < len(table):
                with open(os.path.join(a.dir, n), "rb") as f:
                    files[int(stem)] = f.read()
        done, refused = replace(data, table, files)
        for r in refused:
            print("refused", r)
        print("replaced %d of %d PNG" % (done, len(files)))
        if refused:
            return 1
    else:
        names = [s for s in a.set.split(",") if s]
        for s in names:
            if s not in SETS:
                ap.error("unknown set %s" % s)
        done, kept = recolour(data, table, names)
        print("recoloured %d PNG, %d kept (new one did not fit its room)" % (done, kept))
    if a.write:
        with open(a.image, "r+b") as f:
            for b in COPIES:
                n = u32(data, b + NKOK_LEN)
                f.seek(b)
                f.write(data[b:b + 0x200 + n])
        print("written: both copies, SUM4 0x%08x / 0x%08x" % (u32(data, COPIES[0] + NKOK_SUM4), u32(data, COPIES[1] + NKOK_SUM4)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
