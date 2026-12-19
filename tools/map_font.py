#!/usr/bin/env python3
"""Polish capitals on the map labels: copy glyphs into Latin-1 slots of the map font (EXP H158).

The map labels and the street-name bar are drawn with the DynaComware outline font
``dig_pfont_ucs_iso88591_hei_wx``, an ``FDL Font`` file inside CE ROM image A on the card
(stored twice, NB00 at 0x200000 and NB01 at 0x2000000; ``tools/rom_png.py``).

Layout found on the EU 2011 card (QSD-309-101):

* ``FDL Font`` magic, then a 0xC8-byte header; at +0xC8 an index of 12,258 little-endian
  u32 entries.  Entry ``i`` belongs to code point ``i + 0x20``; its value is
  ``end offset << 8 | kind``: the glyph of code point ``c`` runs from the end offset of
  ``c - 1`` to its own (the space ends at 6).  A code point the font lacks repeats the
  previous end (no bytes) with kind 0.  The glyph data starts right after the index.
* kind 1 (Latin-1 range) and kind 3 (Latin Extended-A, 0x100-0x17F).  A kind-3 glyph has 4
  more header bytes after its first byte (a signed and an unsigned 16-bit word).
* The font carries Latin Extended-A, so all nine Polish capitals are there, but a QY7
  tile spells its labels in Latin-1 bytes and the unit draws byte ``0xA3`` as the pound sign.

What the emulator showed (leaf-hu-emulator): an L-stroke program written into the room this
reading gives the letter R was drawn for every S, so the end-offset reading above is the one
the unit uses.  ``write`` copies each Polish capital, its 4 extra kind-3 header bytes left
out, into the room of a Latin-1 symbol that map names never use, and marks the entry kind 1.
No offset moves; the rest of a room is zeroed; both ROM copies and both SUM4 words are
written.

Slots (``SLOTS``; osm2clarion ``[build] map_letters = "pl"`` writes the same bytes):

    0xA3 Ł   0xA4 Ą   0xA2 Ć   0xBC Ś   0xA9 Ę   0xA5 Ń   0xB1 Ź   0xB0 Ż   (Ó is Latin-1 0xD3)

Usage:
  map_font.py CARD.img show
  map_font.py CARD.img write [--write]      # dry run without --write
  map_font.py --selftest

Stdlib only.  Only the card's own glyphs are moved; nothing of the font is committed.
"""
import argparse
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rom_png as RP  # noqa: E402

MAGIC = b"FDL Font"
INDEX_AT = 0xC8
ENTRIES = 12258
FIRST = 0x20
SLOTS = {0xA3: 0x141, 0xA4: 0x104, 0xA2: 0x106, 0xBC: 0x15A, 0xA9: 0x118,
         0xA5: 0x143, 0xB1: 0x179, 0xB0: 0x17B}


def find_font(data, base):
    """Offset (in the card) of the map font of the ROM copy at base, or None."""
    n = struct.unpack_from("<I", data, base + RP.NKOK_LEN)[0]
    lo, hi = base + 0x200, base + 0x200 + n
    p = data.find(MAGIC, lo, hi)
    while p >= 0:
        idx = p + INDEX_AT
        if idx + ENTRIES * 4 <= hi:
            first = struct.unpack_from("<I", data, idx)[0]
            a = struct.unpack_from("<I", data, idx + (0x41 - FIRST) * 4)[0]
            if first & 0xFF == 1 and a & 0xFF == 1 and 0 < (first >> 8) < (a >> 8):
                return p
        p = data.find(MAGIC, p + 1, hi)
    return None


class Font:
    def __init__(self, data, at):
        self.data, self.at = data, at
        self.index = at + INDEX_AT
        self.glyphs = self.index + ENTRIES * 4

    def entry(self, cp):
        return struct.unpack_from("<I", self.data, self.index + (cp - FIRST) * 4)[0]

    def room(self, cp):
        """(offset, bytes) of code point cp's glyph: from the previous entry's end to its own."""
        start = self.entry(cp - 1) >> 8 if cp > FIRST else 0
        return start, (self.entry(cp) >> 8) - start

    def program(self, cp):
        off, n = self.room(cp)
        return bytes(self.data[self.glyphs + off:self.glyphs + off + n]), self.entry(cp) & 0xFF


def as_kind1(prog, kind):
    """A glyph program in the kind-1 form: a kind-3 one loses its 4 extra header bytes."""
    if kind == 3:
        return prog[:1] + prog[5:]
    if kind == 1:
        return prog
    raise ValueError("glyph kind %d" % kind)


def plan(font):
    """[(slot, source, bytes, room)] or raise when a glyph does not fit."""
    out = []
    for slot, src in sorted(SLOTS.items()):
        prog, kind = font.program(src)
        if kind not in (1, 3) or not prog:
            raise SystemExit("map_font: U+%04X is not in the font (kind %d)" % (src, kind))
        if kind == 1 and font.entry(slot) == font.entry(src):
            new = prog                      # already written: the slot holds it
        else:
            new = as_kind1(prog, kind)
        off, room = font.room(slot)
        if len(new) > room:
            raise SystemExit("map_font: U+%04X needs %d bytes, slot 0x%02X has %d" % (src, len(new), slot, room))
        out.append((slot, src, new, room))
    return out


def write(data, fonts):
    for f in fonts:
        for slot, src, new, room in plan(f):
            off, _ = f.room(slot)
            a = f.glyphs + off
            data[a:a + room] = new + bytes(room - len(new))
            struct.pack_into("<I", data, f.index + (slot - FIRST) * 4, (off + room) << 8 | 1)
    for b in RP.COPIES:
        struct.pack_into("<I", data, b + RP.NKOK_SUM4, RP.sum4(data, b))


def fonts_of(data):
    out = []
    for b in RP.COPIES:
        at = find_font(data, b)
        if at is None:
            raise SystemExit("map_font: no map font in the ROM copy at 0x%x" % b)
        out.append(Font(data, at))
    return out


def selftest():
    # a fake card: two NKOK copies, each with a tiny font of 0x20..0x17F
    size = RP.COPIES[1] + 0x40000
    data = bytearray(size)
    body = bytearray()
    entries = []
    for cp in range(FIRST, FIRST + ENTRIES):
        if cp == FIRST or 0x41 <= cp <= 0x5A or cp in SLOTS:
            body += bytes([1, 0x10, 0x00]) + bytes([cp & 0xFF]) * 16          # room 19
            entries.append(len(body) << 8 | 1)
        elif cp in SLOTS.values():
            body += bytes([2, 0xB8, 0xFF, 0xD6, 0x03, 0x0C, 0x00]) + bytes([cp & 0xFF]) * 12   # 19 -> 15
            entries.append(len(body) << 8 | 3)
        else:
            entries.append(len(body) << 8 | 0)
    body += bytes([0xEE]) * 8
    font = MAGIC + bytes(INDEX_AT - len(MAGIC)) + struct.pack("<%dI" % ENTRIES, *entries) + body
    for b in RP.COPIES:
        data[b + 0x200:b + 0x200 + len(font)] = font
        struct.pack_into("<I", data, b + RP.NKOK_LEN, (len(font) + 3) // 4 * 4)
        data[b + RP.NKOK_TAG:b + RP.NKOK_TAG + 4] = b"SUM4"
        struct.pack_into("<I", data, b + RP.NKOK_SUM4, RP.sum4(data, b))
    fonts = fonts_of(data)
    assert [f.at for f in fonts] == [b + 0x200 for b in RP.COPIES]
    write(data, fonts)
    for f in fonts:
        prog, kind = f.program(0xA3)
        assert kind == 1 and prog[:1] == b"\x02" and prog[1:3] == b"\x0c\x00", prog
        assert prog.rstrip(b"\0")[-1] == 0x41, prog            # Ł's bytes (0x141 & 0xff)
        assert f.program(0x41)[0][3] == 0x41                    # other glyphs untouched
    for b in RP.COPIES:
        assert RP.sum4(data, b) == struct.unpack_from("<I", data, b + RP.NKOK_SUM4)[0]
    before = bytes(data)
    write(data, fonts_of(data))                                  # a second run changes nothing
    assert bytes(data) == before
    print("map_font selftest OK")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("image", nargs="?")
    ap.add_argument("cmd", nargs="?", choices=("show", "write"))
    ap.add_argument("--write", action="store_true", help="write the card (else a dry run)")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.image or not a.cmd:
        ap.error("CARD and a command are needed")
    data = RP.load(a.image)
    RP.check_copies(data)
    fonts = fonts_of(data)
    f = fonts[0]
    for slot, src, new, room in plan(f):
        print("0x%02X <- U+%04X %s  %3d of %3d bytes%s" % (slot, src, chr(src), len(new), room,
              "  (in place)" if f.entry(slot) & 0xFF == 1 and f.program(slot)[0][:len(new)] == new else ""))
    if a.cmd == "write":
        write(data, fonts)
        if a.write:
            with open(a.image, "r+b") as fh:
                fh.write(data)
            print("written: both ROM copies, SUM4 fixed")
        else:
            print("dry run: add --write")


if __name__ == "__main__":
    main()
