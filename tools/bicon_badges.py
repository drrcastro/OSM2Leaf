#!/usr/bin/env python3
"""Put our own chain badges into slots of BICON001.DAT, in place (EXP H158).

``BICON001.DAT`` (see ``tools/poi_icons.py``) holds 103 PNG icons; a table at 0x100E gives
each icon's start and size in 2-byte units.  A badge is written into the room of the icon it
replaces and the rest of the room is zeroed (the factory entries already end with a few
bytes after IEND), so no table entry and no other icon moves and the file keeps its length:
``tools/imgpatch.py`` can put it on a card without a resize.

The badges are this project's own drawings (``skins/green-grid/chain-badges``): a coloured
tile by kind with the chain's name in plain letters, never a chain's logo.

    python3 tools/bicon_badges.py show BICON001.DAT
    python3 tools/bicon_badges.py write BICON001.DAT OUT.DAT 2=orlen.png 6=shell.png ...
    python3 tools/bicon_badges.py --selftest

Stdlib only.
"""
import argparse
import struct
import sys
import zlib

PNG = b"\x89PNG\r\n\x1a\n"
COUNT_OFF, TABLE_OFF, DATA_OFF, UNIT = 0x100A, 0x100E, 0x1408, 2


def table(data):
    """[(offset, room)] of every icon."""
    n = struct.unpack_from(">H", data, COUNT_OFF)[0]
    out = []
    for i in range(n):
        start, size = struct.unpack_from(">II", data, TABLE_OFF + 8 * i)
        out.append((DATA_OFF + start * UNIT, size * UNIT))
    return out


def png_size(blob):
    """(width, height, colour type) of a PNG, or None."""
    if blob[:8] != PNG or blob[12:16] != b"IHDR":
        return None
    w, h = struct.unpack_from(">II", blob, 16)
    return w, h, blob[25]


def put(data, slots):
    """Write {index: png bytes} into a copy of data; ValueError if a badge does not fit."""
    out = bytearray(data)
    rooms = table(data)
    for i, blob in sorted(slots.items()):
        if not 0 <= i < len(rooms):
            raise ValueError("no icon %d" % i)
        off, room = rooms[i]
        if png_size(blob) is None:
            raise ValueError("icon %d: not a PNG" % i)
        if len(blob) > room:
            raise ValueError("icon %d: badge %d bytes > room %d" % (i, len(blob), room))
        room = min(room, len(data) - off)      # the last factory entry runs past the file end
        if len(blob) > room:
            raise ValueError("icon %d: badge %d bytes > room %d" % (i, len(blob), room))
        out[off:off + room] = blob + bytes(room - len(blob))
    return bytes(out)


def _png(w, h, rgb=(10, 20, 30), extra=b""):
    def chunk(kind, payload):
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    return (PNG + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + extra
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def selftest():
    icons = [_png(32, 32, (i, i, i), b"\0" * 300) for i in range(3)]
    data = bytearray(DATA_OFF)
    struct.pack_into(">H", data, COUNT_OFF, 3)
    pos = 0
    for i, ic in enumerate(icons):
        ic += bytes(-len(ic) % UNIT + 8)
        struct.pack_into(">II", data, TABLE_OFF + 8 * i, pos // UNIT, len(ic) // UNIT)
        data += ic
        pos += len(ic)
    data = bytes(data[:-4])                    # last table entry runs 4 bytes past the end
    assert len(put(data, {2: _png(32, 32)})) == len(data)
    assert [png_size(data[o:o + 8 + 25]) for o, _r in table(data)] == [(32, 32, 2)] * 3
    small = _png(32, 32, (200, 0, 0))
    new = put(data, {1: small})
    assert len(new) == len(data) and table(new) == table(data)
    o1, r1 = table(new)[1]
    assert new[o1:o1 + len(small)] == small and not any(new[o1 + len(small):o1 + r1])
    o0, r0 = table(new)[0]
    o2, r2 = table(new)[2]
    assert new[o0:o0 + r0] == data[o0:o0 + r0] and new[o2:] == data[o2:]
    for bad in ({5: small}, {1: b"nope"}, {1: _png(32, 32, extra=b"\0" * 4000)}):
        try:
            put(data, bad)
        except ValueError:
            continue
        raise AssertionError("accepted %r" % list(bad))
    print("bicon_badges selftest OK")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", nargs="?", choices=("show", "write"))
    ap.add_argument("bicon", nargs="?")
    ap.add_argument("out", nargs="?", help="write: output file")
    ap.add_argument("slots", nargs="*", help="write: INDEX=badge.png")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.cmd or not a.bicon:
        ap.error("a command and BICON001.DAT are needed")
    data = open(a.bicon, "rb").read()
    if a.cmd == "show":
        for i, (o, r) in enumerate(table(data)):
            w, h, t = png_size(data[o:o + 33]) or (0, 0, 0)
            print("%3d  0x%06x  room %5d  %dx%d type %d" % (i, o, r, w, h, t))
        return 0
    if not a.out:
        ap.error("write needs OUT")
    slots = {}
    for s in a.slots:
        i, _, path = s.partition("=")
        slots[int(i)] = open(path, "rb").read()
    open(a.out, "wb").write(put(data, slots))
    print("wrote %d badges to %s" % (len(slots), a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
