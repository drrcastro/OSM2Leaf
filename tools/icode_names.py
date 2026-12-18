#!/usr/bin/env python3
"""Rename the countries of one language in REFER001/ICODE001.DAT (EXP H155).

ICODE001 holds one area-name frame per menu language (the language codes 5 DE,
4 FR, 2 EN, 7 IT, 10 NL, 6 ES, 8 PT and 20 = local names on the EU 2011
card). Each frame starts with a chain of country rows, in the order of the
ISO table at 0x1000, followed by the rest of the tree (regions, towns).
A row is ``u16 size|nosub, u16 name_halfwords, u32 child_offset, u16 count,
u16 index`` plus the Latin-1 name, NUL padded to whole halfwords; child
offsets are halfwords from the start of the frame. The layout follows
osm2clarion ``tools/icode_io.py``.

This tool rewrites the names of the top chain only and keeps the chain's
total length. The names may then be longer or shorter one by one, and every
child offset stays valid. The slack goes into the padding of the last row.
That is how the Italian slot (used for the Polish UI) gets Polish country
names without touching any other language or any town name.

Subcommands:

  icode_names.py list ICODE.cmp ICODE.ind [--lang N]
  icode_names.py set ICODE.cmp ICODE.ind --lang 7 --names TSV -o PREFIX
      TSV rows ``iso<TAB>name`` (ISO 3166 numeric). Writes PREFIX.cmp and
      PREFIX.ind (zlib level 6 in 64 KiB blocks, like the card's own).
  icode_names.py --selftest

Put both files back with ``imgpatch.py --allow-resize`` (REFER001/ICODE001.DAT.cmp
and .ind). Stdlib only. Exit codes: 0 ok, 1 names do not fit, 2 usage/file error.
"""

from __future__ import annotations

import argparse
import struct
import sys
import zlib

ISO_TABLE = 0x1000
ENTRY = 462
NOSUB = 0x8000
BLK = 65536


def unwrap(cmp_: bytes, ind: bytes) -> bytes:
    n, _, blocks, _ = struct.unpack_from("<IIII", ind)
    offs = list(struct.unpack_from("<%dI" % blocks, ind, 16)) + [len(cmp_)]
    out = b"".join(zlib.decompress(cmp_[offs[i]:offs[i + 1]]) for i in range(blocks))
    if len(out) != n:
        raise ValueError("unpacked %d bytes, index says %d" % (len(out), n))
    return out


def wrap(data: bytes) -> tuple[bytes, bytes]:
    blocks = [zlib.compress(data[i:i + BLK], 6) for i in range(0, len(data), BLK)]
    offs, o = [], 0
    for b in blocks:
        offs.append(o)
        o += len(b)
    ind = struct.pack("<IIII", len(data), o, len(blocks), BLK)
    ind += b"".join(struct.pack("<I", x) for x in offs)
    return b"".join(blocks), ind


def frames(d: bytes) -> list[tuple[int, int]]:
    """[(language, byte offset)] of the area-name frames (volume table slot 13)."""
    a = struct.unpack_from(">I", d, 0x800 + 6 * 13)[0]
    p = (a >> 8) * 0x800 + (a & 0xFF) * 0x100
    out = []
    while True:
        nxt, sa, _t, _z, _f, _g, lang, kind = struct.unpack_from(">HIIIHHBB", d, p)
        if kind == 1:
            out.append((lang, (sa >> 8) * 0x800 + (sa & 0xFF) * 0x100))
        if nxt == 0xFFFF:
            return out
        p += 26


def countries(d: bytes) -> list[int]:
    n = struct.unpack_from(">HH", d, ISO_TABLE)[1]
    return [struct.unpack_from(">HH", d, ISO_TABLE + 4 + i * ENTRY)[1] for i in range(n)]


def top_rows(d: bytes, base: int) -> list[dict]:
    rows, off = [], base
    while True:
        size, nlen, roff, cnt, idx = struct.unpack_from(">HHIHH", d, off)
        if nlen == 0:
            return rows
        rows.append({"off": off, "nosub": size & NOSUB, "size": size & 0x7FFF,
                     "nlen": nlen, "roff": roff, "cnt": cnt, "idx": idx,
                     "name": d[off + 12:off + 12 + nlen * 2].rstrip(b"\0")})
        off += (size & 0x7FFF) * 2


def rename(d: bytes, lang: int, names: dict[int, str], encoding: str = "latin-1") -> bytes:
    """Return d with the top chain of `lang` renamed; same length, same row count."""
    base = dict(frames(d))[lang]
    rows = top_rows(d, base)
    isos = countries(d)
    if len(rows) != len(isos):
        raise ValueError("top chain has %d rows, ISO table %d" % (len(rows), len(isos)))
    room = sum(r["size"] * 2 for r in rows)
    enc = []
    for r, iso in zip(rows, isos):
        nm = names[iso].encode(encoding) if iso in names else r["name"]
        enc.append(nm + b"\0" * (len(nm) % 2))
    need = sum(12 + len(e) for e in enc)
    if need > room:
        raise ValueError("names need %d bytes, the chain has %d" % (need, room))
    enc[-1] += b"\0" * (room - need)  # slack: padding of the last row
    out = bytearray(d)
    p = base
    for r, nm in zip(rows, enc):
        hw = len(nm) // 2
        struct.pack_into(">HHIHH", out, p, (hw + 6) | r["nosub"], hw, r["roff"], r["cnt"], r["idx"])
        out[p + 12:p + 12 + len(nm)] = nm
        p += 12 + len(nm)
    assert p == base + room
    return bytes(out)


def read_tsv(path: str) -> dict[int, str]:
    out = {}
    for line in open(path, encoding="utf-8"):
        line = line.rstrip("\n")
        if line and not line.startswith("#"):
            iso, name = line.split("\t")
            out[int(iso)] = name
    return out


def _synthetic() -> bytes:
    d = bytearray(0x3000)
    struct.pack_into(">HH", d, ISO_TABLE, 0, 2)
    struct.pack_into(">HH", d, ISO_TABLE + 4, 231, 380)
    struct.pack_into(">HH", d, ISO_TABLE + 4 + ENTRY, 231, 616)
    struct.pack_into(">I", d, 0x800 + 6 * 13, 0x0400)  # table at 0x2000
    struct.pack_into(">HIIIHHBB", d, 0x2000, 0xFFFF, 0x0501, 0, 0, 0, 0, 7, 1)  # frame 0x2900
    p = 0x2900
    for nm, roff in ((b"ITALIA", 0x40), (b"POLONIA\0", 0x60)):
        struct.pack_into(">HHIHH", d, p, 6 + len(nm) // 2, len(nm) // 2, roff, 3, 0)
        d[p + 12:p + 12 + len(nm)] = nm
        p += 12 + len(nm)
    struct.pack_into(">HHII", d, p, 6, 0, 0xFFFFFFFF, 0)
    return bytes(d)


def selftest() -> int:
    d = _synthetic()
    assert frames(d) == [(7, 0x2900)], frames(d)
    out = rename(d, 7, {380: "WLOCHY", 616: "POLSKA"})
    assert len(out) == len(d)
    rows = top_rows(out, 0x2900)
    assert [r["name"] for r in rows] == [b"WLOCHY", b"POLSKA"], rows
    assert [r["roff"] for r in rows] == [0x40, 0x60]
    assert out[0x2900 + 18 + 20:] == d[0x2900 + 18 + 20:]  # terminator and the rest
    try:
        rename(d, 7, {380: "REPUBBLICA ITALIANA"})
    except ValueError:
        pass
    else:
        raise AssertionError("too long a name was accepted")
    c, i = wrap(out)
    assert unwrap(c, i) == out
    print("selftest OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--selftest", action="store_true", help="run the built-in test")
    sub = ap.add_subparsers(dest="cmd")
    a1 = sub.add_parser("list")
    a1.add_argument("cmp")
    a1.add_argument("ind")
    a1.add_argument("--lang", type=int)
    a2 = sub.add_parser("set")
    a2.add_argument("cmp")
    a2.add_argument("ind")
    a2.add_argument("--lang", type=int, required=True)
    a2.add_argument("--names", required=True)
    a2.add_argument("-o", "--out", required=True)
    a2.add_argument("--encoding", default="latin-1",
                    help="name encoding (latin-1 like the card; utf-8 for a test)")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.cmd:
        ap.print_usage()
        return 2
    try:
        d = unwrap(open(a.cmp, "rb").read(), open(a.ind, "rb").read())
    except (OSError, ValueError, struct.error, zlib.error) as e:
        print(e, file=sys.stderr)
        return 2
    if a.cmd == "list":
        isos = countries(d)
        for lang, base in frames(d):
            if a.lang is not None and lang != a.lang:
                continue
            names = [r["name"].decode("latin-1") for r in top_rows(d, base)]
            print("language %d at 0x%x:" % (lang, base))
            for iso, nm in zip(isos, names):
                print("  %3d %s" % (iso, nm))
        return 0
    try:
        out = rename(d, a.lang, read_tsv(a.names), a.encoding)
    except (ValueError, KeyError, UnicodeEncodeError) as e:
        print(e, file=sys.stderr)
        return 1
    c, i = wrap(out)
    open(a.out + ".cmp", "wb").write(c)
    open(a.out + ".ind", "wb").write(i)
    print("language %d renamed; %d bytes, packed %d" % (a.lang, len(out), len(c)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
