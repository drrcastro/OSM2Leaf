#!/usr/bin/env python3
"""Let a USA unit create the EU radio screen control ``RDSCC.dll`` (M1.66).

Why
---
The COM registry of the head unit is not on the card: the hives
(``boot.hv``, ``default.hv``) are files of the unit's NK1. On a USA unit
(NK1 build QY7200ND) ``default.hv`` registers every control the EU skin
names except one: ``RDSCC.RDSCtrl`` (CLSID ``{A68F0E6A-...}``, type library
``{4A9A41D9-...}``). It registers the US radio control instead:
``RBDS_CC.RBDSCtl``, CLSID ``{63F5124A-...}``, ``InprocServer32 =
RBDS_CC.dll``, type library ``{5890776B-...}`` 1.0 in ``RBDS_CC.dll``.
So on a USA unit the AUI never creates the EU radio control: its window is
never registered with ``AvCCWrapper`` ("GetWndHandle() HWND NULL"), the
EU ``Audio.exe`` talks to nobody, and the radio pop-up, the status screen
and the map bar show defaults ("AM", no frequency). See
EXP-2026-12-21-M1.66-rdscc-registry.

What this tool changes
----------------------
The EU control takes over the registered identity of the US one, so the
unit's own registry entries load it:

* image A, both copies: the ROM module name ``RDSCC.dll`` -> ``RBDS_CC.dll``
  (the name string has 16 bytes of room), and inside the module the CLSID
  and the type library id, each twice (class map constant and the embedded
  type library), RDS -> RBDS; then ``SUM4``;
* the skin (``substance.skn`` on the card's TFAT area): the UTF-16 CLSID
  string in its object table, RDS -> RBDS (same length).

Nothing in the unit changes. On a Euro unit this card would lose its radio
control (that registry knows only the RDS identity): use it only for a USA
unit, together with ``audio_rds_launch.py patch``, and without
``audio_transplant.py`` (whose image A has no EU radio control to rename).

Usage::

    rdscc_as_rbds.py show CARD.img
    rdscc_as_rbds.py patch CARD.img          # in place; whole card image
    rdscc_as_rbds.py unpatch CARD.img
    rdscc_as_rbds.py --selftest

``show`` works on the first 100 MiB too; ``patch``/``unpatch`` need the whole
image (the skin lies near its end). No vendor bytes are committed: the tool
finds the module through the ROM TOC and changes only the bytes it expects.
"""
from __future__ import annotations

import argparse
import os
import struct
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cerom  # noqa: E402
from audio_rds_launch import COPIES, HDR, NKOK_SUM4, READ, sum4, u32  # noqa: E402

RDS_NAME, RBDS_NAME = b"RDSCC.dll\0\0\0", b"RBDS_CC.dll\0"
CLSID = ("A68F0E6A-CF7B-4B83-ABA6-B3F3352BA56C", "63F5124A-1DAF-4ED3-AA67-A6AAE3E1D0DA")
LIBID = ("4A9A41D9-6FB7-48B6-B5E7-3C3F1ED26869", "5890776B-8872-4392-BD0A-181D780BFE17")
SKIN_FROM = 0x1C8000000          # TFAT area of the 8 GB 2011 cards (skin at 0x1C8400400 +)
CHUNK = 64 << 20


def guid(text):
    return uuid.UUID(text).bytes_le


def skin_str(text):
    return ("{%s}" % text).encode("utf-16-le")


def module_spots(data, base):
    """(name_off, [guid offsets], state) of the radio control in one copy."""
    rom = cerom.CERom(data, base + HDR)
    found = [m for m in rom.modules() if m["name"] in ("RDSCC.dll", "RBDS_CC.dll")]
    if len(found) != 1:
        raise SystemExit("rdscc_as_rbds: copy 0x%x: expected one RDSCC.dll/RBDS_CC.dll module, got %s"
                         % (base, [m["name"] for m in found]))
    mod = found[0]
    toc = rom.hdr_off + cerom.ROMHDR_SIZE + 32 * mod["index"]
    name_off = rom.va2file(struct.unpack_from("<I", data, toc + 16)[0])
    spots = []
    for sec in rom.o32(mod):
        if sec["flags"] & 0x2000:                       # compressed section: not searched
            continue
        start = rom.va2file(sec["dataptr"])
        blob = bytes(data[start:start + sec["psize"]])
        for pair in (CLSID, LIBID):
            for text in pair:
                i = blob.find(guid(text))
                while i >= 0:
                    spots.append((start + i, pair))
                    i = blob.find(guid(text), i + 1)
    return name_off, sorted(spots), mod["name"]


def copy_state(data, base):
    name_off, spots, name = module_spots(data, base)
    if len(spots) != 4:
        raise SystemExit("rdscc_as_rbds: copy 0x%x: expected 4 GUIDs in the module, found %d"
                         % (base, len(spots)))
    old = sum(bytes(data[o:o + 16]) == guid(p[0]) for o, p in spots)
    new = sum(bytes(data[o:o + 16]) == guid(p[1]) for o, p in spots)
    nm = bytes(data[name_off:name_off + 12])
    if name == "RDSCC.dll" and nm == RDS_NAME and old == 4:
        return "clean", name_off, spots
    if name == "RBDS_CC.dll" and nm == RBDS_NAME and new == 4:
        return "patched", name_off, spots
    return "mixed (name %s, %d RDS / %d RBDS GUIDs)" % (name, old, new), name_off, spots


def skin_hits(fh, size):
    """Offsets of either CLSID string in the TFAT area; [] for a head-only image."""
    hits = []
    pats = [(skin_str(CLSID[0]), "clean"), (skin_str(CLSID[1]), "patched")]
    pos = SKIN_FROM
    while pos < size:
        fh.seek(pos)
        blob = fh.read(CHUNK + 80)
        for pat, st in pats:
            i = blob.find(pat)
            while i >= 0:
                if i < CHUNK:
                    hits.append((pos + i, st))
                i = blob.find(pat, i + 1)
        pos += CHUNK
    return sorted(set(hits))


def cmd_show(path):
    with open(path, "rb") as fh:
        data = fh.read(READ)
        fh.seek(0, 2)
        size = fh.tell()
        for base in COPIES:
            st, name_off, _ = copy_state(data, base)
            print("copy 0x%07x: %s; name at file 0x%x; SUM4 stored 0x%08x computed 0x%08x"
                  % (base, st, name_off, u32(data, base + NKOK_SUM4), sum4(data, base)))
        if size <= SKIN_FROM:
            print("skin: not in this file (head only)")
        else:
            for off, st in skin_hits(fh, size) or [(None, "no CLSID string found")]:
                print("skin: %s%s" % (st, "" if off is None else " at 0x%x" % off))
    return 0


def plan(data, want):
    writes = []
    buf = bytearray(data)
    for base in COPIES:
        st, name_off, spots = copy_state(buf, base)
        if st not in ("clean", "patched"):
            raise SystemExit("rdscc_as_rbds: copy 0x%x is %s; refusing" % (base, st))
        if (st == "patched") == want:
            continue
        name = RBDS_NAME if want else RDS_NAME
        buf[name_off:name_off + 12] = name
        writes.append((name_off, name))
        for off, pair in spots:
            g = guid(pair[1] if want else pair[0])
            buf[off:off + 16] = g
            writes.append((off, g))
        s = struct.pack("<I", sum4(buf, base))
        buf[base + NKOK_SUM4:base + NKOK_SUM4 + 4] = s
        writes.append((base + NKOK_SUM4, s))
    return writes


def cmd_edit(path, want):
    with open(path, "r+b") as fh:
        data = fh.read(READ)
        fh.seek(0, 2)
        size = fh.tell()
        if size <= SKIN_FROM:
            raise SystemExit("rdscc_as_rbds: %s holds no skin (head only); give the whole card image" % path)
        hits = skin_hits(fh, size)
        if not hits:
            raise SystemExit("rdscc_as_rbds: no radio CLSID string in the skin area; refusing")
        writes = plan(data, want)
        target = skin_str(CLSID[1] if want else CLSID[0])
        for off, st in hits:
            if (st == "patched") != want:
                writes.append((off, target))
        for off, blob in writes:
            fh.seek(off)
            fh.write(blob)
    with open(path, "rb") as fh:
        check = fh.read(READ)
        for base in COPIES:
            st, _, _ = copy_state(check, base)
            if st != ("patched" if want else "clean") or u32(check, base + NKOK_SUM4) != sum4(check, base):
                raise SystemExit("rdscc_as_rbds: verify failed at copy 0x%x (%s)" % (base, st))
            print("copy 0x%07x: %s; SUM4 0x%08x" % (base, st, u32(check, base + NKOK_SUM4)))
        bad = [o for o, st in skin_hits(fh, size) if (st == "patched") != want]
        if bad:
            raise SystemExit("rdscc_as_rbds: verify failed in the skin at %s" % [hex(o) for o in bad])
    print("verify: ok (%d write(s))" % len(writes))
    return 0


def selftest():
    import tempfile
    ok = 0
    assert len(RDS_NAME) == len(RBDS_NAME) == 12
    assert len(skin_str(CLSID[0])) == len(skin_str(CLSID[1])) == 76
    ok += 1
    assert guid(CLSID[0])[:4] == bytes.fromhex("6a0e8fa6") and guid(LIBID[1])[:4] == bytes.fromhex("6b779058")
    ok += 1
    with tempfile.TemporaryFile() as fh:             # skin search across a chunk border
        fh.truncate(SKIN_FROM + CHUNK + 4096)
        fh.seek(SKIN_FROM + CHUNK - 20)
        fh.write(skin_str(CLSID[0]))
        fh.seek(SKIN_FROM + 100)
        fh.write(skin_str(CLSID[1]))
        hits = skin_hits(fh, SKIN_FROM + CHUNK + 4096)
        assert hits == [(SKIN_FROM + 100, "patched"), (SKIN_FROM + CHUNK - 20, "clean")], hits
    ok += 1
    print("rdscc_as_rbds selftest: %d/3 ok" % ok)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--selftest", action="store_true")
    sub = p.add_subparsers(dest="cmd")
    for name in ("show", "patch", "unpatch"):
        sub.add_parser(name).add_argument("card")
    a = p.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.cmd == "show":
        return cmd_show(a.card)
    if a.cmd in ("patch", "unpatch"):
        return cmd_edit(a.card, a.cmd == "patch")
    p.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
