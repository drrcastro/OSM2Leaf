#!/usr/bin/env python3
"""Write our own UI texts into the string chunks of substance.skn (EXP H155).

The player skin ``\\SystemSD2\\SkinChange\\001\\substance.skn`` of the EU
2011-2012 card holds the menu texts in 16 chunks (the first at file offset
0x754b4). Each chunk is::

    u32 size, u32 0x802, u32 0, u32 2, u16 id, u16 7 (languages), u32 8
    frames: [u32 byte_length][UTF-16LE text][NUL pad to 4]

and carries seven language blocks in the order PT ES IT NL DE FR EN (the
blocks do not have the same frame count). The unit's language menu picks a
block, so a translation can live in the slot of a language nobody uses:
Polish in place of Italian.

Rules measured in the emulator (EXP H155):

* a frame keeps its byte length: a new text is padded with spaces to the
  old number of characters. A text one UTF-16 unit longer, even when the
  4-byte padding had room for it, sends the UI into a restart loop;
  re-serialising a chunk with longer texts (chunk size kept) leaves the
  screen black at the consent screen. So the length limit is hard.
* the font draws the Polish letters (at least the menus with ą ę ł ó ś ż).

Subcommands:

  aui_translate.py apply SKN TSV -o OUT
      TSV rows ``chunk<TAB>frame<TAB>text`` (``\\n`` written as ``⏎``);
      lines starting with ``#`` are comments. Refuses a text longer than
      the frame it replaces.
  aui_translate.py show SKN CHUNK FRAME [N]
      print N frames from CHUNK/FRAME (to find what to translate)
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
NL = "\u23ce"  # ⏎ stands for a newline in the TSV


def parse(data: bytes, start: int = START) -> list[dict]:
    """Chunks as dicts: off, size, frames = [(offset_of_len_word, text)]."""
    chunks = []
    off = start
    while off + 24 <= len(data):
        size, magic = struct.unpack_from("<II", data, off)
        cid, nlang = struct.unpack_from("<HH", data, off + 16)
        if magic != MAGIC or nlang != 7 or size < 24:
            break
        p = off + 24
        frames = []
        while p < off + size:
            n = struct.unpack_from("<I", data, p)[0]
            frames.append((p, data[p + 4:p + 4 + n].decode("utf-16le")))
            p += 4 + n + ((-n) % 4)
        if p != off + size:
            raise ValueError("chunk at 0x%x does not end on a frame" % off)
        chunks.append({"off": off, "size": size, "id": cid, "frames": frames})
        off += size
    return chunks


def read_tsv(lines) -> list[tuple[int, int, str]]:
    rows = []
    for ln, line in enumerate(lines, 1):
        line = line.rstrip("\n")
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 3:
            raise ValueError("line %d: need chunk, frame, text" % ln)
        rows.append((int(parts[0]), int(parts[1]), parts[2].replace(NL, "\n")))
    return rows


def apply(data: bytes, rows, start: int = START) -> tuple[bytes, list[str]]:
    chunks = parse(data, start)
    out = bytearray(data)
    refused = []
    for c, i, text in rows:
        if c >= len(chunks) or i >= len(chunks[c]["frames"]):
            refused.append("%d/%d: no such frame" % (c, i))
            continue
        pos, old = chunks[c]["frames"][i]
        if len(text) > len(old):
            refused.append("%d/%d: %d chars for a %d-char frame: %r"
                           % (c, i, len(text), len(old), text))
            continue
        new = (text + " " * (len(old) - len(text))).encode("utf-16le")
        if len(new) != 2 * len(old) or len(old.encode("utf-16le")) != len(new):
            refused.append("%d/%d: not a plain UTF-16 frame" % (c, i))
            continue
        out[pos + 4:pos + 4 + len(new)] = new
    return bytes(out), refused


def _frame(text: str) -> bytes:
    e = text.encode("utf-16le")
    return struct.pack("<I", len(e)) + e + b"\0" * ((-len(e)) % 4)


def _chunk(cid: int, texts) -> bytes:
    body = b"".join(_frame(t) for t in texts)
    return struct.pack("<IIIIHHI", 24 + len(body), MAGIC, 0, 2, cid, 7, 8) + body


def selftest() -> int:
    pre = b"\xaa" * 16
    blob = pre + _chunk(0x96, ["", "", "Impostazioni", "Menù", "OFF"]) \
        + _chunk(0x97, ["Destinazione", "Sì"]) + b"\0" * 8
    ch = parse(blob, len(pre))
    assert [len(c["frames"]) for c in ch] == [5, 2]
    rows = read_tsv(["# test", "0\t2\tUstawienia", "1\t0\tCel" + NL + "x",
                     "1\t1\tTak", "0\t9\tnope"])
    out, refused = apply(blob, rows, len(pre))
    assert len(out) == len(blob)
    ch2 = parse(out, len(pre))
    assert ch2[0]["frames"][2][1] == "Ustawienia  "
    assert ch2[1]["frames"][0][1] == "Cel\nx       "
    assert ch2[1]["frames"][1][1] == "Sì"  # "Tak" is one char too long
    assert len(refused) == 2 and "no such frame" in refused[1], refused
    assert [f[0] for f in ch2[0]["frames"]] == [f[0] for f in ch[0]["frames"]]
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
    a2 = sub.add_parser("show")
    a2.add_argument("skn")
    a2.add_argument("chunk", type=int)
    a2.add_argument("frame", type=int)
    a2.add_argument("n", type=int, nargs="?", default=1)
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
        fr = chunks[a.chunk]["frames"]
        for i in range(a.frame, min(a.frame + a.n, len(fr))):
            print("%d\t%d\t%s" % (a.chunk, i, fr[i][1].replace("\n", NL)))
        return 0
    try:
        rows = read_tsv(open(a.tsv, encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(e, file=sys.stderr)
        return 2
    out, refused = apply(data, rows)
    for r in refused:
        print("refused", r, file=sys.stderr)
    open(a.out, "wb").write(out)
    print("%d rows, %d written, %d refused" % (len(rows), len(rows) - len(refused), len(refused)))
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main())
