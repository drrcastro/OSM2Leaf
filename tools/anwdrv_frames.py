#!/usr/bin/env python3
"""Micom frames that each tuner IOCTL of NK1 ``anwdrv.dll`` sends (M1.65).

Runs the IOCTL dispatcher (vtable +0x300) of the tuner classes ``CRadio``
(TNR1:), ``CRds`` (TNR2:) and ``CRbds`` (TNR4:) in PySh4, with a fake mode
manager whose send methods (+0x174, +0x180) record the frame they get.
Input-buffer checks (fn 0x03e0d664 / 0x03e0d698) are stubbed to pass and
the input buffer holds byte 1 (or 0 with ``--zero``), so the table shows
which command byte each IOCTL emits, not the values a real caller passes.

Frame layout seen: ``[type] [src LA] [dst LA] 00 00 00 [cmd] [args...]``,
type 0x30 = tuner request, 0x60 = setting; the head unit audio side is LA
0x71; tuner LAs come from vtable +0x3ac: Radio 0x07, RDS 0x27, RBDS 0x67,
XM 0x77 (fn 0x03e1a808).

Usage::

    anwdrv_frames.py --selftest
    anwdrv_frames.py --card CARD_HEAD.img [--nk firmware/unit-flash/nk1-QY7200ND.bin]
                     [--classes rds,rbds,radio] [--zero] [--json]

The card head (first 100 MiB of any 2011 card) supplies the kernel routine
that decompresses NK1's sections (same recipe as EXP-2026-11-24-M1.60).
VAs are those of NK1 build QY7200ND; another NK1 build needs new VAs.
"""
from __future__ import annotations
import argparse, json, os, re, struct, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "l3_harness"))
from engine import PySh4, StubReturn  # noqa: E402

CODE_VA, DATA_VA = 0x3E01000, 0x1FD7000
CLASSES = {"radio": (0x3E04860, 7, 0x0C), "rds": (0x3E04F28, 3, 0x0D), "rbds": (0x3E06388, 13, 0x13)}
CHECK_IN, CHECK_OUT = 0x3E0D664, 0x3E0D698
OBJ, MM, MMVT, SENT, IO, HEAP, STACK = 0xA0000000, 0xA0010000, 0xA0011000, 0x90000000, 0xA0020000, 0xA0100000, 0xA0400000
QUIET = {"EnterCriticalSection", "LeaveCriticalSection", "NKDbgPrintfW", "sprintf", "strlen",
         "MultiByteToWideChar", "GetLastError"}


def extract(card, nk, work):
    combo = os.path.join(work, "combo.img")
    with open(combo, "wb") as out:
        with open(card, "rb") as fh:
            out.write(fh.read(0x6400000))
        with open(nk, "rb") as fh:
            out.write(fh.read())
    cer = [sys.executable, os.path.join(HERE, "cerom.py"), "--image-start", "0x6400000", combo]
    subprocess.run(cer + ["extract", "anwdrv.dll", "-o", work], check=True, capture_output=True)
    subprocess.run(cer + ["decompress", "--modules", "anwdrv.dll", "--out", work], check=True, capture_output=True)
    imp = subprocess.run(cer + ["imports", "anwdrv.dll", "--resolve-with", "0x6400000"],
                         check=True, capture_output=True, text=True).stdout
    code = open(os.path.join(work, "anwdrv.dll.%08x.bin" % CODE_VA), "rb").read()
    data = open(os.path.join(work, "anwdrv.dll.00028000.bin"), "rb").read()
    return code, data, find_thunks(code, parse_slots(imp))


def parse_slots(imp):
    """IAT slots from ``cerom.py imports``: listed at vbase+rva (0x3e28xxx),
    the data section is mapped at DATA_VA."""
    slots = {}
    for line in imp.splitlines():
        m = re.search(r"slot=([0-9a-f]+)\s+\S+!(\S+)", line)
        if m:
            slots[int(m.group(1), 16) - 0x3E28000 + DATA_VA] = m.group(2)
    return slots


def find_thunks(code, slots):
    """Import thunks ``mov.l @(d,pc),r0; mov.l @r0,r0; jmp @r0; nop``."""
    thunks = {}
    for i in range(0, len(code) - 8, 2):
        w = struct.unpack_from("<4H", code, i)
        if (w[0] & 0xFF00) == 0xD000 and w[1:] == (0x6002, 0x402B, 0x0009):
            pc = CODE_VA + i
            pool = ((pc + 4) & ~3) + (w[0] & 0xFF) * 4 - CODE_VA
            if 0 <= pool < len(code) - 4:
                slot = struct.unpack_from("<I", code, pool)[0]
                if slot in slots:
                    thunks[pc] = slots[slot]
    return thunks


def run(code, data, thunks, cls, ioctl, inbuf):
    e = PySh4(endian="little")
    buf = bytearray((len(code) + 0xFFF) & ~0xFFF); buf[:len(code)] = code
    e.map("code", CODE_VA, buf, "rwx")
    d = bytearray(0x1000); d[:len(data)] = data
    e.map("data", DATA_VA, d, "rw")
    e.map("obj", OBJ, bytearray(0x30000), "rw"); e.map("heap", HEAP, bytearray(0x100000), "rw")
    e.map("stack", STACK, bytearray(0x20000), "rw"); e.map("sent", SENT, bytearray(0x1000), "rx")
    vt, mode, tag = CLASSES[cls]
    e.write_mem(OBJ, struct.pack("<I", vt)); e.write_mem(OBJ + 4, bytes([tag]))
    e.write_mem(OBJ + 0x1C, struct.pack("<I", MM)); e.write_mem(OBJ + 0x7C, struct.pack("<I", mode))
    e.write_mem(OBJ + 0x80, struct.pack("<I", 0x1234)); e.write_mem(MM, struct.pack("<I", MMVT))
    frames, calls, heap = [], [], [HEAP]
    for i in range(0x100):
        e.write_mem(MMVT + 4 * i, struct.pack("<I", SENT + 4 * i))

        def mm(eng, va, slot=4 * i):
            r = [eng._get_reg("r%d" % k) & 0xFFFFFFFF for k in range(4, 8)]
            if slot in (0x174, 0x180):
                frames.append(bytes(eng.read_mem(r[1], min(r[2], 64))).hex(" "))
            else:
                calls.append("mm+%x" % slot)
            return StubReturn(1)
        e.on_exec(SENT + 4 * i, mm)
    for pc, name in thunks.items():
        def stub(eng, va, name=name):
            r = [eng._get_reg("r%d" % k) & 0xFFFFFFFF for k in range(4, 8)]
            if name == "memset":
                eng.write_mem(r[0], bytes([r[1] & 0xFF]) * min(r[2], 0x10000)); return StubReturn(r[0])
            if name in ("memcpy", "memmove"):
                eng.write_mem(r[0], bytes(eng.read_mem(r[1], min(r[2], 0x10000)))); return StubReturn(r[0])
            if name == "_modls":
                return StubReturn((r[0] % r[1]) if r[1] else 0)
            if name.startswith("??2"):
                a = heap[0]; heap[0] += (r[0] + 15) & ~15; return StubReturn(a)
            if name in ("WaitForSingleObject", "WaitForMultipleObjects"):
                return StubReturn(0)
            if name not in QUIET:
                calls.append(name)
            return StubReturn(1)
        e.on_exec(pc, stub)
    e.on_exec(CHECK_IN, lambda eng, va: StubReturn(1)); e.on_exec(CHECK_OUT, lambda eng, va: StubReturn(1))
    e.write_mem(IO + 0x100, inbuf.ljust(0x200, b"\0"))
    e.write_mem(IO, struct.pack("<5I", ioctl, IO + 0x100, len(inbuf), IO + 0x400, 0x200))
    disp = struct.unpack_from("<I", code, vt - CODE_VA + 0x300)[0]
    e.set_regs(r15=STACK + 0x10000)
    try:
        ret = e.call(disp, [OBJ, IO])
    except Exception as exc:  # noqa: BLE001 - report and continue
        return None, frames, calls, str(exc)[:100]
    return ret, frames, calls, None


def selftest():
    slots = parse_slots("  slot=03e28010  coredll.dll!memset\n  slot=03e28014  coredll.dll!Sleep\n")
    assert slots == {DATA_VA + 0x10: "memset", DATA_VA + 0x14: "Sleep"}, slots
    code = bytearray(0x20)
    struct.pack_into("<4H", code, 0, 0xD001, 0x6002, 0x402B, 0x0009)   # pool at (4 & ~3) + 4 = 8
    struct.pack_into("<I", code, 8, DATA_VA + 0x14)
    struct.pack_into("<4H", code, 0x10, 0xD001, 0x6002, 0x402B, 0x0009)  # pool word not a slot
    struct.pack_into("<I", code, 0x18, 0x12345678)
    assert find_thunks(bytes(code), slots) == {CODE_VA: "Sleep"}
    e = PySh4(endian="little")                                          # dispatcher calling convention
    e.map("code", CODE_VA, bytearray(struct.pack("<2H", 0x000B, 0xE07B) + bytes(0xFFC)), "rwx")
    e.map("stack", STACK, bytearray(0x1000), "rw"); e.set_regs(r15=STACK + 0x800)
    assert e.call(CODE_VA, [0, 0]) & 0xFF == 0x7B
    print("anwdrv_frames selftest: 3/3 ok")
    return 0


def main(argv=None):
    if argv is None and sys.argv[1:] == ["--selftest"]:
        return selftest()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--card", required=True)
    p.add_argument("--nk", default=os.path.join(HERE, "..", "firmware", "unit-flash", "nk1-QY7200ND.bin"))
    p.add_argument("--classes", default="radio,rds,rbds")
    p.add_argument("--zero", action="store_true", help="input buffer byte 0 instead of 1")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    with tempfile.TemporaryDirectory() as work:
        code, data, thunks = extract(a.card, a.nk, work)
    inbuf = (b"\0" if a.zero else b"\x01") + bytes(63)
    rows = []
    for n in range(0x80):
        ioctl = 0x800C2000 + 4 * n
        for cls in a.classes.split(","):
            ret, frames, calls, err = run(code, data, thunks, cls, ioctl, inbuf)
            if ret or frames:
                rows.append({"ioctl": "%03x" % (4 * n), "class": cls, "ret": ret, "frames": frames,
                             "calls": [c for c in calls if c != "ErrorLogMsg"]})
    if a.json:
        print(json.dumps(rows, indent=1))
    else:
        for r in rows:
            print("%s %-5s ret=%s %s %s" % (r["ioctl"], r["class"], r["ret"], " | ".join(r["frames"]) or "-",
                                          " ".join(r["calls"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
