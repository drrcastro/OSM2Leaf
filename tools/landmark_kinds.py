#!/usr/bin/env python3
"""Let the QY7 map draw petrol-station icons (codes 400-499) always (EXP H159).

Why
---
Navi.exe (EU 2011, image A) fn ``0x4c19e0`` fills a byte table ``show[code]`` of 0xe75
entries that decides which facility icons (BICON001 codes) the map draws. Each block reads
one setting and, when it is ON (value 2), sets a code range to 1:

    setting 0: 400-499 (petrol stations; this setting has no row on the Leaf's
               Landmark Icons screen, so it is never ON and fuel icons never draw)
    setting 1: 2324 and 900-1099 (restaurants)      Landmark Icons > Restaurant
    setting 6: 2204 and 3500-3699 (hotels)          Landmark Icons > Hotel
    setting 7: 2000-2099 (hospitals)                Landmark Icons > Hospital
    setting 8: 3272 (rest area)                     Landmark Icons > Service Area

Any code outside these ranges, or above 0xe74, is never drawn.

What this tool changes
----------------------
The two conditional branches of the setting-0 block (``bf/s`` after the read, ``bf`` after
``cmp/eq #2``) become ``nop``, so 400-499 is always ON. Four bytes in each copy of image A
(NB00 at 0x200000, NB01 at 0x2000000), then each copy's SUM4 (as ``audio_tnr_patch.py``).
The block is found by a 14-byte code signature that must occur exactly once per copy.
Chain badges for shops and parcel lockers can then use free codes of 400-499 (the factory
fuel brands keep theirs) and show on the map without any Landmark Icons switch.

Usage::

    landmark_kinds.py show CARD.img
    landmark_kinds.py patch CARD.img --in-place          # fuel range always on
    landmark_kinds.py patch CARD.img --in-place --undo
    landmark_kinds.py --selftest

Stdlib only; no vendor bytes are committed (the signature is 7 SH-4 instructions).
"""
from __future__ import annotations

import argparse
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audio_tnr_patch import COPIES, NKOK_HEADER, NKOK_LEN, NKOK_SUM4, READ, check_header, sum4, u32  # noqa: E402

# tst r0,r0 / bf/s +0x20 / mov #1,r11 / mov.l @(20,r15),r0 / cmp/eq #2,r0 / bf +0x18 / mov #100,r3
FACTORY = bytes.fromhex("0820108f01ebf55002880c8b64e3")
NOP = b"\x09\x00"
PATCHED = FACTORY[:2] + NOP + FACTORY[4:10] + NOP + FACTORY[12:]


def sites(data, base):
    """[(offset, 'factory'|'patched')] of the setting-0 block inside one copy."""
    start, end = base + NKOK_HEADER, base + NKOK_HEADER + u32(data, base + NKOK_LEN)
    out = []
    for state, pat in (("factory", FACTORY), ("patched", PATCHED)):
        i = data.find(pat, start, end)
        while i >= 0:
            out.append((i, state))
            i = data.find(pat, i + 1, end)
    return sorted(out)


def apply(data: bytearray, undo=False):
    rows = []
    for base in COPIES:
        check_header(data, base)
        s = sites(data, base)
        if len(s) != 1:
            raise SystemExit("landmark_kinds: copy 0x%x has %d setting-0 blocks; refusing" % (base, len(s)))
        off, state = s[0]
        data[off:off + len(FACTORY)] = FACTORY if undo else PATCHED
        new = sum4(data, base)
        struct.pack_into("<I", data, base + NKOK_SUM4, new)
        rows.append((base, off, state, new))
    return rows


def cmd_show(path):
    with open(path, "rb") as fh:
        data = fh.read(READ)
    ok = True
    for base in COPIES:
        name = check_header(data, base)
        stored, computed = u32(data, base + NKOK_SUM4), sum4(data, base)
        s = sites(data, base)
        ok &= stored == computed and len(s) == 1
        print("copy 0x%07x %s: SUM4 %s; setting-0 block %s" % (
            base, name, "ok" if stored == computed else "MISMATCH",
            ", ".join("%s at 0x%x" % (st, o) for o, st in s) or "not found"))
    return 0 if ok else 1


def cmd_patch(path, undo, in_place, out):
    if not in_place and not out:
        raise SystemExit("landmark_kinds: give --in-place or -o OUT")
    with open(path, "rb") as fh:
        data = bytearray(fh.read(READ))
    rows = apply(data, undo)
    target = path if in_place else out
    if not in_place:
        import shutil
        shutil.copyfile(path, out)
    with open(target, "r+b") as fh:
        for base, off, state, new in rows:
            fh.seek(off)
            fh.write(bytes(data[off:off + len(FACTORY)]))
            fh.seek(base + NKOK_SUM4)
            fh.write(struct.pack("<I", new))
            print("copy 0x%07x: block at 0x%x %s -> %s; SUM4 -> 0x%08x"
                  % (base, off, state, "factory" if undo else "patched", new))
    with open(target, "rb") as fh:
        check = fh.read(READ)
    for base in COPIES:
        if u32(check, base + NKOK_SUM4) != sum4(check, base):
            raise SystemExit("landmark_kinds: verify failed at 0x%x" % base)
    print("verify: ok")
    return 0


def selftest():
    data = bytearray(READ)
    for base in COPIES:
        struct.pack_into("<I", data, base + NKOK_LEN, 0x1000)
        data[base + 0x16:base + 0x16 + 12] = b"X210ECNI.158"
        data[base + 0x30:base + 0x34] = b"SUM4"
        data[base + 0x500:base + 0x500 + len(FACTORY)] = FACTORY
        struct.pack_into("<I", data, base + NKOK_SUM4, sum4(data, base))
    before = bytes(data)
    rows = apply(data)
    assert [(b, o, st) for b, o, st, _ in rows] == [(0x200000, 0x200500, "factory"), (0x2000000, 0x2000500, "factory")]
    for base in COPIES:
        blk = bytes(data[base + 0x500:base + 0x500 + len(FACTORY)])
        assert blk[2:4] == NOP and blk[10:12] == NOP and blk[4:10] == FACTORY[4:10]
        assert u32(data, base + NKOK_SUM4) == sum4(data, base)
    assert [st for _b, _o, st, _ in apply(data)] == ["patched", "patched"]    # again: no change
    apply(data, undo=True)
    assert bytes(data) == before
    data[0x200700:0x200700 + len(FACTORY)] = FACTORY                         # two blocks: refuse
    try:
        apply(data)
    except SystemExit as exc:
        assert "refusing" in str(exc)
    else:
        raise AssertionError("two blocks must refuse")
    print("landmark_kinds selftest OK")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--selftest", action="store_true", help="run the built-in test")
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("show")
    s.add_argument("card")
    q = sub.add_parser("patch")
    q.add_argument("card")
    q.add_argument("--undo", action="store_true", help="put the factory branches back")
    q.add_argument("--in-place", action="store_true")
    q.add_argument("-o", "--out")
    a = p.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.cmd == "show":
        return cmd_show(a.card)
    if a.cmd == "patch":
        return cmd_patch(a.card, a.undo, a.in_place, a.out)
    p.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
