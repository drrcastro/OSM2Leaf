#!/usr/bin/env python3
"""Put our own chain badges into slots of BICON001.DAT, in place (EXP H158).

``BICON001.DAT`` (see ``tools/poi_icons.py``) holds 103 PNG icons; a table at 0x100E gives
each icon's start and size in 2-byte units.  Every PNG is preceded by an 8-byte big-endian
header ``u16 width, u16 height, u16 kind (0x1118), u16 code``, and a table entry's size runs
up to the *next* icon's header inclusive, so the free room of icon i ends 8 bytes before the
next PNG.  ICLDLL binary-searches the icons by ``code & 0x1fff``: codes must ascend with the
slot index.

A badge is written into the room of the icon it replaces, the rest of the room is zeroed,
the header's width/height follow the badge and the code can be changed (``INDEX=png@CODE``).
No table entry and no other icon moves and the file keeps its length, so
``tools/imgpatch.py`` can put it on a card without a resize.  (The first version of this
tool zeroed the next icon's header too; the unit then fell back to the generic icon.)

The badges are this project's own drawings (``skins/green-grid/chain-badges``): a coloured
tile with the chain's name in plain letters or a simple picture, never a chain's logo.

    python3 tools/bicon_badges.py show BICON001.DAT
    python3 tools/bicon_badges.py write BICON001.DAT OUT.DAT 16=max.png@0x385 27=zabka.png
    python3 tools/bicon_badges.py write BICON001.DAT OUT.DAT --list skins/green-grid/chain-badges/bicon-pl.txt
    python3 tools/bicon_badges.py --selftest

Stdlib only.
"""
import argparse
import os
import struct
import sys
import zlib

PNG = b"\x89PNG\r\n\x1a\n"
COUNT_OFF, TABLE_OFF, DATA_OFF, UNIT, HDR = 0x100A, 0x100E, 0x1408, 2, 8


def table(data):
    """[(png offset, free room)] of every icon; room stops before the next icon's header."""
    n = struct.unpack_from(">H", data, COUNT_OFF)[0]
    out = []
    for i in range(n):
        start, size = struct.unpack_from(">II", data, TABLE_OFF + 8 * i)
        off = DATA_OFF + start * UNIT
        if i + 1 < n:
            room = DATA_OFF + struct.unpack_from(">I", data, TABLE_OFF + 8 * (i + 1))[0] * UNIT - HDR - off
        else:
            room = min(size * UNIT, len(data) - off)   # the last entry runs past the file end
        out.append((off, room))
    return out


def header(data, i):
    """(width, height, kind, code) from the 8 bytes before icon i."""
    off = table(data)[i][0]
    return struct.unpack_from(">4H", data, off - HDR)


def factory_png(data, i):
    """The PNG of icon i (up to IEND), to copy it under another code."""
    off = table(data)[i][0]
    p = off + 8
    while data[p + 4:p + 8] != b"IEND":
        p += 12 + struct.unpack_from(">I", data, p)[0]
    return bytes(data[off:p + 12])


def png_size(blob):
    """(width, height, colour type) of a PNG, or None."""
    if blob[:8] != PNG or blob[12:16] != b"IHDR":
        return None
    w, h = struct.unpack_from(">II", blob, 16)
    return w, h, blob[25]


def put(data, slots):
    """Write {index: png or (png, code)} into a copy of data; ValueError on misfit or bad order."""
    out = bytearray(data)
    rooms = table(data)
    for i, val in sorted(slots.items()):
        blob, code = val if isinstance(val, tuple) else (val, None)
        if not 0 <= i < len(rooms):
            raise ValueError("no icon %d" % i)
        off, room = rooms[i]
        size = png_size(blob)
        if size is None:
            raise ValueError("icon %d: not a PNG" % i)
        if len(blob) > room:
            raise ValueError("icon %d: badge %d bytes > room %d" % (i, len(blob), room))
        out[off:off + room] = blob + bytes(room - len(blob))
        w, h, kind, old = struct.unpack_from(">4H", out, off - HDR)
        struct.pack_into(">4H", out, off - HDR, size[0], size[1], kind,
                         old if code is None else code)
    codes = [struct.unpack_from(">H", out, o - 2)[0] & 0x1FFF for o, _r in rooms]
    for i in range(1, len(codes)):
        if codes[i] <= codes[i - 1]:
            raise ValueError("codes must ascend: icon %d 0x%x after 0x%x" % (i, codes[i], codes[i - 1]))
    return bytes(out)


def _png(w, h, rgb=(10, 20, 30), extra=b""):
    def chunk(kind, payload):
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    return (PNG + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + extra
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _synthetic():
    """A 3-icon BICON laid out like the factory file (headers, size covers the next header)."""
    icons = [_png(32, 32, (i, i, i), b"\0" * 300) for i in range(3)]
    data = bytearray(DATA_OFF)
    struct.pack_into(">H", data, COUNT_OFF, 3)
    data += struct.pack(">4H", 32, 32, 0x1118, 0x100)
    pos = HDR
    for i, ic in enumerate(icons):
        ic += bytes(-len(ic) % UNIT)
        nxt = struct.pack(">4H", 32, 32, 0x1118, 0x101 + i) if i < 2 else bytes(HDR)
        struct.pack_into(">II", data, TABLE_OFF + 8 * i, pos // UNIT, (len(ic) + HDR) // UNIT)
        data += ic + nxt
        pos += len(ic) + HDR
    return bytes(data[:-4])                    # last table entry runs past the end


def selftest():
    data = _synthetic()
    assert [header(data, i)[3] for i in range(3)] == [0x100, 0x101, 0x102]
    assert [png_size(data[o:o + 33]) for o, _r in table(data)] == [(32, 32, 2)] * 3
    small = _png(20, 12, (200, 0, 0))
    new = put(data, {1: small})
    assert len(new) == len(data) and table(new) == table(data)
    o1, r1 = table(new)[1]
    assert new[o1:o1 + len(small)] == small and not any(new[o1 + len(small):o1 + r1])
    assert header(new, 1) == (20, 12, 0x1118, 0x101)
    assert header(new, 2) == header(data, 2), "next icon's header must survive"
    o0, r0 = table(new)[0]
    o2, _r2 = table(new)[2]
    assert new[:o1 - HDR] == data[:o1 - HDR] and new[o2 - HDR:] == data[o2 - HDR:]
    assert header(put(data, {1: (small, 0x2101)}), 1)[3] == 0x2101   # flag bits above 0x1fff
    assert put(data, {2: _png(32, 32)})[:o2 - HDR] == data[:o2 - HDR]
    assert factory_png(data, 0) == _png(32, 32, (0, 0, 0), b"\0" * 300)
    for bad in ({5: small}, {1: b"nope"}, {1: _png(32, 32, extra=b"\0" * 4000)},
                {1: (small, 0x100)}, {1: (small, 0x102)}):
        try:
            put(data, bad)
        except ValueError:
            continue
        raise AssertionError("accepted %r" % list(bad))
    # --list rows read relative to the list, command-line slots relative to the current folder
    import tempfile
    here = os.getcwd()
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(os.path.join(t, "lst")); os.makedirs(os.path.join(t, "cwd"))
        open(os.path.join(t, "lst", "a.png"), "wb").write(small)
        open(os.path.join(t, "cwd", "b.png"), "wb").write(_png(16, 16))
        open(os.path.join(t, "lst", "l.txt"), "w").write("1 a.png\n")
        open(os.path.join(t, "in.dat"), "wb").write(data)
        try:
            os.chdir(os.path.join(t, "cwd"))
            main(["write", os.path.join(t, "in.dat"), os.path.join(t, "out.dat"), "2=b.png",
                  "--list", os.path.join(t, "lst", "l.txt")])
        finally:
            os.chdir(here)
        got = open(os.path.join(t, "out.dat"), "rb").read()
        assert header(got, 1)[:2] == (20, 12) and header(got, 2)[:2] == (16, 16)
    print("bicon_badges selftest OK")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", nargs="?", choices=("show", "write"))
    ap.add_argument("bicon", nargs="?")
    ap.add_argument("out", nargs="?", help="write: output file")
    ap.add_argument("slots", nargs="*", help="write: INDEX=badge.png[@CODE]; INDEX=slot:N copies icon N of the input")
    ap.add_argument("--list", help="write: a file of lines 'INDEX SOURCE [CODE]', SOURCE relative to it or slot:N")
    ap.add_argument("--selftest", action="store_true", help="run the built-in test")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.cmd or not a.bicon:
        ap.error("a command and BICON001.DAT are needed")
    data = open(a.bicon, "rb").read()
    if a.cmd == "show":
        for i, (o, r) in enumerate(table(data)):
            w, h, t = png_size(data[o:o + 33]) or (0, 0, 0)
            hw, hh, kind, code = header(data, i)
            print("%3d  0x%06x  room %5d  code 0x%04x kind 0x%04x  hdr %dx%d  png %dx%d type %d"
                  % (i, o, r, code, kind, hw, hh, w, h, t))
        return 0
    if not a.out:
        ap.error("write needs OUT")
    specs = [(s, ".") for s in a.slots]       # a slot named on the command line: relative to here
    if a.list:
        base = os.path.dirname(os.path.abspath(a.list))   # a row of the list: relative to the list
        for line in open(a.list, encoding="utf-8"):
            f = line.split("#")[0].split()
            if f:
                specs.append(("%s=%s" % (f[0], f[1]) + ("@" + f[2] if len(f) > 2 else ""), base))
    slots = {}
    for s, base in specs:
        i, _, rest = s.partition("=")
        path, _, code = rest.partition("@")
        blob = factory_png(data, int(path[5:])) if path.startswith("slot:") else \
            open(os.path.join(base, path), "rb").read()
        slots[int(i)] = (blob, int(code, 0)) if code else blob
    out = put(data, slots)
    open(a.out, "wb").write(out)
    print("wrote %d badges to %s" % (len(slots), a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
