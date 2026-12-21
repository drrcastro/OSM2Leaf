#!/usr/bin/env python3
"""Run the US radio chain under the EU skin on a USA unit (M1.67).

Why
---
On a USA unit the audio microcontroller reports the FM/AM tuner as the
RBDS tuner, bus address ``0x67`` (EXP-2026-12-21-M1.67). SystemCC then
activates the RBDS resource ``0x82000002`` and sends ``SYS_REQ_ACTIVATE`` to
``MSG_PROCESS_RBDS``. The EU radio chain (``Audio.exe`` RDS queue +
``RDSCC.dll``) waits for RDS ``0x27`` and never gets a frame: FM·AM does not
open the radio screen and the status screen shows only "kHz" (car test
2026-12-21). The US chain (``Audio.exe`` from the US card, brought in by
``audio_transplant.py``, plus the US control ``RBDS_CC.dll``) does get the
frames, but the EU skin drives the radio control through IDispatch with
the ``RDSCC`` DISPIDs and listens for the ``RDSCC`` event names, so
``RBDS_CC`` as shipped answers ``DISP_E_MEMBERNOTFOUND`` and fires events
the skin does not know.

What this tool changes
----------------------
Image A, both copies, on a card that already has the US ``Audio.exe``
(``audio_transplant.py apply``) and a clean ``RDSCC.dll``:

* the US ``RBDS_CC.dll`` sections are copied into the ``RDSCC.dll`` slots
  (code, ``.pdata``-like section and resources in their own slots, the
  small data section after the US resources inside the EU resource slot);
  the TOC entry gets the US ``e32``/``o32``, size and the name
  ``RBDS_CC.dll`` (the USA registry loads it by that name and CLSID);
* in the copied type library every ``IRBDSCtl`` member that has an
  ``IRDSCtrl`` twin (same name or a known alias, same argument count) gets
  the ``IRDSCtrl`` DISPID; the rest move to ``0x100+`` so they cannot
  collide;
* ``GetCurrentIntr`` (RDS only, polled by the skin) answers 0 through a
  stub that takes over the unused ``ExecuteScan`` record and vtable slot;
  ``GetCurrentBand``, ``GetAnticipationBand`` and
  ``GetAnticipationBandInfo`` answer 0 for FM and 1 for AM (by the unit
  getter; ``RDSCC`` answers 0 for FM), the last two through the records and
  slots of ``ExecuteSeekUpDown`` and ``GetCurrentPtyStatus``;
* an SH-4 routine after the code (the code section grows to ``0xb000``
  inside the old ``RDSCC`` slot) replaces ``GetCurrentFreq`` in both
  vtables: it calls the original getter and fires ``NotifyCurrentBand``
  when the band differs from the last one it saw (one word added to
  ``.data``), which ``RBDS_CC`` never does, so the screen title shows "FM".
  The frequency itself is passed on unchanged: with the frames of a USA
  micom (BCD 10 kHz, ``98 70`` = 98.7 MHz, the format the US skin shows
  right) ``RBDS_CC`` gives FM in 10 kHz, the unit the EU skin formats;
* ``IDispatch::Invoke`` (both vtables) goes through a wrapper: when
  ``RBDS_CC`` answers ``DISP_E_MEMBERNOTFOUND`` for an ``IRDSCtrl`` ``Get*``
  member (TA, AF, REG, PTY, preset names, station list, ...), it returns
  ``S_OK`` with 0 or an empty string, so the skin's scripts are not cut
  short; ``Execute*`` members keep the error;
* the event names fired by ``RBDS_CC`` become the ``RDSCC`` ones:
  ``NOTIFY_CURRENT_FREQ``/``NOTIFY_RADIOTEXT_UPDATE`` -> ``NotifyCurrentFreq``
  (on that event the skin reads frequency, unit and station name),
  ``NOTIFY_PRESET_FREQ`` -> ``NotifyPresetFreq``,
  ``NOTIFY_TUNE_STATUS`` -> ``NotifyTuneStatus``;
* ``SUM4``; and in the skin the radio CLSID string RDS -> RBDS (as
  ``rdscc_as_rbds.py`` does).

Do not combine with ``rdscc_as_rbds.py`` or ``audio_rds_launch.py`` (they
belong to the EU-chain attempt). The US module is pinned by size and by the
bytes the patch relies on; anything else is refused.

Usage::

    rbds_eu_skin.py plan EU_CARD US_SRC        # no writes
    rbds_eu_skin.py apply EU_CARD US_SRC       # in place, whole EU card
    rbds_eu_skin.py show EU_CARD
    rbds_eu_skin.py --selftest

``US_SRC`` needs only the first 100 MiB of the US card. No vendor bytes are
committed: the routines below are our own code, every vendor offset is
checked against the expected instruction or pointer before it is written.
"""
from __future__ import annotations

import argparse
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cerom  # noqa: E402
from audio_rds_launch import COPIES, HDR, NKOK_SUM4, READ, sum4, u32  # noqa: E402
from audio_transplant import E32_SIZE, toc_entry  # noqa: E402
from rdscc_as_rbds import CLSID, RBDS_NAME, RDS_NAME, SKIN_FROM, skin_hits, skin_str  # noqa: E402

US_SIZE = 60416                       # RBDS_CC.dll of the US 2011 card (NBNI.147)
US_CODE = dict(realaddr=0x035A1000, vsize=0xA324, psize=0xA400)
US_DATA = dict(realaddr=0x01E66000, vsize=0x50C)
CODE_MAX = 0xB000                     # code rva 0x1000 .. data rva 0xc000
LAST_BAND = US_DATA["realaddr"] + US_DATA["vsize"]   # one word appended to .data (vsize + 4)
FIRE = 0x035A69D8                     # RBDS_CC: fire NotifyRBDSCCEvent(this + 0xa8, name)
VTABLES = (0x035A1590, 0x035A1DD0)    # IRBDSCtl vtables (two interfaces, same slots)
CAVE = 0x035A1000 + US_CODE["vsize"]  # 0x035ab324: routines from here (code grows to CODE_MAX)
ALIAS = {"GetCurrentStationName": "GetCurrentPsName", "ExecutePchUpDown": "ExecutePresetUpDown",
         "GetCurrentPresetChannel": "GetCurrentPsChannel"}
EVENTS = (("NOTIFY_CURRENT_FREQ", "NotifyCurrentFreq"), ("NOTIFY_PRESET_FREQ", "NotifyPresetFreq"),
          ("NOTIFY_TUNE_STATUS", "NotifyTuneStatus"), ("NOTIFY_RADIOTEXT_UPDATE", "NotifyCurrentFreq"))
BAND_EVENT = "NotifyCurrentBand"


def words(text):
    return b"".join(struct.pack("<H", int(w, 16)) for w in text.split())


def movl_pc(reg, at, lit):
    """mov.l @(disp,PC),Rreg for the instruction at byte ``at`` loading the literal at byte ``lit``
    (both relative to a 4-aligned routine start)."""
    disp = (lit - ((at & ~3) + 4)) // 4
    assert 0 <= disp < 256 and (lit & 3) == 0
    return "%04x" % (0xD000 | reg << 8 | disp)


# GetCurrentFreq: r4 = this, r5 = out; inner = *(this + 0xb8).
# *out = inner->vt[98](); unit = inner->vt[99]().
# band code = 1 (MHz, FM) or 2 (kHz, AM); when it differs from LAST_BAND, store it and fire
# NotifyCurrentBand so the EU skin reads the band (title, map pop-up). r8..r11 saved.
def routine_freq():
    head = ("2f86 2f96 2fa6 2fb6 4f22 7ff0"          # push r8-r11 pr; 16 B arg area
            " 6853 6b43 e3b8 633c 6043 093e"          # r8 = out, r11 = this, r9 = inner
            " 6493 6042 e362 4308 033e 430b 0009 6a03"  # r10 = inner->vt[98](inner)
            " 6493 6042 e363 4308 033e 430b 0009"     # r0 = unit
            " 8802 0029 6903 28a2"                    # r9 = (unit == 2); *out = r10
            " e002 3098").split()                     # r0 = 2 - r9 (band code)
    n = len(head)
    body = [None, "6212 3200 8908 2102 64b3 e3a8 633c 343c", None, None,
            "430b 0009 7f10 4f26 6bf6 6af6 69f6 68f6 000b e000"]
    count = n + 1 + 8 + 2 + 10
    lit0 = ((count * 2) + 3) & ~3                     # literals: LAST_BAND, name, FIRE
    seq = head + [movl_pc(1, n * 2, lit0)] + body[1].split()
    seq += [movl_pc(5, len(seq) * 2, lit0 + 4)]
    seq += [movl_pc(3, len(seq) * 2, lit0 + 8)]
    seq += body[4].split()
    code = words(" ".join(seq))
    return code + b"\0" * (lit0 - len(code))


ROUTINE_FREQ = routine_freq()
ROUTINE_ZERO = words("e000 2502 000b e000")   # *out = 0; return S_OK
# Band getter for the EU skin: RDSCC answers 0 for FM (GetCurrentBand, GetAnticipationBand,
# GetAnticipationBandInfo, measured with gdb); here 0 when the unit is MHz, else 1.
ROUTINE_BAND = words("2f86 4f22 7ff0 6853 e3b8 633c 6043 043e"
                     " 6042 e363 4308 033e 430b 0009 8802 0029 ca01 2802"
                     " 7f10 4f26 68f6 000b e000")
CAVE_ZERO = (CAVE + len(ROUTINE_FREQ) + 12 + 3) & ~3
CAVE_BAND = (CAVE_ZERO + len(ROUTINE_ZERO) + 3) & ~3
NAME_AT = (CAVE_BAND + len(ROUTINE_BAND) + 3) & ~3
INVOKE = 0x035A6E74                   # RBDS_CC IDispatch::Invoke (vtable slot 6)
DISP_E_MEMBERNOTFOUND = 0x80020003
TABLE_LEN = 0x50                      # IRDSCtrl DISPIDs 0x00..0x4f
BSTR_GETTERS = ("GetTunerText", "GetCurrentPsName", "GetPresetName", "GetStationList", "GetPICodeString")


def assemble(src, lits):
    """Tiny SH-4 assembler for the routines below: hex words, ``L:name`` labels, ``bt``/``bf``/``bra``
    to a label, ``lit Rn name`` (mov.l @(disp,PC),Rn of a literal); literals follow the code."""
    toks, flat, labels = src.split(), [], {}
    it = iter(toks)
    for t in it:
        if t.startswith("L:"):
            labels[t[2:]] = len(flat)
        elif t in ("bt", "bf", "bra"):
            flat.append((t, next(it)))
        elif t == "lit":
            flat.append((t, int(next(it)), next(it)))
        else:
            flat.append(int(t, 16))
    if len(flat) % 2:
        flat.append(0x0009)
    names = [n for n, _ in lits]
    out = []
    for k, p in enumerate(flat):
        if isinstance(p, int):
            out.append(p)
        elif p[0] == "lit":
            d = (len(flat) * 2 + 4 * names.index(p[2]) - ((k * 2) & ~3) - 4) // 4
            assert 0 <= d < 256
            out.append(0xD000 | p[1] << 8 | d)
        else:
            d = (labels[p[1]] * 2 - (k * 2 + 4)) // 2
            if p[0] == "bra":
                assert -2048 <= d < 2048
                out.append(0xA000 | (d & 0xFFF))
            else:
                assert 0 <= d < 128
                out.append((0x8900 if p[0] == "bt" else 0x8B00) | d)
    return b"".join(struct.pack("<H", w) for w in out) + b"".join(struct.pack("<I", v) for _, v in lits)


CAVE_INVOKE = (NAME_AT + 2 * len(BAND_EVENT) + 2 + 3) & ~3
# IDispatch::Invoke wrapper (both vtables, slot 6). The EU skin also asks for RDS-only getters
# (TA, AF, REG, PTY, preset names, station list, ...); RBDS_CC answers DISP_E_MEMBERNOTFOUND
# and a failed call can stop the skin's script. The wrapper calls the original Invoke with the
# same arguments (r4-r7 and the five stack words) and, when it returns DISP_E_MEMBERNOTFOUND for
# a DISPID whose TABLE byte is non-zero (an IRDSCtrl Get* member), stores that VARTYPE
# (VT_I4 0 or VT_BSTR NULL) in *pVarResult and returns S_OK. Execute* members keep the error:
# faking them leaves the skin waiting (station list update dialog never closes).
INVOKE_SRC = """
    2f86 2f96 4f22 7fdc                  # push r8, r9, pr; frame: 16 home + 5 stack arguments
    61f3 7140                            # r1 = the caller's 5th argument (sp + 64)
    6016 1f04 6016 1f05 6016 1f06 6903   # copy wFlags, pDispParams, pVarResult (r9 = pVarResult)
    6016 1f07 6016 1f08 6853             # copy pExcepInfo, puArgErr; r8 = DISPID
    lit 0 invoke 400b 0009               # r0 = Invoke(this, DISPID, riid, lcid, ...)
    lit 1 notfound 3010 bf done          # any other result: return it
    6303 6083 e150 3012 bt keep          # r3 = hr; DISPID >= TABLE_LEN: keep the error
    lit 1 table 021c 622c 2228 bt keep   # r2 = TABLE[DISPID]; 0 (not a Get* member): keep
    2998 bt ok 2921 e200 1922            # pVarResult: vt = r2, value = 0
    L:ok e000 bra done 0009              # S_OK
    L:keep 6033                          # r0 = hr
    L:done 7f24 4f26 69f6 68f6 000b 0009
"""


def routine_invoke(table_at):
    src = " ".join(line.split("#")[0] for line in INVOKE_SRC.splitlines())
    return assemble(src, [("invoke", INVOKE), ("notfound", DISP_E_MEMBERNOTFOUND), ("table", table_at)])


def invoke_table(rds):
    """VARTYPE to fake per IRDSCtrl DISPID: VT_BSTR (8) / VT_I4 (3) for Get* members, else 0."""
    t = bytearray(TABLE_LEN)
    for nm, (memid, *_rest) in rds.items():
        if nm.startswith("Get") and 0 <= memid < TABLE_LEN:
            t[memid] = 8 if nm in BSTR_GETTERS else 3
    return bytes(t)


ROUTINE_INVOKE = routine_invoke(0)
TABLE_AT = CAVE_INVOKE + len(ROUTINE_INVOKE)
CAVE_END = TABLE_AT + TABLE_LEN
# Vtable slots: (index, original function, new routine).  Type library members that need
# a new identity: (host member, DISPID it takes, donor record shape); hosts are US-only
# members the EU skin never calls, or GetCurrentPtyStatus, which it calls only on
# NotifyCurrentStatus (never fired here).
SLOTS = ((13, 0x035A81EC, CAVE),        # GetCurrentFreq
         (11, 0x035A81A4, CAVE_ZERO),    # ExecuteScan -> GetCurrentIntr stub
         (18, 0x035A82B4, CAVE_BAND),    # GetCurrentBand
         (8, 0x035A8144, CAVE_BAND),     # ExecuteSeekUpDown -> GetAnticipationBand
         (21, 0x035A83AC, CAVE_BAND),    # GetCurrentPtyStatus -> GetAnticipationBandInfo
         (6, INVOKE, CAVE_INVOKE))        # IDispatch::Invoke -> wrapper
RETYPE = (("ExecuteScan", "GetCurrentIntr"), ("ExecuteSeekUpDown", "GetAnticipationBand"),
          ("GetCurrentPtyStatus", "GetAnticipationBandInfo"))
DONOR = "GetCurrentPresetChannel"       # one [out, retval] long*
# First 32 bytes of the original frequency getter: the patch relies on its shape.
ORIG_FREQ = words("2f86 4f22 7ff0 6853 e3b8 6043 633c 043e e362 4308 6042 033e 430b 0009 2802 7f10")


# --- MSFT type library (the subset the patch needs) -------------------------
def typelib(data, base):
    """{interface: {member: (memid, memid_offset, nargs, record_offset, record_size)}} at ``base``."""
    if data[base:base + 4] != b"MSFT":
        raise SystemExit("rbds_eu_skin: no MSFT type library at 0x%x" % base)
    varflags, nti = u32(data, base + 0x14), u32(data, base + 0x20)
    off = 0x54 + (4 if varflags & 0x100 else 0)
    seg = [struct.unpack_from("<iiii", data, base + off + 4 * nti + 16 * i) for i in range(15)]
    tinfo, names = seg[0][0], seg[7][0]

    def name(o):
        n = data[base + names + o + 8]
        return bytes(data[base + names + o + 12:base + names + o + 12 + n]).decode("latin-1")

    out = {}
    for i in range(nti):
        t = base + tinfo + 0x64 * i
        memoff = struct.unpack_from("<i", data, t + 4)[0]
        cel = u32(data, t + 0x18)
        nf, nv = cel & 0xFFFF, cel >> 16
        members = {}
        if nf:
            m = base + memoff
            ln = struct.unpack_from("<i", data, m)[0]
            p, nargs, recs = m + 4, [], []
            for _ in range(nf):
                info = u32(data, p)
                nargs.append(struct.unpack_from("<h", data, p + 0x14)[0])
                recs.append((p, info & 0xFFFF))
                p += info & 0xFFFF
            ids = m + 4 + ln
            for k in range(nf):
                nm = name(struct.unpack_from("<i", data, ids + 4 * (nf + nv) + 4 * k)[0])
                members[nm] = (struct.unpack_from("<i", data, ids + 4 * k)[0], ids + 4 * k, nargs[k]) + recs[k]
        out[name(struct.unpack_from("<i", data, t + 0x34)[0])] = members
    return out


def find_tlb(data, start, size):
    i = bytes(data[start:start + size]).find(b"MSFT")
    if i < 0:
        raise SystemExit("rbds_eu_skin: resource section has no type library")
    return start + i


def memid_plan(rds, rbds):
    """[(member, old, new)] for IRBDSCtl."""
    plan, nxt = [], 0x100
    for nm, (old, _, na, *_rec) in rbds.items():
        twin = rds.get(ALIAS.get(nm, nm))
        if twin and twin[2] == na:
            new = twin[0]
        else:
            new, nxt = nxt, nxt + 1
        plan.append((nm, old, new))
    news = [n for _, _, n in plan]
    if len(set(news)) != len(news):
        raise SystemExit("rbds_eu_skin: DISPID clash in the plan")
    return plan


# --- build ----------------------------------------------------------------
def us_module(us):
    ru = cerom.CERom(us, COPIES[0] + HDR)
    mu, _ = toc_entry(ru, "RBDS_CC.dll")
    secs = list(ru.o32(mu))
    code = secs[0]
    if mu["size"] != US_SIZE or {k: code[k] for k in US_CODE} != US_CODE:
        raise SystemExit("rbds_eu_skin: US RBDS_CC.dll is not the pinned build (size %d)" % mu["size"])
    blobs = [bytes(us[ru.va2file(s["dataptr"]):ru.va2file(s["dataptr"]) + s["psize"]]) for s in secs]
    cb = blobs[0]
    rel = lambda va: va - US_CODE["realaddr"]
    for vt in VTABLES:
        if any(u32(cb, rel(vt) + 4 * idx) != fn for idx, fn, _ in SLOTS):
            raise SystemExit("rbds_eu_skin: US vtable 0x%x is not the expected one" % vt)
    if cb[rel(SLOTS[0][1]):rel(SLOTS[0][1]) + 32] != ORIG_FREQ:
        raise SystemExit("rbds_eu_skin: US frequency getter is not the expected code")
    if cb[rel(CAVE):US_CODE["psize"]].strip(b"\0"):
        raise SystemExit("rbds_eu_skin: US code padding is not empty")
    e32 = bytes(us[ru.va2file(mu["e32"]):ru.va2file(mu["e32"]) + E32_SIZE])
    return mu, secs, blobs, e32


def build(eu, us):
    mu, us_secs, blobs, e32_blob = us_module(us)
    out, report = {}, {}
    for base in COPIES:
        L = u32(eu, base)
        img = bytearray(eu[base:base + HDR + L])
        re_ = cerom.CERom(eu, base + HDR)
        try:
            me, toc_off = toc_entry(re_, "RDSCC.dll")
        except SystemExit:
            raise SystemExit("rbds_eu_skin: copy 0x%x has no clean RDSCC.dll (already patched, or "
                             "rdscc_as_rbds.py was run); start from the base card + audio_transplant" % base)
        es = list(re_.o32(me))
        va0 = re_.hdr["physfirst"]
        pos = lambda va: HDR + (va - va0)
        if len(es) != 4 or any(s["flags"] & 0x2000 for s in (es[0], es[3])):
            raise SystemExit("rbds_eu_skin: EU RDSCC.dll layout is not the expected one")
        # IRDSCtrl DISPIDs from the EU library, before its slot is overwritten
        rds = typelib(img, find_tlb(img, pos(es[3]["dataptr"]), es[3]["psize"]))["IRDSCtrl"]
        rsrc = es[3]["dataptr"]
        slots = [es[0]["dataptr"], rsrc + us_secs[3]["psize"], es[2]["dataptr"], rsrc]
        caps = [es[0]["psize"], es[3]["psize"] - us_secs[3]["psize"], es[2]["psize"], es[3]["psize"]]
        new = []
        for s, blob, slot, cap in zip(us_secs, blobs, slots, caps):
            if s["psize"] > cap:
                raise SystemExit("rbds_eu_skin: US section 0x%x does not fit (0x%x > 0x%x)"
                                 % (s["realaddr"], s["psize"], cap))
            img[pos(slot):pos(slot) + s["psize"]] = blob
            new.append(dict(s, dataptr=slot))
        if es[0]["psize"] < CODE_MAX or us_secs[1]["realaddr"] != US_DATA["realaddr"] \
                or us_secs[1]["vsize"] != US_DATA["vsize"]:
            raise SystemExit("rbds_eu_skin: no room for the routines")
        new[0]["vsize"] = new[0]["psize"] = CODE_MAX     # code grows into the old RDSCC slot
        new[1]["vsize"] += 4                             # LAST_BAND word
        code_at = lambda va: pos(new[0]["dataptr"]) + va - US_CODE["realaddr"]
        img[code_at(CAVE):code_at(US_CODE["realaddr"] + CODE_MAX)] = bytes(CODE_MAX - US_CODE["vsize"])
        # type library DISPIDs
        tlb = find_tlb(img, pos(rsrc), us_secs[3]["psize"])
        rbds = typelib(img, tlb)["IRBDSCtl"]
        plan = memid_plan(rds, rbds)
        for nm, old, newid in plan:
            struct.pack_into("<i", img, rbds[nm][1], newid)
        donor = rbds[DONOR]
        for host_name, role in RETYPE:
            host = rbds[host_name]
            if host[4] != donor[4] or role not in rds:
                raise SystemExit("rbds_eu_skin: record of %s does not match" % host_name)
            rec = bytearray(img[donor[3]:donor[3] + donor[4]])
            rec[2:4] = img[host[3] + 2:host[3] + 4]                 # keep the host's function index
            rec[0x0C:0x0E] = img[host[3] + 0x0C:host[3] + 0x0E]     # and its vtable offset
            img[host[3]:host[3] + host[4]] = rec
            struct.pack_into("<i", img, host[1], rds[role][0])
        retyped = dict(RETYPE)
        plan = [(nm, o, rds[retyped[nm]][0] if nm in retyped else w) for nm, o, w in plan]
        # routines, literals, event name, vtables
        lit = CAVE + len(ROUTINE_FREQ)
        img[code_at(CAVE):code_at(lit)] = ROUTINE_FREQ
        img[code_at(lit):code_at(lit) + 12] = struct.pack("<III", LAST_BAND, NAME_AT, FIRE)
        for va, blob in ((CAVE_ZERO, ROUTINE_ZERO), (CAVE_BAND, ROUTINE_BAND),
                         (NAME_AT, BAND_EVENT.encode("utf-16-le") + b"\0\0"),
                         (CAVE_INVOKE, routine_invoke(TABLE_AT)), (TABLE_AT, invoke_table(rds))):
            img[code_at(va):code_at(va) + len(blob)] = blob
        for vt in VTABLES:
            for idx, _, routine in SLOTS:
                struct.pack_into("<I", img, code_at(vt) + 4 * idx, routine)
        # event names
        lo, hi = code_at(US_CODE["realaddr"]), code_at(US_CODE["realaddr"] + US_CODE["psize"])
        for old, newname in EVENTS:
            o16 = old.encode("utf-16-le") + b"\0\0"
            i = bytes(img[lo:hi]).find(o16)
            if i < 0 or bytes(img[lo:hi]).find(o16, i + 1) >= 0:
                raise SystemExit("rbds_eu_skin: event name %s not found once" % old)
            n16 = newname.encode("utf-16-le")
            img[lo + i:lo + i + len(o16)] = n16 + b"\0" * (len(o16) - len(n16))
        # TOC entry: e32, o32, size, name
        img[pos(me["e32"]):pos(me["e32"]) + E32_SIZE] = e32_blob
        o32 = b"".join(struct.pack("<6I", s["vsize"], s["rva"], s["psize"], s["dataptr"], s["realaddr"], s["flags"])
                       for s in new)
        img[pos(me["o32"]):pos(me["o32"]) + len(o32)] = o32
        rel = toc_off - base
        f = list(struct.unpack_from("<8I", img, rel))
        f[3] = mu["size"]
        struct.pack_into("<8I", img, rel, *f)
        np = pos(f[4])
        if bytes(img[np:np + 12]) != RDS_NAME:
            raise SystemExit("rbds_eu_skin: module name is not RDSCC.dll")
        img[np:np + 12] = RBDS_NAME
        struct.pack_into("<I", img, NKOK_SUM4, sum4(bytes(img), 0))
        out[base] = bytes(img)
        report[base] = dict(plan=plan, slots=[hex(s["dataptr"]) for s in new], sum4=u32(img, NKOK_SUM4))
    if out[COPIES[0]] != out[COPIES[1]]:
        raise SystemExit("rbds_eu_skin: the two image A copies differ after the patch")
    return out, report


def print_report(report):
    rep = report[COPIES[0]]
    moved = [(n, o, w) for n, o, w in rep["plan"] if o != w]
    print("RBDS_CC.dll -> RDSCC.dll slots %s" % ", ".join(rep["slots"]))
    for n, o, w in rep["plan"]:
        note = "  (no RDS twin)" if w >= 0x100 else "  (now %s)" % dict(RETYPE)[n] if n in dict(RETYPE) else ""
        print("  %-26s DISPID 0x%02x -> 0x%02x%s" % (n, o, w, note))
    print("DISPIDs changed: %d; routines 0x%08x-0x%08x; events: %s; %s on band change"
          % (len(moved), CAVE, CAVE_END, ", ".join("%s->%s" % e for e in EVENTS), BAND_EVENT))
    print("SUM4 0x%08x (both copies)" % rep["sum4"])


def state(data):
    rom = cerom.CERom(data, COPIES[0] + HDR)
    names = [m["name"] for m in rom.modules() if m["name"] in ("RDSCC.dll", "RBDS_CC.dll")]
    if names != ["RBDS_CC.dll"]:
        return "clean" if names == ["RDSCC.dll"] else "unknown %s" % names
    m, _ = toc_entry(rom, "RBDS_CC.dll")
    code = list(rom.o32(m))[0]
    if m["size"] == US_SIZE and code["vsize"] == CODE_MAX:
        return "patched (US RBDS_CC in the RDSCC slot)"
    return "renamed EU RDSCC (rdscc_as_rbds.py)" if m["size"] != US_SIZE else "unknown"


def cmd_show(a):
    with open(a.card, "rb") as fh:
        data = fh.read(READ)
        fh.seek(0, 2)
        size = fh.tell()
        print("image A: %s" % state(data))
        for base in COPIES:
            print("copy 0x%07x SUM4 stored 0x%08x computed 0x%08x" % (base, u32(data, base + NKOK_SUM4), sum4(data, base)))
        for off, st in (skin_hits(fh, size) if size > SKIN_FROM else []):
            print("skin CLSID: %s at 0x%x" % (st, off))
    return 0


def cmd_plan(a):
    with open(a.eu, "rb") as fh:
        eu = fh.read(READ)
    with open(a.us, "rb") as fh:
        us = fh.read(READ)
    _, report = build(eu, us)
    print_report(report)
    return 0


def cmd_apply(a):
    with open(a.us, "rb") as fh:
        us = fh.read(READ)
    with open(a.eu, "r+b") as fh:
        eu = fh.read(READ)
        fh.seek(0, 2)
        size = fh.tell()
        if size <= SKIN_FROM:
            raise SystemExit("rbds_eu_skin: %s holds no skin (head only); give the whole card image" % a.eu)
        hits = skin_hits(fh, size)
        if not hits:
            raise SystemExit("rbds_eu_skin: no radio CLSID string in the skin area; refusing")
        out, report = build(eu, us)
        print_report(report)
        for base, img in out.items():
            fh.seek(base)
            fh.write(img)
        for off, st in hits:
            if st == "clean":
                fh.seek(off)
                fh.write(skin_str(CLSID[1]))
    with open(a.eu, "rb") as fh:
        check = fh.read(READ)
        for base in COPIES:
            if u32(check, base + NKOK_SUM4) != sum4(check, base):
                raise SystemExit("rbds_eu_skin: SUM4 verify failed at 0x%x" % base)
        if not state(check).startswith("patched"):
            raise SystemExit("rbds_eu_skin: verify failed (%s)" % state(check))
        bad = [o for o, st in skin_hits(fh, size) if st != "patched"]
        if bad:
            raise SystemExit("rbds_eu_skin: skin verify failed at %s" % [hex(o) for o in bad])
    print("verify: ok (both copies, SUM4, skin)")
    return 0


def selftest():
    import sh4dis
    ok = 0

    def dis(blob, va):
        return [sh4dis.fmt(sh4dis.decode(struct.unpack_from("<H", blob, i)[0], va + i)).split("  ", 2)[-1]
                for i in range(0, len(blob), 2)]
    def balanced(ops):
        pushes = sum(o.startswith("mov.l r") and "@-r15" in o for o in ops)
        return ops[-2:] == ["rts", "mov #0,r0"] and pushes == sum(o.startswith("mov.l @r15+") for o in ops)

    ops = dis(ROUTINE_FREQ, CAVE)                       # frequency + band event
    assert balanced(ops) and sum(o == "jsr @r3" for o in ops) == 3
    bts = [int(o.split()[1], 16) for o in ops if o.startswith("bt ")]
    assert len(bts) == 1 and ops[(bts[0] - CAVE) // 2] == "add #16,r15"   # same band -> epilogue
    lits = [int(o.split("(")[1].split(",")[0], 16) for o in ops if o.startswith("mov.l @(0x")]
    assert lits == [CAVE + len(ROUTINE_FREQ) + 4 * i for i in range(3)], lits
    ok += 1
    # the value is stored as the getter returned it (no scaling: USA frames are in 10 kHz)
    assert ops.count("mov.l r10,@r8") == 1 and not any(o.endswith(",r10") and not o.startswith("mov.l @r15+") for o in ops[ops.index("mov r0,r10") + 1:])
    assert SLOTS[0][0] == 13 and all(idx != 15 for idx, _, _ in SLOTS)     # GetPresetFreq untouched
    ok += 1
    assert dis(ROUTINE_ZERO, CAVE_ZERO) == ["mov #0,r0", "mov.l r0,@r5", "rts", "mov #0,r0"]
    ops = dis(ROUTINE_BAND, CAVE_BAND)
    assert balanced(ops) and ops[ops.index("cmp/eq #2,r0") + 1:ops.index("cmp/eq #2,r0") + 4] == \
        ["movt r0", "xor #0x01,r0", "mov.l r0,@r8"], ops
    blob = routine_invoke(TABLE_AT)
    ops = dis(blob[:-12], CAVE_INVOKE)
    lit = lambda o: struct.unpack_from("<I", blob, int(o.split("(")[1].split(",")[0], 16) - CAVE_INVOKE)[0]
    assert [lit(o) for o in ops if o.startswith("mov.l @(0x")] == [INVOKE, DISP_E_MEMBERNOTFOUND, TABLE_AT]
    assert ops[:4] == ["mov.l r8,@-r15", "mov.l r9,@-r15", "sts.l pr,@-r15", "add #-36,r15"]
    assert ops[-7:-2] == ["add #36,r15", "lds.l @r15+,pr", "mov.l @r15+,r9", "mov.l @r15+,r8", "rts"]
    t = invoke_table({"GetTaStatus": (0x27,), "GetPresetName": (0x34,), "ExecuteAutoStore": (0x0e,)})
    assert (t[0x27], t[0x34], t[0x0e], len(t)) == (3, 8, 0, TABLE_LEN)
    assert CAVE_END <= US_CODE["realaddr"] + CODE_MAX
    ok += 1
    rds = {"GetCurrentFreq": (0x1B, 0, 1), "GetCurrentPsName": (0x33, 0, 1), "ExecutePresetScan": (0xD, 0, 0)}
    rbds = {"GetCurrentFreq": (7, 0, 1), "GetCurrentStationName": (0xD, 0, 1), "ExecuteScan": (5, 0, 1)}
    assert memid_plan(rds, rbds) == [("GetCurrentFreq", 7, 0x1B), ("GetCurrentStationName", 0xD, 0x33),
                                     ("ExecuteScan", 5, 0x100)]
    ok += 1
    for old, new in EVENTS:
        assert len(new) <= len(old)
    ok += 1
    print("rbds_eu_skin selftest: %d/5 ok" % ok)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--selftest", action="store_true")
    sub = p.add_subparsers(dest="cmd")
    for nm in ("plan", "apply"):
        q = sub.add_parser(nm)
        q.add_argument("eu")
        q.add_argument("us")
    sub.add_parser("show").add_argument("card")
    a = p.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.cmd == "show":
        return cmd_show(a)
    if a.cmd == "plan":
        return cmd_plan(a)
    if a.cmd == "apply":
        return cmd_apply(a)
    p.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
