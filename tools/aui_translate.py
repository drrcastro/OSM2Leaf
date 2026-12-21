#!/usr/bin/env python3
"""Write our own UI texts into the string chunks of substance.skn (EXP H155, H160).

The player skin ``\\SystemSD2\\SkinChange\\001\\substance.skn`` of the EU
2011-2012 card holds the menu texts in 16 chunks (the first at file offset
0x754b4). Each chunk is an object record of the skin's object tree::

    u32 size (u24 size + u8 type 0), u32 0x802, u32 0, u32 2,
    u16 strings per language, u16 7 (languages), u32 8
    7 language blocks of exactly that many strings, in the order
    PT ES IT NL DE FR EN; one string is
    [u32 byte_length][UTF-16LE text][u16 NUL][zero pad to a multiple of 4]

The NUL is part of the frame: a text whose byte length is a multiple of 4 is
followed by 4 more zero bytes. (EXP H155 missed it and read those zeros as
empty texts; then a text one character longer, or a chunk written again
without the NUL, broke the UI, which looked like a hard length limit.)

The unit's language menu picks a block, so a translation lives in the slot
of a language nobody uses: Polish in place of Italian (``--slot it``).

``apply`` writes each chunk again in place: texts of any length, as long as a
chunk's texts fit its own size (the rest of the chunk is zero fill). Chunks
keep their size and offset: a skin whose records after the chunks have moved
does not load at all (H160 emulator run: no skin, shutdown, restart loop).
Free bytes per chunk after the Polish set: 92 to 1,496.

Subcommands:

  aui_translate.py apply SKN TSV -o OUT [--slot it]
      TSV rows ``chunk<TAB>string<TAB>text`` (``string`` counts within a
      language block, ``⏎`` stands for a newline); ``#`` lines are comments.
  aui_translate.py show SKN CHUNK STRING [N] [--slot it]
      print N strings of the slot from CHUNK/STRING
  aui_translate.py --selftest

Then put the skin on the card with ``skin_recolour.py CARD --from-skn OUT
... --write``. Stdlib only. Exit codes: 0 ok, 1 a row was refused, 2 usage
or file error.
"""

from __future__ import annotations

import argparse
import struct
import sys

START = 0x754B4  # first chunk header in the EU 2011 substance.skn
MAGIC = 0x802
NLANG = 7
SLOTS = {"pt": 0, "es": 1, "it": 2, "nl": 3, "de": 4, "fr": 5, "en": 6}
NL = "\u23ce"  # ⏎ stands for a newline in the TSV
SEC2, SEC3 = 0x04020002, 0x04020003


def _next(o: int, n: int) -> int:
    return (o + 4 + n + 2 + 3) & ~3


def parse(data: bytes, start: int = START) -> list[dict]:
    """Chunks: off, size, id, per (strings per language), langs = 7 lists."""
    chunks = []
    off = start
    while off + 24 <= len(data):
        size, magic = struct.unpack_from("<II", data, off)
        per, nlang = struct.unpack_from("<HH", data, off + 16)
        if magic != MAGIC or nlang != NLANG or size < 24:
            break
        p, texts = off + 24, []
        while p < off + size and len(texts) < per * NLANG:
            n = struct.unpack_from("<I", data, p)[0]
            texts.append(data[p + 4:p + 4 + n].decode("utf-16le"))
            p = _next(p, n)
        if p > off + size or any(data[p:off + size]) or len(texts) != per * NLANG:
            raise ValueError("chunk at 0x%x: %d strings, header says %d x %d"
                             % (off, len(texts), per, NLANG))
        chunks.append({"off": off, "size": size, "id": per, "per": per,
                       "head": data[off + 4:off + 24],
                       "langs": [texts[k * per:(k + 1) * per] for k in range(NLANG)]})
        off += size
    return chunks


def read_tsv(lines) -> list[tuple]:
    """Rows (chunk, string, text) or (chunk, string, text, slots).

    An optional fourth column names more language blocks the text goes to:
    `all`, or slot names joined by commas (`en,fr`).  The language menu's own
    label is such a text: every language block lists the names of all
    languages, so "Polski" has to replace "Italiano" in each of them."""
    rows = []
    for ln, line in enumerate(lines, 1):
        line = line.rstrip("\n")
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) not in (3, 4):
            raise ValueError("line %d: need chunk, string, text [, slots]" % ln)
        row = (int(parts[0]), int(parts[1]), parts[2].replace(NL, "\n"))
        if len(parts) == 4:
            names = sorted(SLOTS) if parts[3] == "all" else parts[3].split(",")
            bad = [n for n in names if n not in SLOTS]
            if bad:
                raise ValueError("line %d: no language block %s" % (ln, ", ".join(bad)))
            row += (tuple(SLOTS[n] for n in names),)
        rows.append(row)
    return rows


def _frame(text: str) -> bytes:
    e = text.encode("utf-16le")
    return struct.pack("<I", len(e)) + e + b"\0" * (_next(0, len(e)) - 4 - len(e))


def _chunk(head: bytes, langs) -> bytes:
    body = b"".join(_frame(t) for block in langs for t in block)
    return struct.pack("<I", 24 + len(body)) + head + body


def _marker(data: bytes, tag: int, frm: int) -> int:
    want = struct.pack("<I", tag)
    i = data.find(want, frm)
    while i >= 0 and i % 4:
        i = data.find(want, i + 1)
    return i


def apply(data: bytes, rows, start: int = START, slot: int = SLOTS["it"]):
    """(new bytes, refused rows, bytes left free per chunk). Every chunk keeps its size and
    place: the unit does not load a skin whose records after the chunks have moved (EXP
    H160), so a chunk's texts may grow only into what its other texts give up, and the rest
    of the chunk is zero fill after its last string."""
    chunks = parse(data, start)
    if not chunks:
        raise ValueError("no string chunks at 0x%x" % start)
    refused = []
    for c, i, text, *more in rows:
        if c >= len(chunks) or i >= chunks[c]["per"]:
            refused.append("%d/%d: no such string" % (c, i))
            continue
        for s in {slot, *(more[0] if more else ())}:
            chunks[c]["langs"][s][i] = text
    out, free = bytearray(data), []
    for k, c in enumerate(chunks):
        new = _chunk(c["head"], c["langs"])
        if len(new) > c["size"]:
            raise ValueError("chunk %d: its texts need %d bytes more than the chunk holds"
                             % (k, len(new) - c["size"]))
        free.append(c["size"] - len(new))
        new = struct.pack("<I", c["size"]) + new[4:] + bytes(c["size"] - len(new))
        out[c["off"]:c["off"] + c["size"]] = new
    return bytes(out), refused, free


def selftest() -> int:
    pre = b"\xaa" * 16
    langs = [["T%d" % k, "", "abcd"] for k in range(NLANG)]
    langs[2] = ["Impostazioni", "Menù", ""]
    head = struct.pack("<III", MAGIC, 0, 2) + struct.pack("<HHI", 3, NLANG, 8)
    langs2 = [["x%d" % k] for k in range(NLANG)]
    head2 = struct.pack("<III", MAGIC, 0, 2) + struct.pack("<HHI", 1, NLANG, 8)
    tail = b"\x11" * 8
    sec2 = struct.pack("<II", SEC2, 2) + b"\x01\x00\x02\x00"
    blob = pre + _chunk(head, langs) + _chunk(head2, langs2) + tail + sec2
    blob += b"\0" * (-len(blob) % 64 + 64) + struct.pack("<II", SEC3, 4) + b"IMGS"
    ch = parse(blob, len(pre))
    assert [c["per"] for c in ch] == [3, 1] and ch[0]["langs"][0][2] == "abcd"
    assert _frame("abcd") == b"\x08\0\0\0a\0b\0c\0d\0" + b"\0" * 4  # NUL needs 4 more
    assert _frame("abc") == b"\x06\0\0\0a\0b\0c\0\0\0"
    rows = read_tsv(["# test", "0\t0\tUst.", "0\t2\tKoniec",
                     "1\t0\tTak", "0\t9\tnope"])
    out, refused, free = apply(blob, rows, len(pre))
    assert len(out) == len(blob) and out.endswith(b"IMGS")
    ch2 = parse(out, len(pre))
    assert [c["off"] for c in ch2] == [c["off"] for c in ch] and [c["size"] for c in ch2] == [c["size"] for c in ch]
    assert ch2[0]["langs"][2] == ["Ust.", "Menù", "Koniec"]
    assert ch2[1]["langs"][2] == ["Tak"] and ch2[0]["langs"][6] == ch[0]["langs"][6]
    assert len(refused) == 1 and "no such string" in refused[0], refused
    assert free == [4, 0], free          # 16 bytes given up, 12 taken
    assert out[out.index(tail + sec2) - 4 - ch2[1]["size"]:out.index(tail + sec2) - ch2[1]["size"]] == bytes(4)
    assert read_tsv(["0\t1\ta" + NL + "b"]) == [(0, 1, "a\nb")]
    out_all, _, _ = apply(blob, read_tsv(["1\t0\tPL\tall"]), len(pre))
    assert all(b == ["PL"] for b in parse(out_all, len(pre))[1]["langs"])     # every block
    out_en, _, _ = apply(blob, read_tsv(["1\t0\tPL\ten"]), len(pre))
    l_en = parse(out_en, len(pre))[1]["langs"]
    assert l_en[SLOTS["en"]] == ["PL"] and l_en[SLOTS["it"]] == ["PL"] and l_en[SLOTS["de"]] == ["x%d" % SLOTS["de"]]
    try:
        read_tsv(["1\t0\tPL\tpl"])
        raise AssertionError("unknown block not refused")
    except ValueError as e:
        assert "no language block" in str(e)
    try:
        apply(blob, [(0, 0, "x" * 400)], len(pre))
        raise AssertionError("overflow not refused")
    except ValueError as e:
        assert "more than the chunk holds" in str(e)
    print("selftest OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if argv == ["--selftest"]:
        return selftest()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--selftest", action="store_true", help="run the built-in test")
    sub = ap.add_subparsers(dest="cmd")
    a1 = sub.add_parser("apply")
    a1.add_argument("skn")
    a1.add_argument("tsv")
    a1.add_argument("-o", "--out", required=True)
    a1.add_argument("--slot", default="it", choices=sorted(SLOTS))
    a2 = sub.add_parser("show")
    a2.add_argument("skn")
    a2.add_argument("chunk", type=int)
    a2.add_argument("string", type=int)
    a2.add_argument("n", type=int, nargs="?", default=1)
    a2.add_argument("--slot", default="it", choices=sorted(SLOTS))
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.cmd:
        ap.print_usage()
        return 2
    try:
        data = open(a.skn, "rb").read()
        chunks = parse(data)
    except (OSError, ValueError, struct.error) as e:
        print(e, file=sys.stderr)
        return 2
    if not chunks:
        print("no string chunks at 0x%x" % START, file=sys.stderr)
        return 2
    if a.cmd == "show":
        block = chunks[a.chunk]["langs"][SLOTS[a.slot]]
        for i in range(a.string, min(a.string + a.n, len(block))):
            print("%d\t%d\t%s" % (a.chunk, i, block[i].replace("\n", NL)))
        return 0
    try:
        rows = read_tsv(open(a.tsv, encoding="utf-8"))
        out, refused, free = apply(data, rows, slot=SLOTS[a.slot])
    except (OSError, ValueError) as e:
        print(e, file=sys.stderr)
        return 2
    for r in refused:
        print("refused", r, file=sys.stderr)
    open(a.out, "wb").write(out)
    print("%d rows, %d written, %d refused; bytes left free per chunk: %s"
          % (len(rows), len(rows) - len(refused), len(refused), " ".join(map(str, free))))
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main())
