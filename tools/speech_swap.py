#!/usr/bin/env python3
"""Put one guidance-voice language in the slot of another (EXP H155).

Speech.exe picks its archives from the unit's language setting:
``\\SystemSD\\SPEECH\\<ll>\\GID\\S<ll>00000.GID``, ``TTS\\T<ll>00000.TTS`` and
``VR\\V<ll>00000.AGM`` (the EU 2011 card has BE DU FR GE IT PT SP). Each
archive starts with a table of member names (``TBE00100.BIN``,
``RBEA0001.ACM`` ...) where the second and third letters are the language
code. Copying the BE (English) archives under the IT names and renaming the
members ``?BE*`` -> ``?IT*`` lets the Italian setting speak English, so the
Italian UI slot can carry another language (Polish) while guidance is in
English.

This tool only renames bytes in host files that you extracted from your own
card; it carries no voice data. Put the results back with ``imgpatch.py``::

  speech_swap.py rename TBE00000.TTS --src BE --dst IT -o TIT00000.TTS
  imgpatch.py --image CARD --file SPEECH/IT/TTS/TIT00000.TTS \\
      --from TIT00000.TTS --allow-resize

Subcommands:
  rename FILE --src LL --dst LL -o OUT   rename the table of members
  names FILE                             list the member names
  --selftest                             synthetic archive round trip

Stdlib only. Exit codes: 0 ok, 1 nothing renamed, 2 usage/file error.
"""

from __future__ import annotations

import argparse
import re
import sys

HEAD = 8192  # the member table sits in the first 4 KB; read a little more
NAME = re.compile(rb"[A-Z][A-Z]{2}[A-Z0-9_]{1,5}\.[A-Z0-9]{3}")


def names(data: bytes) -> list[tuple[int, bytes]]:
    return [(m.start(), m.group()) for m in NAME.finditer(data[:HEAD])]


def rename(data: bytes, src: str, dst: str) -> tuple[bytes, int]:
    s, d = src.encode(), dst.encode()
    if len(s) != 2 or len(d) != 2:
        raise ValueError("language codes are two letters")
    out = bytearray(data)
    n = 0
    for off, name in names(data):
        if name[1:3] == s:
            out[off + 1:off + 3] = d
            n += 1
    return bytes(out), n


def selftest() -> int:
    toc = b"\0" * 0x21
    for nm in (b"TBE00100.BIN", b"TBE00400.WAV", b"SYSTEM.DEF", b"RBEA0001.ACM"):
        toc += nm + b"\0" * (0x18 - len(nm))
    data = toc + b"BEBEBE payload stays"
    out, n = rename(data, "BE", "IT")
    assert n == 3, n
    got = [nm for _, nm in names(out)]
    assert got == [b"TIT00100.BIN", b"TIT00400.WAV", b"SYSTEM.DEF", b"RITA0001.ACM"], got
    assert out.endswith(b"BEBEBE payload stays")
    assert b"SYSTEM.DEF" in out
    back, n2 = rename(out, "IT", "BE")
    assert back == data and n2 == 3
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
    r = sub.add_parser("rename")
    r.add_argument("file")
    r.add_argument("--src", required=True)
    r.add_argument("--dst", required=True)
    r.add_argument("-o", "--out", required=True)
    n = sub.add_parser("names")
    n.add_argument("file")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.cmd:
        ap.print_usage()
        return 2
    try:
        data = open(a.file, "rb").read()
    except OSError as e:
        print(e, file=sys.stderr)
        return 2
    if a.cmd == "names":
        for off, nm in names(data):
            print("0x%04x %s" % (off, nm.decode()))
        return 0
    out, cnt = rename(data, a.src.upper(), a.dst.upper())
    open(a.out, "wb").write(out)
    print("renamed %d member names %s -> %s" % (cnt, a.src.upper(), a.dst.upper()))
    return 0 if cnt else 1


if __name__ == "__main__":
    sys.exit(main())
