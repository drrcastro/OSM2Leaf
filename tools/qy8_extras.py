#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Native Clarion QY8 (X08-03-00) builders for POIs, EV chargers, motorway
exits, postcodes, and level-0 building maps.

Subcommands (run under WSL2/Linux with osm2clarion's venv for osmium/shapely):
  qy8_extras.py ev-check    STOCK_EV.DAT
  qy8_extras.py ev          STOCK_EV.DAT STOCK_COORD.DAT EV.json STOCK_POINT.DAT OUT_DIR --tiles T1,T2 [--bbox ...]
  qy8_extras.py frway-check STOCK_FRWAY.DAT.cmp STOCK_FRWAY.DAT.ind
  qy8_extras.py frway       STOCK_FRWAY.cmp STOCK_FRWAY.ind FRWAY.json STOCK_POINT.DAT OUT_DIR --tiles T1,T2 --shapes S1,S2
  qy8_extras.py zcode       STOCK_ZCODE.cmp STOCK_ZCODE.ind OSM.pbf STOCK_POINT.DAT OUT_DIR [--bbox ...]
  qy8_extras.py poi         STOCK_POINT.cmp STOCK_POINT.ind OSM.pbf OUT_DIR --tiles T1,T2 --boundary B.wkb [--bbox ...]
  qy8_extras.py house       OSM.pbf ROADS.json TEMPLATE.DAT OUT_DIR --work DIR --boundary B.wkb [--bbox ...] [--jobs 4]
  qy8_extras.py --selftest

``--selftest`` uses Python standard library only and runs synthetic round-trips
for QY8 EV, FRWAY, ZCODE, and Portuguese POI classification.
"""

from __future__ import annotations

import argparse
import bisect
import collections
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unicodedata
import zlib

ALIGN = 0x100
BLK = 0x10000
L1_MASK = 0xFF80
L2_MASK = 0xFFF0
EV_CATEGORY = 0x77
EV_LANG = 63
EV_FAC_PER = 1000
EV_INF_PER = 400
EV_LEAF_W = 13  # 26 bytes per leaf in QY8 REFER002/POINT*.DAT

FRWAY_CR = 12
FRWAY_KW = 1
FRWAY_ROW = 18
FRWAY_ROW_W = 9
FRWAY_ROUTE_PER = 2500
FRWAY_MAIN_PER = 1200
FRWAY_TRIE_AT = 0x1100
FRWAY_EXIT = 0x1000
FRWAY_ENTRANCE = 0x1800

ZCODE_CR = 12
ZCODE_KW = 1
ZCODE_REC = 16
ZCODE_REC_W = 8
ZCODE_TRIE_AT = 0x1100

PT_BBOX_DEFAULT = (-9.6, 36.9, -6.1, 42.2)  # lon_min, lat_min, lon_max, lat_max


def addr(off: int) -> int:
    if off % ALIGN != 0:
        raise ValueError(f"offset {hex(off)} is not 0x100-aligned")
    return ((off // 0x800) << 8) | ((off % 0x800) // ALIGN)


def unaddr(a: int) -> int:
    return (a >> 8) * 0x800 + (a & 0xFF) * ALIGN


def _pad_align(buf: bytearray, align: int = ALIGN) -> None:
    rem = len(buf) % align
    if rem:
        buf.extend(b"\x00" * (align - rem))


def _even(b: bytes) -> bytes:
    return b + (b"\x00" if len(b) % 2 else b"")


def _strip_pad(raw: bytes) -> bytes:
    if raw.endswith(b"\x00") and len(raw.rstrip(b"\x00")) % 2 == 1:
        return raw[:-1]
    return raw


def _bcd_byte(val: int) -> int:
    return ((val // 10) << 4) | (val % 10)


def _parcel_point(lat: float, lon: float) -> tuple[int, int, int, int]:
    """Encode (lat, lon) into Clarion level-1 ``(lat_w, lon_w, x, y)``.

    Matches ``osm2clarion/tools/addre_io.parcel_point`` + ``clarion_bg.parcel_code(1, ...)``
    exact bit layout (including the ``0x0c`` level-1 nibble marker).
    """
    fy = lat * 48.0
    fx = (lon + 924.0) * 32.0
    row = math.floor(fy)
    col = math.floor(fx)
    R, C = row >> 6, col >> 6
    lo0 = (((row & 0x3F) >> 2) << 4) | 0x0C | (row & 3)
    lo1 = (((col & 0x3F) >> 2) << 4) | 0x0C | (col & 3)
    lat_w = (((C >> 8) << 7 | R) << 8) | lo0
    lon_w = ((C & 0xFF) << 8) | lo1
    y = min(2047, int((fy - row) * 2048.0))
    x = min(2047, int((fx - col) * 2048.0))
    return lat_w, lon_w, x, y


def _parcel_latlon(lat_w: int, lon_w: int, x: int = 1024, y: int = 1024) -> tuple[float, float]:
    """Decode Clarion level-1 ``(lat_w, lon_w, x, y)`` to ``(lat, lon)``."""
    R = (lat_w >> 8) & 0x7F
    C = ((lat_w >> 15) << 8) | (lon_w >> 8)
    lo0 = lat_w & 0xFF
    lo1 = lon_w & 0xFF
    row = R * 64 + (((lo0 >> 4) << 2) | (lo0 & 3))
    col = C * 64 + (((lo1 >> 4) << 2) | (lo1 & 3))
    lat = (row + y / 2048.0) / 48.0
    lon = (col + x / 2048.0) / 32.0 - 924.0
    return lat, lon


def _wrap_cmp(plain: bytes) -> tuple[bytes, bytes]:
    blocks = [zlib.compress(plain[i : i + BLK], 6) for i in range(0, len(plain), BLK)]
    if not blocks:
        blocks = [zlib.compress(b"", 6)]
    offs: list[int] = []
    pos = 0
    for blk in blocks:
        offs.append(pos)
        pos += len(blk)
    cmp_bytes = b"".join(blocks)
    ind_bytes = struct.pack("<IIII", len(plain), len(cmp_bytes), len(blocks), BLK) + struct.pack(
        f"<{len(offs)}I", *offs
    )
    return cmp_bytes, ind_bytes


def _unwrap_cmp(cmp_bytes: bytes, ind_bytes: bytes) -> bytes:
    n, _, blocks, _ = struct.unpack_from("<IIII", ind_bytes, 0)
    offs = list(struct.unpack_from(f"<{blocks}I", ind_bytes, 16)) + [len(cmp_bytes)]
    out = b"".join(zlib.decompress(cmp_bytes[offs[i] : offs[i + 1]]) for i in range(blocks))
    if len(out) != n:
        raise ValueError(f"cmp unwrap size mismatch: {len(out)} != {n}")
    return out


def _pack_frame(recs: list[bytes], per: int) -> tuple[bytes, list[tuple[int, int, int]]]:
    parts: list[bytes] = []
    blocks: list[tuple[int, int, int]] = []
    st = 0
    for i in range(0, len(recs), per):
        plain = b"".join(recs[i : i + per])
        c = zlib.compress(plain, 6)
        if len(c) % 4:
            c += b"\x00" * (4 - (len(c) % 4))
        blocks.append((st, len(c) // 2, len(plain) // 2))
        parts.append(c)
        st += len(c) // 2
    return b"".join(parts), blocks


def _tail_table(blocks: list[tuple[int, int, int]], per: int) -> bytes:
    buf = bytearray(4 + 12 * len(blocks) + 4)
    struct.pack_into(">HH", buf, 0, per, 0)
    for idx, b in enumerate(blocks):
        struct.pack_into(">III", buf, 4 + 12 * idx, *b)
    return bytes(buf)


def _read_frame_blocks(raw: bytes, base: int, tail: int) -> list[bytes]:
    out = bytearray()
    o = tail + 4
    while o + 12 <= len(raw):
        st, cw, _uw = struct.unpack_from(">III", raw, o)
        if cw == 0:
            break
        out.extend(zlib.decompress(raw[base + 2 * st : base + 2 * st + 2 * cw]))
        o += 12
    return _split_len_records(bytes(out))


def _split_len_records(raw: bytes, mask: int = 0x3FF) -> list[bytes]:
    out: list[bytes] = []
    pos = 0
    while pos + 2 <= len(raw):
        w0 = struct.unpack_from(">H", raw, pos)[0]
        n = (w0 & mask) * 2
        if n == 0:
            break
        out.append(raw[pos : pos + n])
        pos += n
    return out


# ---------------------------------------------------------------------------
# Pure-stdlib letter trie builder & walker (compatible with addre_io/point_io)
# ---------------------------------------------------------------------------

def _build_trie(keys: list[tuple[bytes, int, int]], cr: int, kw: int, recw: int) -> tuple[bytes, int]:
    """Build Clarion big-endian letter trie from sorted ``(key, first_idx, count)``."""
    pad = b"\x00" * (cr - 8 - kw)
    cnt_len = cr - 8 - kw

    def enc_entry(ptr: int, sz_words: int, ch: bytes, cnt: int) -> bytes:
        assert len(ch) == kw
        return struct.pack(">IH", ptr, sz_words) + b"\x00\x00" + ch + cnt.to_bytes(cnt_len, "big")

    def build_node(items: list[tuple[bytes, int, int]], depth: int) -> tuple[list[tuple[bytes, bytes, int, list | None]], int]:
        own_first, own_cnt = 0, 0
        groups: dict[bytes, list[tuple[bytes, int, int]]] = {}
        for k, idx, cnt in items:
            if len(k) == depth:
                own_first, own_cnt = idx, cnt
            else:
                ch = k[depth : depth + kw]
                groups.setdefault(ch, []).append((k, idx, cnt))
        children = []
        for ch in sorted(groups):
            sub = groups[ch]
            if len(sub) == 1 and len(sub[0][0]) == depth + kw:
                children.append((ch, None, sub[0][1], sub[0][2]))
            else:
                children.append((ch, sub, 0, 0))
        return (children, own_first, own_cnt)

    # Flatten BFS so child offsets are strictly valid from node_start
    nodes: list[tuple[list, int, int, bool]] = []  # (entries_meta, own_first, own_cnt, is_root)

    def add_sub(items: list[tuple[bytes, int, int]], depth: int, is_root: bool) -> int:
        children, own_first, own_cnt = build_node(items, depth)
        nid = len(nodes)
        entries = []
        nodes.append((entries, own_first, own_cnt, is_root))
        for ch, sub, idx, cnt in children:
            if sub is None:
                entries.append((ch, None, idx, cnt))
            else:
                cid = add_sub(sub, depth + kw, False)
                entries.append((ch, cid, 0, 0))
        return nid

    add_sub(sorted(keys, key=lambda x: x[0]), 0, True)

    offsets = [0] * len(nodes)
    sizes = [0] * len(nodes)
    pos = 0
    for i, (entries, _of, _oc, _is_root) in enumerate(nodes):
        offsets[i] = pos
        sz = (len(entries) + 1) * cr
        sizes[i] = sz
        pos += sz

    out = bytearray()
    for i, (entries, own_first, own_cnt, is_root) in enumerate(nodes):
        for ch, cid, idx, cnt in entries:
            if cid is None:
                out.extend(enc_entry(idx * recw, 0, ch, cnt))
            else:
                out.extend(enc_entry(offsets[cid] // 2, sizes[cid] // 2, ch, 0))
        if is_root:
            out.extend(enc_entry(0, 0, b"\xff" * kw, 0))
        else:
            out.extend(enc_entry(own_first * recw, 0, b"\xff" * kw, own_cnt))
    return bytes(out), sizes[0] // 2


def _walk_trie(d: bytes, base: int, cr: int, kw: int, recw: int) -> list[tuple[bytes, int, int]]:
    cnt_len = cr - 8 - kw

    def crec(o: int) -> tuple[int, int, bytes, int]:
        return (
            struct.unpack_from(">I", d, o)[0],
            struct.unpack_from(">H", d, o + 4)[0],
            d[o + 8 : o + 8 + kw],
            int.from_bytes(d[o + 8 + kw : o + cr], "big"),
        )

    o = base
    root = []
    while d[o + 8 : o + 8 + kw] != b"\xff" * kw:
        root.append(crec(o))
        o += cr
    keys: list[tuple[bytes, int, int]] = []
    stack = [(c, b"") for c in root]
    while stack:
        c, pfx = stack.pop()
        k = pfx + c[2]
        if c[1] == 0:
            keys.append((k, c[0] // recw, c[3]))
            continue
        fo = base + c[0] * 2
        n = c[1] * 2 // cr - 1
        own_cnt = int.from_bytes(d[fo + n * cr + 8 + kw : fo + (n + 1) * cr], "big")
        if own_cnt:
            keys.append((k, struct.unpack_from(">I", d, fo + n * cr)[0] // recw, own_cnt))
        for i in range(n):
            stack.append((crec(fo + i * cr), k))
    keys.sort()
    return keys


# ---------------------------------------------------------------------------
# A. QY8 REFER002/POINT*.DAT (EV Charging Stations) & REFER002/COORD001.DAT
# ---------------------------------------------------------------------------

def encode_ev_facility(
    name: bytes,
    levels: tuple[int, ...],
    detail: int,
    lat_w: int,
    lon_w: int,
    xw: int,
    y: int,
    info_idx: int,
    address: bytes = b"",
    arrival: int = 0,
    parking: int = 0,
    flags: int = 0x0C,
) -> bytes:
    nm = _even(name)
    ad = _even(address)
    body = (
        struct.pack(">HHHHHI", lat_w, lon_w, xw, y, 0, info_idx)
        + bytes([len(levels), 1, 1, 1, len(nm) // 2, len(ad) // 2, 1, 1])
        + struct.pack(f">{len(levels)}H", *levels)
        + struct.pack(">HHH", EV_CATEGORY, 0xFFFF, detail)
        + nm
        + ad
        + struct.pack(">HH", arrival, parking)
    )
    total = 2 + len(body)
    assert total % 2 == 0 and (total // 2) < 0x400, (name, total)
    return struct.pack(">H", (flags << 11) | (total // 2)) + body


def parse_ev_facility(rec: bytes) -> dict:
    w0 = struct.unpack_from(">H", rec, 0)[0]
    lat_w, lon_w, xw, y, _z, info_idx = struct.unpack_from(">HHHHHI", rec, 2)
    nl, c_w, s_w, d_w, nm_w, ad_w, arr_w, pk_w = rec[16:24]
    assert (c_w, s_w, d_w, arr_w, pk_w) == (1, 1, 1, 1, 1), rec[:24].hex()
    o = 24
    levels = struct.unpack_from(f">{nl}H", rec, o)
    o += 2 * nl
    cat, sub, detail = struct.unpack_from(">HHH", rec, o)
    assert (cat, sub) == (EV_CATEGORY, 0xFFFF), (cat, sub)
    o += 6
    name = _strip_pad(rec[o : o + 2 * nm_w])
    o += 2 * nm_w
    address = _strip_pad(rec[o : o + 2 * ad_w])
    o += 2 * ad_w
    arrival, parking = struct.unpack_from(">HH", rec, o)
    assert o + 4 == len(rec), (o + 4, len(rec))
    return {
        "flags": w0 >> 11,
        "lat_w": lat_w,
        "lon_w": lon_w,
        "xw": xw,
        "y": y,
        "info_idx": info_idx,
        "levels": levels,
        "detail": detail,
        "name": name,
        "address": address,
        "arrival": arrival,
        "parking": parking,
    }


def encode_ev_info(
    phone: bytes = b"",
    extended: bytes = b"",
    installed: bytes = b"",
    limitation: bytes = b"",
    capacity: bytes = b"\x00\x00",
    plug: bytes = b"\x00\x00\x00\x00\x00\x00",
    image: bytes = b"\x00\x00",
) -> bytes:
    fields = [_even(x) for x in (phone, extended, installed, limitation, capacity, plug, image)]
    body = bytes(len(x) // 2 for x in fields) + b"\xff" + b"".join(fields)
    total = 2 + len(body)
    assert total % 2 == 0
    return struct.pack(">H", total // 2) + body


def parse_ev_info(rec: bytes) -> dict:
    assert struct.unpack_from(">H", rec, 0)[0] * 2 == len(rec)
    assert rec[9] == 0xFF, rec[:12].hex()
    o = 10
    keys = ("phone", "extended", "installed", "limitation", "capacity", "plug", "image")
    out: dict = {}
    for k, w in zip(keys, rec[2:9]):
        val = rec[o : o + 2 * w]
        o += 2 * w
        if k in ("phone", "extended", "installed", "limitation"):
            val = _strip_pad(val)
        out[k] = val
    assert o == len(rec)
    return out


def encode_ev_plug(quick: int, normal: int) -> bytes:
    pairs: list[tuple[int, int]] = []
    if quick > 0:
        pairs.append((0x0601, min(99, quick)))
    if normal > 0:
        pairs.append((0x8694, min(99, normal)))
    if not pairs:
        pairs.append((0x8694, 1))
    out = struct.pack(">H", len(pairs))
    for code, qty in pairs:
        out += struct.pack(">HH", code, qty)
    out += b"\x00\x00"
    return out


def build_ev_nearby(items: list[dict]) -> tuple[bytes, int]:
    """Build QY8 26-byte leaf spatial tree for REFER002/POINT*.DAT.

    Each item: dict with ``fac_idx``, ``lat_w``, ``lon_w``, ``xw``, ``y``,
    ``detail``, ``w9``, ``w10``, ``w11``, ``w12``, ``name``.
    Returns ``(tree_bytes, nl1)``.
    """
    tree: dict[tuple[int, int], dict[tuple[int, int], dict[tuple[int, int], list[dict]]]] = {}
    for it in items:
        la, lo = it["lat_w"], it["lon_w"]
        tree.setdefault((la & L1_MASK, lo & L1_MASK), {}).setdefault(
            (la & L2_MASK, lo & L2_MASK), {}
        ).setdefault((la, lo), []).append(it)

    blocks: list[list] = []

    def add_internal(keys: list[tuple[int, int]], parent: int | None) -> int:
        blocks.append([[[la, lo] for la, lo in keys], parent, 16])
        return len(blocks) - 1

    def add_leaf(group: list[dict], parent: int) -> int:
        rows = sorted(group, key=lambda t: (t["xw"] & 0x7FF, t["y"] & 0x7FF, t["name"], t["fac_idx"]))
        recs = [
            struct.pack(
                ">HIHHHHH5H",
                EV_LEAF_W,
                t["fac_idx"],
                0,
                0,
                0x0119,
                ((EV_LANG >> 5) << 15) | (t["xw"] & 0x7FFF),
                ((EV_LANG & 0x1F) << 11) | (t["y"] & 0x7FF),
                t["detail"],
                t["w9"],
                t["w10"],
                t["w11"],
                t["w12"],
            )
            for t in rows
        ]
        blocks.append([recs, parent, 2 * EV_LEAF_W])
        return len(blocks) - 1

    l1 = add_internal(sorted(tree), None)
    for e1, k1 in zip(blocks[l1][0], sorted(tree)):
        l2 = add_internal(sorted(tree[k1]), l1)
        e1.append(l2)
        for e2, k2 in zip(blocks[l2][0], sorted(tree[k1])):
            l3 = add_internal(sorted(tree[k1][k2]), l2)
            e2.append(l3)
            for e3, k3 in zip(blocks[l3][0], sorted(tree[k1][k2])):
                e3.append(add_leaf(tree[k1][k2][k3], l3))

    at: list[int] = []
    pos = 0
    for entries, _parent, width in blocks:
        at.append(pos)
        block_sz = width * len(entries) + 10
        rem = block_sz % ALIGN
        pos += block_sz + ((ALIGN - rem) if rem else 0)

    out = bytearray()
    for entries, parent, _width in blocks:
        for e in entries:
            if isinstance(e, list):
                la, lo, child = e
                kids, width = blocks[child][0], blocks[child][2] // 2
                out.extend(struct.pack(">HIHHHHH", 8, at[child] // 2, width * len(kids) + 5, la, lo, 0, 0))
            else:
                out.extend(e)
        out.extend(struct.pack(">HHHI", 5, 0xFFFF, 0xFFFF, 0xFFFFFFFF if parent is None else at[parent] // 2))
        _pad_align(out)
    return bytes(out), len(blocks[l1][0])


def read_ev_qy8(raw: bytes) -> dict:
    df_off = unaddr(struct.unpack_from(">I", raw, 0x800 + 6 * 7)[0])
    df = raw[df_off : df_off + 0x300]
    fac_base = unaddr(struct.unpack_from(">I", df, 0x24)[0])
    fac_tail = unaddr(struct.unpack_from(">I", df, 0x226)[0])
    inf_base = unaddr(struct.unpack_from(">I", df, 0x128)[0])
    inf_tail = unaddr(struct.unpack_from(">I", df, 0x242)[0])
    facs = _read_frame_blocks(raw, fac_base, fac_tail)
    infs = _read_frame_blocks(raw, inf_base, inf_tail)

    nb_hdr = unaddr(struct.unpack_from(">I", raw, 0x800 + 6 * 15)[0])
    nb_base = unaddr(struct.unpack_from(">I", raw, nb_hdr + 2)[0])
    nl1 = (struct.unpack_from(">H", raw, nb_hdr + 0x0E)[0] - 5) // 8
    leaves: list[dict] = []

    def walk_nb(off: int, n: int, depth: int) -> None:
        for i in range(n):
            w = struct.unpack_from(">HIHHHHH", raw, off + 16 * i)
            child = nb_base + 2 * w[1]
            if depth < 3:
                walk_nb(child, (w[2] - 5) // 8, depth + 1)
            else:
                cnt = (w[2] - 5) // EV_LEAF_W
                for j in range(cnt):
                    lo = child + 2 * EV_LEAF_W * j
                    _lw, fidx, _z0, _z1, _cat, xp, yp, detail, w9, w10, w11, w12 = struct.unpack_from(
                        ">HIHHHHH5H", raw, lo
                    )
                    leaves.append(
                        {
                            "fac_idx": fidx,
                            "lat_w": w[3],
                            "lon_w": w[4],
                            "xw": xp & 0x7FFF,
                            "y": yp & 0x7FF,
                            "detail": detail,
                            "w9": w9,
                            "w10": w10,
                            "w11": w11,
                            "w12": w12,
                        }
                    )

    walk_nb(nb_base, nl1, 1)
    return {
        "prefix": raw[:0x1000],
        "df": df,
        "nb_hdr": raw[nb_hdr : nb_hdr + ALIGN],
        "facs": facs,
        "infs": infs,
        "leaves": leaves,
    }


def assemble_ev_qy8(
    prefix: bytes,
    df_tmpl: bytes,
    nb_hdr_tmpl: bytes,
    fac_recs: list[bytes],
    inf_recs: list[bytes],
    nb_items: list[dict],
) -> bytes:
    out = bytearray(prefix)
    # Slot 7: def region at 0x1000 (0x300 bytes)
    dfr = len(out)
    assert dfr == 0x1000
    df = bytearray(df_tmpl)
    out.extend(df)

    # FACILITY frame
    fac_off = len(out)
    fac_blob, fac_blocks = _pack_frame(fac_recs, EV_FAC_PER)
    out.extend(fac_blob)
    _pad_align(out)

    # INFORMATION frame
    inf_off = len(out)
    inf_blob, inf_blocks = _pack_frame(inf_recs, EV_INF_PER)
    out.extend(inf_blob)
    _pad_align(out)

    # Tail tables
    fac_tail_off = len(out)
    out.extend(_tail_table(fac_blocks, EV_FAC_PER))
    _pad_align(out)

    inf_tail_off = len(out)
    out.extend(_tail_table(inf_blocks, EV_INF_PER))
    _pad_align(out)

    # Nearby frame header + 3-level tree
    nb_hdr_off = len(out)
    nb_tree_off = nb_hdr_off + ALIGN
    tree_bytes, nl1 = build_ev_nearby(nb_items)
    nb_hdr = bytearray(nb_hdr_tmpl)
    struct.pack_into(">I", nb_hdr, 2, addr(nb_tree_off))
    struct.pack_into(">I", nb_hdr, 6, len(tree_bytes) // 2)
    struct.pack_into(">H", nb_hdr, 0x0E, 8 * nl1 + 5)
    struct.pack_into(">H", nb_hdr, 0x10, 0x8C00)
    struct.pack_into(">H", nb_hdr, 0x12, EV_LEAF_W)
    out.extend(nb_hdr)
    out.extend(tree_bytes)

    # Update slot table & definition region pointers
    struct.pack_into(">IH", out, 0x800 + 6 * 7, addr(dfr), 3)
    struct.pack_into(">IH", out, 0x800 + 6 * 15, addr(nb_hdr_off), 1)
    struct.pack_into(">II", out, dfr + 0x24, addr(fac_off), len(fac_blob) // 2)
    struct.pack_into(">II", out, dfr + 0x128, addr(inf_off), len(inf_blob) // 2)
    struct.pack_into(">I", out, dfr + 0x226, addr(fac_tail_off))
    struct.pack_into(">I", out, dfr + 0x242, addr(inf_tail_off))
    struct.pack_into(">H", out, dfr + 0x30, max((len(r) // 2 for r in fac_recs), default=0))
    return bytes(out)


def update_coord001_bbox(coord_raw: bytes, ordinal: int, fac_recs: list[bytes]) -> bytes:
    out = bytearray(coord_raw)
    n_co = struct.unpack_from(">H", out, 0x1004)[0]
    target_bit = ordinal - 1
    lats = [struct.unpack_from(">H", r, 2)[0] for r in fac_recs]
    lons = [struct.unpack_from(">H", r, 4)[0] for r in fac_recs]
    if not lats:
        return bytes(out)
    for i in range(n_co):
        o = 0x100A + i * 18
        mask = int.from_bytes(out[o : o + 10], "big")
        if mask & (1 << (79 - target_bit)):
            struct.pack_into(">4H", out, o + 10, min(lats), min(lons), max(lats), max(lons))
            return bytes(out)
    raise ValueError(f"ordinal {ordinal} not found in COORD001.DAT")


# ---------------------------------------------------------------------------
# B. QY8 REFER001/FRWAY*.DAT (Motorway Entrances/Exits)
# ---------------------------------------------------------------------------

def _frway_key_text(number: bytes) -> bytes:
    return bytes(c if chr(c).isalnum() else 0x20 for c in number)


def _frway_route_keys(numbers: list[bytes]) -> dict[bytes, bytes]:
    out: dict[bytes, bytes] = {}
    for n in numbers:
        others = [m for m in numbers if m != n]
        out[n] = next((n[:i] for i in range(1, len(n)) if not any(m.startswith(n[:i]) for m in others)), n)
    return out


def encode_frway_route(number: bytes, levels: tuple[int, ...], first: int, count: int) -> bytes:
    nm = _even(number)
    body = (
        struct.pack(">IH", first, count)
        + bytes([len(levels), len(nm) // 2])
        + struct.pack(f">{len(levels)}H", *levels)
        + nm
    )
    total = 2 + len(body)
    return struct.pack(">H", (0x14 << 11) | (total // 2)) + body


def parse_frway_route(r: bytes) -> dict:
    first, count = struct.unpack_from(">IH", r, 2)
    nl, nmw = r[8], r[9]
    levels = struct.unpack_from(f">{nl}H", r, 10)
    num = _strip_pad(r[10 + 2 * nl : 10 + 2 * nl + 2 * nmw])
    return {"number": num, "levels": levels, "first": first, "count": count}


def encode_frway_ramp(
    name: bytes,
    levels: tuple[int, ...],
    attr: int,
    index: int,
    lat_w: int,
    lon_w: int,
    xw: int,
    y: int,
    refs: tuple[tuple[int, int, int], ...],
    glat: int | None = None,
    glon: int | None = None,
    first: bool = False,
) -> bytes:
    nm = _even(name)
    ref_b = b"".join(struct.pack(">BBH", *r) for r in refs)
    body = (
        struct.pack(">HHHH", lat_w, lon_w, xw, y)
        + bytes([(4 + len(ref_b)) // 2, 0])
        + struct.pack(">HH", lat_w if glat is None else glat, lon_w if glon is None else glon)
        + ref_b
        + bytes([len(levels), 1, 1, len(nm) // 2])
        + struct.pack(f">{len(levels)}H", *levels)
        + struct.pack(">HH", attr, index)
        + nm
    )
    flags = 0x0C if first else 0x0D
    total = 2 + len(body)
    assert (total // 2) < 0x800, (name, total)
    return struct.pack(">H", (flags << 11) | (total // 2)) + body


def parse_frway_ramp(r: bytes) -> dict:
    lat_w, lon_w, xw, y = struct.unpack_from(">4H", r, 2)
    nref = (r[10] * 2 - 4) // 4
    glat, glon = struct.unpack_from(">HH", r, 12)
    refs = tuple((r[16 + 4 * i], r[17 + 4 * i], struct.unpack_from(">H", r, 18 + 4 * i)[0]) for i in range(nref))
    o = 16 + 4 * nref
    nl, c1, c2, nmw = r[o : o + 4]
    assert (c1, c2) == (1, 1), r[o : o + 4].hex()
    o += 4
    levels = struct.unpack_from(f">{nl}H", r, o)
    o += 2 * nl
    attr, index = struct.unpack_from(">HH", r, o)
    o += 4
    name = _strip_pad(r[o : o + 2 * nmw])
    assert o + 2 * nmw == len(r), (o + 2 * nmw, len(r))
    return {
        "name": name,
        "levels": levels,
        "attr": attr,
        "index": index,
        "lat_w": lat_w,
        "lon_w": lon_w,
        "xw": xw,
        "y": y,
        "glat": glat,
        "glon": glon,
        "refs": refs,
        "first": (r[0] >> 3) == 0x0C,
    }


def read_frway_qy8(raw: bytes) -> dict:
    dfr = unaddr(struct.unpack_from(">I", raw, 0x800 + 6 * 7)[0])
    df = raw[dfr : dfr + 0x200]
    rt_base = unaddr(struct.unpack_from(">I", df, 0x24)[0])
    mn_base = unaddr(struct.unpack_from(">I", df, 0x82)[0])
    rt_tail = unaddr(struct.unpack_from(">I", df, 0x11A)[0])
    mn_tail = unaddr(struct.unpack_from(">I", df, 0x13A)[0])
    rt_recs = _read_frame_blocks(raw, rt_base, rt_tail)
    mn_recs = _read_frame_blocks(raw, mn_base, mn_tail)
    routes = []
    for r in rt_recs:
        pr = parse_frway_route(r)
        ramps = [parse_frway_ramp(m) for m in mn_recs[pr["first"] : pr["first"] + pr["count"]]]
        routes.append((pr["number"], ramps))
    return {
        "prefix": raw[:FRWAY_TRIE_AT],
        "df": df,
        "routes": routes,
        "route_recs": rt_recs,
        "main_recs": mn_recs,
    }


def assemble_frway_qy8(prefix: bytes, df_tmpl: bytes, routes: list[tuple[bytes, list[dict]]]) -> bytes:
    routes_s = sorted(routes, key=lambda x: x[0])
    key_map = _frway_route_keys([_frway_key_text(n) for n, _ in routes_s])
    keys: list[tuple[bytes, int, int]] = []
    rows: list[bytes] = []
    rt_recs: list[bytes] = []
    mn_recs: list[bytes] = []
    for i, (num, ramps) in enumerate(routes_s):
        if not ramps:
            continue
        lv = tuple(ramps[0]["levels"])
        keys.append((key_map[_frway_key_text(num)], len(rows), 1))
        lv_pad = lv + (0xFFFF,) * (5 - len(lv))
        rows.append(struct.pack(">5HHHI", *lv_pad, 0xFFFF, 0, len(rt_recs)))
        rt_recs.append(encode_frway_route(num, lv, len(mn_recs), len(ramps)))
        for j, rm in enumerate(ramps):
            mn_recs.append(
                encode_frway_ramp(
                    rm["name"],
                    rm["levels"],
                    rm["attr"],
                    j,
                    rm["lat_w"],
                    rm["lon_w"],
                    rm["xw"],
                    rm["y"],
                    rm["refs"],
                    rm.get("glat"),
                    rm.get("glon"),
                    first=(j == 0),
                )
            )
    keys.sort(key=lambda x: x[0])
    node, first = _build_trie(keys, FRWAY_CR, FRWAY_KW, FRWAY_ROW_W)

    out = bytearray(prefix)
    struct.pack_into(">I", out, 0x1006, len(node) // 2)
    struct.pack_into(">H", out, 0x100E, first)
    struct.pack_into(">I", out, 0x1016, len(rows) * FRWAY_ROW_W)
    out.extend(node)
    _pad_align(out)

    rows_off = len(out)
    struct.pack_into(">I", out, 0x1012, addr(rows_off))
    out.extend(b"".join(rows))
    _pad_align(out)

    dfr = len(out)
    df = bytearray(df_tmpl)
    out.extend(df)

    rt_off = len(out)
    rt_blob, rt_blocks = _pack_frame(rt_recs, FRWAY_ROUTE_PER)
    out.extend(rt_blob)
    _pad_align(out)

    mn_off = len(out)
    mn_blob, mn_blocks = _pack_frame(mn_recs, FRWAY_MAIN_PER)
    out.extend(mn_blob)
    _pad_align(out)

    rt_tail_off = len(out)
    out.extend(_tail_table(rt_blocks, FRWAY_ROUTE_PER))
    _pad_align(out)

    mn_tail_off = len(out)
    out.extend(_tail_table(mn_blocks, FRWAY_MAIN_PER))
    _pad_align(out)

    struct.pack_into(">IH", out, 0x800 + 6 * 7, addr(dfr), 2)
    struct.pack_into(">II", out, dfr + 0x24, addr(rt_off), len(rt_blob) // 2)
    struct.pack_into(">II", out, dfr + 0x82, addr(mn_off), len(mn_blob) // 2)
    struct.pack_into(">I", out, dfr + 0x11A, addr(rt_tail_off))
    struct.pack_into(">I", out, dfr + 0x13A, addr(mn_tail_off))
    struct.pack_into(">H", out, dfr + 0x30, max((len(r) // 2 for r in rt_recs), default=0))
    struct.pack_into(">H", out, dfr + 0x8E, max((len(r) // 2 for r in mn_recs), default=0))
    struct.pack_into(">H", out, dfr + 0x90, 2 * max((r[10] for r in mn_recs), default=0) + 10)
    return bytes(out)


# ---------------------------------------------------------------------------
# C. QY8 REFER001/ZCODE*.DAT (Multi-record Postcode Merge)
# ---------------------------------------------------------------------------

def read_zcode_map(raw: bytes) -> tuple[bytes, dict[bytes, list[tuple[int, ...]]]]:
    off = unaddr(struct.unpack_from(">I", raw, 0x1012)[0])
    keys = _walk_trie(raw, ZCODE_TRIE_AT, ZCODE_CR, ZCODE_KW, ZCODE_REC_W)
    mapping: dict[bytes, list[tuple[int, ...]]] = {}
    for k, idx, cnt in keys:
        lads: list[tuple[int, ...]] = []
        for j in range(cnt):
            o = off + (idx + j) * ZCODE_REC
            hw = struct.unpack_from(">7H", raw, o)
            end = hw.index(0xFFFF) if 0xFFFF in hw else 7
            lads.append(tuple(hw[:end]))
        mapping[k] = lads
    return raw[:ZCODE_TRIE_AT], mapping


def assemble_zcode_map(prefix: bytes, mapping: dict[bytes, list[tuple[int, ...]]]) -> bytes:
    keys: list[tuple[bytes, int, int]] = []
    recs: list[bytes] = []
    for k in sorted(mapping):
        lads = sorted(set(mapping[k]))
        if not lads:
            continue
        keys.append((k, len(recs), len(lads)))
        for lv in lads:
            body = struct.pack(f">{len(lv)}H", *lv)
            rec = body + b"\xff" * (ZCODE_REC - 2 - len(body)) + b"\x00\x00"
            recs.append(rec)
    node, first = _build_trie(keys, ZCODE_CR, ZCODE_KW, ZCODE_REC_W)
    out = bytearray(prefix)
    out[0x1032] = ZCODE_CR // 2
    out[0x1033] = ZCODE_KW
    struct.pack_into(">I", out, 0x1006, len(node) // 2)
    struct.pack_into(">H", out, 0x100E, first)
    struct.pack_into(">I", out, 0x1016, len(recs) * ZCODE_REC_W)
    struct.pack_into(">H", out, 0x101A, ZCODE_REC_W)
    out.extend(node)
    _pad_align(out)
    struct.pack_into(">I", out, 0x1012, addr(len(out)))
    out.extend(b"".join(recs))
    _pad_align(out)
    return bytes(out)


# ---------------------------------------------------------------------------
# D. Expanded Portuguese POI classifier matching stock QY8 POINT027 categories
# ---------------------------------------------------------------------------

PT_FUEL_BRANDS = {
    "GALP": 400,
    "REPSOL": 400,
    "PRIO": 400,
    "CEPSA": 400,
    "BP": 403,
    "AUCHAN": 408,
    "SHELL": 414,
    "CARREFOUR": 417,
    "TOTAL": 420,
    "TOTALENERGIES": 420,
    "E.LECLERC": 426,
    "E. LECLERC": 426,
    "INTERMARCHE": 446,
    "INTERMARCHÉ": 446,
    "ALVES BANDEIRA": 400,
    "REDE ENERGIA": 400,
    "PETROPRIX": 400,
    "PLENOIL": 400,
}

PT_CUISINES = {
    "african": 901, "american": 902, "steak_house": 902, "grill": 902, "bbq": 902,
    "chinese": 905, "burger": 906, "sandwich": 906, "kebab": 906, "chicken": 906,
    "french": 907, "german": 908, "greek": 909, "italian": 910, "pizza": 910,
    "japanese": 911, "sushi": 911, "indian": 912, "international": 913,
    "mexican": 914, "brazilian": 914, "seafood": 915, "fish": 915,
    "spanish": 916, "tapas": 916, "turkish": 918, "vegetarian": 919, "vegan": 919,
    "vietnamese": 920, "thai": 920, "asian": 921, "portuguese": 923, "regional": 923,
}

PT_HOTEL_CHAINS = {
    "BEST WESTERN": 3501, "AC": 3502, "COURTYARD": 3504, "CROWNE PLAZA": 3505,
    "HILTON": 3511, "HOLIDAY INN": 3512, "INTERCONTINENTAL": 3515, "B&B": 3516,
    "MARRIOTT": 3517, "QUALITY INN": 3519, "RADISSON": 3520, "RAMADA": 3521,
    "SHERATON": 3526, "TRAVELODGE": 3528, "IBIS": 3550, "MERCURE": 3570,
    "NOVOTEL": 3578, "SOFITEL": 3601, "HYATT": 3619,
}

PT_AMENITY_CAT = {
    "parking": 4,
    "parking_entrance": 4,
    "tourist_info": 7,
    "theatre": 9,
    "hospital": 11,
    "police": 12,
    "townhall": 13,
    "bank": 14,
    "ferry_terminal": 15,
    "community_centre": 16,
    "university": 22,
    "college": 22,
    "bus_station": 26,
    "atm": 34,
    "courthouse": 39,
    "cinema": 47,
    "nightclub": 49,
    "school": 51,
    "kindergarten": 51,
    "bar": 69,
    "pub": 69,
    "clinic": 70,
    "doctors": 70,
    "dentist": 70,
    "post_office": 71,
    "pharmacy": 72,
    "place_of_worship": 73,
    "embassy": 74,
}


def classify_pt_poi(tags: dict[str, str]) -> tuple[int, int] | None:
    """Map OSM tags to stock 2018 QY8 POINT027 ``(category, subcategory)``."""
    a = tags.get("amenity", "")
    t = tags.get("tourism", "")
    s = tags.get("shop", "")
    h = tags.get("highway", "")
    l = tags.get("leisure", "")
    if a == "fuel":
        b = (tags.get("brand") or tags.get("operator") or tags.get("name") or "").upper().strip()
        sub = PT_FUEL_BRANDS.get(b) or next(
            (code for nm, code in PT_FUEL_BRANDS.items() if b.startswith(nm + " ")), 400
        )
        return 2, sub
    if a in ("restaurant", "cafe"):
        c = (tags.get("cuisine") or "").lower().split(";")[0].strip()
        return 6, PT_CUISINES.get(c, 923 if a == "restaurant" else 924)
    if a == "fast_food":
        return 6, 906
    if t in ("hotel", "motel", "guest_house", "hostel"):
        b = (tags.get("brand") or "").upper().strip()
        sub = PT_HOTEL_CHAINS.get(b) or next(
            (code for nm, code in PT_HOTEL_CHAINS.items() if b.startswith(nm + " ")), 3500
        )
        return (5, sub) if t in ("hotel", "motel") else (76, 0xFFFF)
    if t == "information":
        return 7, 0xFFFF
    if t == "museum":
        return 8, 0xFFFF
    if t in ("attraction", "viewpoint", "monument", "castle"):
        return 41, 0xFFFF
    if tags.get("historic") in ("castle", "monument", "memorial", "archaeological_site"):
        return 41, 0xFFFF
    if a == "hospital" or tags.get("healthcare") == "hospital":
        return 11, 0xFFFF
    if h in ("rest_area", "services"):
        return 30, 0xFFFF
    if a in PT_AMENITY_CAT:
        return PT_AMENITY_CAT[a], 0xFFFF
    if s in ("supermarket", "convenience"):
        return 35, 0xFFFF
    if s in ("mall", "department_store"):
        return 20, 0xFFFF
    if s == "car":
        return 43, 0xFFFF
    if s == "car_repair":
        return 65, 0xFFFF
    if s:
        return 78, 0xFFFF
    if tags.get("railway") == "station" and tags.get("station") not in ("subway", "light_rail"):
        return 24, 0xFFFF
    if tags.get("aeroway") == "aerodrome":
        return 25, 0xFFFF
    if l == "golf_course":
        return 33, 0xFFFF
    if l == "marina":
        return 37, 0xFFFF
    if l in ("sports_centre", "stadium", "fitness_centre"):
        return 50, 0xFFFF
    return None


def _norm_postcode(raw: str) -> list[str]:
    digits = "".join(ch for ch in raw if ch.isdigit())
    if len(digits) == 7:
        return [digits, digits[:4]]
    if len(digits) == 4:
        return [digits]
    return []


# ---------------------------------------------------------------------------
# WSL2/osm2clarion runtime helpers (lazy imports so --selftest is pure stdlib)
# ---------------------------------------------------------------------------

def _init_osm2clarion(o2c_dir: Path) -> None:
    tools = str(o2c_dir / "tools")
    addr_dir = str(o2c_dir / "tools" / "addr")
    for p in (tools, addr_dir):
        if p not in sys.path:
            sys.path.insert(0, p)


class _SpatialLadder:
    """Nearest-neighbour ladder lookup backed by stock POINT027 records."""

    def __init__(self, coords_levels: list[tuple[float, float, tuple[int, ...]]]) -> None:
        self.grid: dict[tuple[int, int], list[tuple[float, float, tuple[int, ...]]]] = {}
        for lat, lon, lv in coords_levels:
            self.grid.setdefault((int(lat * 20), int(lon * 20)), []).append((lat, lon, lv))

    def nearest(self, lat: float, lon: float) -> tuple[int, ...]:
        gy, gx = int(lat * 20), int(lon * 20)
        best_d = 1e9
        best_lv: tuple[int, ...] = (26, 10, 6, 35)
        for rad in (1, 3, 8, 20):
            found = False
            for dy in range(-rad, rad + 1):
                for dx in range(-rad, rad + 1):
                    for la, lo, lv in self.grid.get((gy + dy, gx + dx), ()):
                        d = (la - lat) ** 2 + (lo - lon) ** 2
                        if d < best_d:
                            best_d = d
                            best_lv = lv
                            found = True
            if found:
                return best_lv
        return best_lv


def _snap_to_road(
    tile_recs: dict,
    la: int,
    lo: int,
    x: int,
    y: int,
    lat: float,
    poi_point_mod,
    clarion_bg_mod,
    code_rc_fn,
    search_neighbors: bool = True,
) -> tuple[tuple, int, int, int, int] | None:
    """Snap ``(la, lo, x, y)`` to nearest road link in its own parcel or 8 neighbours.

    Returns ``(refs, fx, fy, glat, glon)`` or ``None`` if no road link exists.
    """
    res = poi_point_mod.facility_refs(tile_recs, la, lo, x, y, lat, None, "")
    if res is not None:
        refs, (fx, fy) = res
        return refs, max(0, min(2047, round(fx))), max(0, min(2047, round(fy))), la, lo
    if not search_neighbors:
        return None
    rc = code_rc_fn(la, lo)
    if rc is None:
        return None
    mx, my = poi_point_mod.parcel_metres(lat)
    best = None
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if dr == 0 and dc == 0:
                continue
            nla, nlo = clarion_bg_mod.parcel_code(1, rc[0] + dr, rc[1] + dc)
            rec = tile_recs.get((nla, nlo))
            if rec is None:
                continue
            nx = x - 2048 * dc
            ny = y - 2048 * dr
            nres = poi_point_mod.nearest_link_refs(rec[0], rec[1], nx, ny, lat)
            if nres is None:
                continue
            nrefs, (fx, fy) = nres
            dist = math.hypot((fx - nx) * mx, (fy - ny) * my)
            if best is None or dist < best[0]:
                best = (dist, nrefs, max(0, min(2047, round(fx))), max(0, min(2047, round(fy))), nla, nlo)
    if best is None:
        return None
    return best[1], best[2], best[3], best[4], best[5]


def _dist_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    k = math.cos(math.radians((lat1 + lat2) / 2.0))
    return 111320.0 * math.hypot(lat1 - lat2, (lon1 - lon2) * k)


def _load_stock_ladders(stock_point_raw: bytes, point_io_mod) -> _SpatialLadder:
    pt = point_io_mod.Point(stock_point_raw)
    pts: list[tuple[float, float, tuple[int, ...]]] = []
    for nr in pt.names:
        p = point_io_mod.parse_name_record(nr)
        la, lo = _parcel_latlon(p["lat"], p["lon"], p["x"], p["y"])
        if p["levels"]:
            pts.append((la, lo, tuple(p["levels"])))
    return _SpatialLadder(pts)


def cmd_ev_check(args) -> int:
    raw = args.stock_ev.read_bytes()
    parsed = read_ev_qy8(raw)
    facs = [parse_ev_facility(r) for r in parsed["facs"]]
    infs = [parse_ev_info(r) for r in parsed["infs"]]
    re_facs = [
        encode_ev_facility(
            f["name"], f["levels"], f["detail"], f["lat_w"], f["lon_w"], f["xw"], f["y"],
            f["info_idx"], f["address"], f["arrival"], f["parking"], f["flags"],
        )
        for f in facs
    ]
    re_infs = [
        encode_ev_info(
            i["phone"], i["extended"], i["installed"], i["limitation"],
            i["capacity"], i["plug"], i["image"],
        )
        for i in infs
    ]
    assert re_facs == parsed["facs"], "EV FACILITY round-trip mismatch"
    assert re_infs == parsed["infs"], "EV INFORMATION round-trip mismatch"
    nb_items = [
        dict(lf, name=facs[lf["fac_idx"]]["name"]) for lf in parsed["leaves"]
    ]
    rebuilt = assemble_ev_qy8(parsed["prefix"], parsed["df"], parsed["nb_hdr"], re_facs, re_infs, nb_items)
    reparsed = read_ev_qy8(rebuilt)
    assert len(reparsed["facs"]) == len(parsed["facs"])
    assert len(reparsed["infs"]) == len(parsed["infs"])
    assert len(reparsed["leaves"]) == len(parsed["leaves"])
    print(f"EV ROUNDTRIP OK: facs={len(facs)} infs={len(infs)} leaves={len(reparsed['leaves'])} size={len(rebuilt)} B (stock={len(raw)} B)")
    return 0


def cmd_ev_build(args) -> int:
    _init_osm2clarion(args.o2c)
    import point_io  # type: ignore

    stock_ev = read_ev_qy8(args.stock_ev.read_bytes())
    ladders = _load_stock_ladders(args.stock_point.read_bytes(), point_io)
    lon0, lat0, lon1, lat1 = (float(x) for x in args.bbox.split(","))

    fac_recs: list[bytes] = []
    inf_recs: list[bytes] = []
    nb_items: list[dict] = []

    # Keep stock stations outside mainland Portugal bbox (Madeira/Azores)
    old_facs = [parse_ev_facility(r) for r in stock_ev["facs"]]
    old_infs = [parse_ev_info(r) for r in stock_ev["infs"]]
    kept_outside = 0
    for idx, f in enumerate(old_facs):
        la, lo = _parcel_latlon(f["lat_w"], f["lon_w"], f["xw"], f["y"])
        if not (lat0 <= la <= lat1 and lon0 <= lo <= lon1):
            new_idx = len(fac_recs)
            inf = old_infs[f["info_idx"]]
            inf_idx = len(inf_recs)
            fac_recs.append(
                encode_ev_facility(
                    f["name"], f["levels"], f["detail"], f["lat_w"], f["lon_w"], f["xw"], f["y"],
                    inf_idx, f["address"], f["arrival"], f["parking"], f["flags"],
                )
            )
            inf_recs.append(
                encode_ev_info(
                    inf["phone"], inf["extended"], inf["installed"], inf["limitation"],
                    inf["capacity"], inf["plug"], inf["image"],
                )
            )
            plug = inf["plug"]
            has_q = b"\x06\x01" in plug
            has_n = (b"\x86\x94" in plug) or (b"\x86\xff" in plug)
            w10 = 0x20 if (has_q and not has_n) else (0x24 if (has_q and has_n) else 0x04)
            nb_items.append(
                {
                    "fac_idx": new_idx,
                    "lat_w": f["lat_w"],
                    "lon_w": f["lon_w"],
                    "xw": f["xw"],
                    "y": f["y"],
                    "detail": f["detail"],
                    "w9": 0x017F,
                    "w10": w10,
                    "w11": 0xC000,
                    "w12": 0x0020 if has_q else 0x0010,
                    "name": f["name"],
                }
            )
            kept_outside += 1

    stations = json.loads(args.ev_json.read_text(encoding="utf-8"))
    added = 0
    for st in stations:
        la, lo = float(st["lat"]), float(st["lon"])
        q = int(st.get("quick") or 0)
        n = int(st.get("normal") or 0)
        if q == 0 and n == 0:
            n = 1
        detail = 0x0215 if (q and n) else (0x0205 if q else 0x0211)
        nm_str = (st.get("name") or "POSTO DE CARREGAMENTO").upper().strip()[:46]
        ad_str = ""
        if st.get("street"):
            ad_str = (f"{st.get('housenumber', '')}@{st['street']}").upper().strip()[:46]
        nm_b = nm_str.encode("utf-8", "ignore")
        ad_b = ad_str.encode("utf-8", "ignore")
        lat_w, lon_w, x, y = _parcel_point(la, lo)
        xw = 0x0800 | x
        lv = ladders.nearest(la, lo)
        if len(lv) < 4:
            lv = lv + (0xFFFF,) * (4 - len(lv))
        lv = lv[:4]
        phone_b = (st.get("phone") or "").encode("ascii", "ignore")[:24]
        if q and n:
            ext = b"1 3;3 3;@;*;$12;&1;!;%;?;#"
        elif q:
            ext = b"1 3;@;*;$12;&1;!;%;?;#"
        else:
            ext = b"3 3;@;*;$12;&1;!;%;?;#"
        new_idx = len(fac_recs)
        inf_idx = len(inf_recs)
        fac_recs.append(
            encode_ev_facility(nm_b, lv, detail, lat_w, lon_w, xw, y, inf_idx, ad_b, 0, 0, 0x0C)
        )
        inf_recs.append(
            encode_ev_info(phone_b, ext, nm_b, b"", b"\x00\x00", encode_ev_plug(q, n), b"\x00\x00")
        )
        w10 = (0x20 if q else 0) | (0x04 if n else 0)
        nb_items.append(
            {
                "fac_idx": new_idx,
                "lat_w": lat_w,
                "lon_w": lon_w,
                "xw": xw,
                "y": y,
                "detail": detail,
                "w9": 0x017F,
                "w10": w10,
                "w11": 0xC000,
                "w12": 0x0020,
                "name": nm_b,
            }
        )
        added += 1

    out_bytes = assemble_ev_qy8(stock_ev["prefix"], stock_ev["df"], stock_ev["nb_hdr"], fac_recs, inf_recs, nb_items)
    check = read_ev_qy8(out_bytes)
    assert len(check["facs"]) == len(fac_recs) and len(check["leaves"]) == len(nb_items)
    out_r2 = args.out_dir / "REFER002"
    out_r2.mkdir(parents=True, exist_ok=True)
    (out_r2 / "POINT027.DAT").write_bytes(out_bytes)
    coord_out = update_coord001_bbox(args.stock_coord.read_bytes(), 27, fac_recs)
    (out_r2 / "COORD001.DAT").write_bytes(coord_out)
    print(f"EV BUILD OK: kept_outside={kept_outside} osm_added={added} total={len(fac_recs)} size={len(out_bytes)} B")
    return 0


def cmd_frway_check(args) -> int:
    raw = _unwrap_cmp(args.stock_cmp.read_bytes(), args.stock_ind.read_bytes())
    fw = read_frway_qy8(raw)
    rebuilt = assemble_frway_qy8(fw["prefix"], fw["df"], fw["routes"])
    fw2 = read_frway_qy8(rebuilt)
    assert len(fw2["routes"]) == len(fw["routes"]) and len(fw["routes"]) > 0
    n_r1 = sum(len(r[1]) for r in fw["routes"])
    n_r2 = sum(len(r[1]) for r in fw2["routes"])
    assert n_r1 == n_r2 and n_r1 > 0
    print(f"FRWAY ROUNDTRIP OK: routes={len(fw['routes'])} ramps={n_r1} size={len(rebuilt)} B (stock={len(raw)} B)")
    return 0


def cmd_frway_build(args) -> int:
    _init_osm2clarion(args.o2c)
    import clarion_bg  # type: ignore
    import poi_point  # type: ignore
    import point_io  # type: ignore
    from addr_resolve import code_rc  # type: ignore
    import build_frway  # type: ignore

    raw = _unwrap_cmp(args.stock_cmp.read_bytes(), args.stock_ind.read_bytes())
    fw = read_frway_qy8(raw)
    ladders = _load_stock_ladders(args.stock_point.read_bytes(), point_io)
    lon0, lat0, lon1, lat1 = (float(x) for x in args.bbox.split(","))

    tile_recs = poi_point.road_tile_records([str(t) for t in args.tiles]) if args.tiles else None
    ramps_json = json.loads(args.frway_json.read_text(encoding="utf-8"))

    way_map: dict[int, set] = {}
    if args.shapes and tile_recs is not None:
        want_ways = {int(rm["way"]) for rm in ramps_json if rm.get("way") is not None}
        sidecars = [json.loads(Path(s).read_text(encoding="utf-8")) for s in args.shapes]
        way_map = build_frway.way_links(sidecars, want_ways)

    by_route: dict[bytes, list[dict]] = collections.defaultdict(list)
    kept_outside = 0
    for rnum, rlist in fw["routes"]:
        for rm in rlist:
            la, lo = _parcel_latlon(rm["lat_w"], rm["lon_w"], rm["xw"] & 0x7FF, rm["y"])
            if not (lat0 <= la <= lat1 and lon0 <= lo <= lon1):
                by_route[rnum].append(rm)
                kept_outside += 1

    seen_twins: dict[tuple[bytes, int, bytes], list[tuple[float, float]]] = collections.defaultdict(list)
    snapped_way = 0
    snapped_near = 0
    skipped_no_road = 0
    skipped_twin = 0

    for rm in ramps_json:
        route_s = (rm.get("route") or "").upper().strip()
        name_s = " ".join((rm.get("name") or "").upper().split())[:40]
        if not route_s or not name_s:
            continue
        la, lo = float(rm["lat"]), float(rm["lon"])
        if not (lat0 <= la <= lat1 and lon0 <= lo <= lat1):
            continue
        rnum = route_s.encode("utf-8", "ignore")
        name_b = name_s.encode("utf-8", "ignore")
        kind_i = 1 if rm.get("kind") == "entrance" else 0
        tkey = (rnum, kind_i, name_b)
        if any(_dist_m(la, lo, pla, plo) < 300.0 for pla, plo in seen_twins[tkey]):
            skipped_twin += 1
            continue

        lat_w, lon_w, x, y = _parcel_point(la, lo)
        glat, glon = lat_w, lon_w
        refs = None
        if tile_recs is not None:
            way_id = rm.get("way")
            if way_id is not None and int(way_id) in way_map:
                res = build_frway.link_points(tile_recs, lat_w, lon_w, x, y, la, way_map[int(way_id)])
                if res is not None:
                    refs, code = res
                    glat, glon = code[0], code[1]
                    snapped_way += 1
            if refs is None:
                sres = _snap_to_road(tile_recs, lat_w, lon_w, x, y, la, poi_point, clarion_bg, code_rc, True)
                if sres is not None:
                    refs, _fx, _fy, glat, glon = sres
                    snapped_near += 1
            if refs is None:
                skipped_no_road += 1
                continue
        else:
            skipped_no_road += 1
            continue

        seen_twins[tkey].append((la, lo))
        lv = ladders.nearest(la, lo)
        if len(lv) > 4:
            lv = lv[:4]
        attr = FRWAY_ENTRANCE if kind_i else FRWAY_EXIT
        by_route[rnum].append(
            {
                "name": name_b,
                "levels": lv,
                "attr": attr,
                "lat_w": lat_w,
                "lon_w": lon_w,
                "xw": 0x0800 | x,
                "y": y,
                "glat": glat,
                "glon": glon,
                "refs": refs,
            }
        )

    routes = sorted(by_route.items(), key=lambda kv: kv[0])
    for _rn, lst in routes:
        lst.sort(key=lambda x: (x["lat_w"], x["lon_w"], x["name"]))
    out_plain = assemble_frway_qy8(fw["prefix"], fw["df"], routes)
    check = read_frway_qy8(out_plain)
    n_ramps = sum(len(r[1]) for r in check["routes"])
    cmp_b, ind_b = _wrap_cmp(out_plain)
    out_r1 = args.out_dir / "REFER001"
    out_r1.mkdir(parents=True, exist_ok=True)
    (out_r1 / "FRWAY027.DAT.cmp").write_bytes(cmp_b)
    (out_r1 / "FRWAY027.DAT.ind").write_bytes(ind_b)
    print(
        f"FRWAY BUILD OK: routes={len(routes)} ramps={n_ramps} "
        f"(kept_outside={kept_outside}, snapped_way={snapped_way}, snapped_near={snapped_near}, "
        f"skipped_twin={skipped_twin}, skipped_no_road={skipped_no_road}) "
        f"plain={len(out_plain)} B cmp={len(cmp_b)} B"
    )
    return 0


def cmd_zcode_build(args) -> int:
    _init_osm2clarion(args.o2c)
    import osmium  # type: ignore
    import point_io  # type: ignore

    raw = _unwrap_cmp(args.stock_cmp.read_bytes(), args.stock_ind.read_bytes())
    prefix, mapping = read_zcode_map(raw)
    orig_keys = len(mapping)
    orig_recs = sum(len(v) for v in mapping.values())
    ladders = _load_stock_ladders(args.stock_point.read_bytes(), point_io)
    lon0, lat0, lon1, lat1 = (float(x) for x in args.bbox.split(","))

    found: dict[str, tuple[float, float]] = {}

    class PostcodeHandler(osmium.SimpleHandler):
        def node(self, n):
            pc = n.tags.get("addr:postcode")
            if not pc or not n.location.valid():
                return
            la, lo = n.location.lat, n.location.lon
            if lat0 <= la <= lat1 and lon0 <= lo <= lon1:
                for code in _norm_postcode(pc):
                    found.setdefault(code, (la, lo))

    PostcodeHandler().apply_file(str(args.pbf))

    added_keys = 0
    for code, (la, lo) in found.items():
        kb = code.encode("ascii")
        if kb not in mapping:
            mapping[kb] = [ladders.nearest(la, lo)[:4]]
            added_keys += 1

    out_plain = assemble_zcode_map(prefix, mapping)
    _p2, m2 = read_zcode_map(out_plain)
    assert len(m2) == len(mapping)
    cmp_b, ind_b = _wrap_cmp(out_plain)
    out_r1 = args.out_dir / "REFER001"
    out_r1.mkdir(parents=True, exist_ok=True)
    (out_r1 / "ZCODE027.DAT.cmp").write_bytes(cmp_b)
    (out_r1 / "ZCODE027.DAT.ind").write_bytes(ind_b)
    total_recs = sum(len(v) for v in m2.values())
    print(f"ZCODE BUILD OK: stock_keys={orig_keys} ({orig_recs} recs) osm_new_keys={added_keys} total_keys={len(m2)} ({total_recs} recs) cmp={len(cmp_b)} B")
    return 0


def cmd_poi_build(args) -> int:
    _init_osm2clarion(args.o2c)
    import osmium  # type: ignore
    import point_io  # type: ignore
    import poi_point  # type: ignore
    import shapely  # type: ignore
    from shapely import wkb  # type: ignore

    boundary = wkb.loads(args.boundary.read_bytes())
    shapely.prepare(boundary)

    raw = _unwrap_cmp(args.stock_cmp.read_bytes(), args.stock_ind.read_bytes())
    pt = point_io.Point(raw)
    ladders = _SpatialLadder([])
    settlement_names: list[bytes] = []
    kept_outside_names: list[bytes] = []
    lon0, lat0, lon1, lat1 = (float(x) for x in args.bbox.split(","))

    for nr in pt.names:
        p = point_io.parse_name_record(nr)
        la, lo = _parcel_latlon(p["lat"], p["lon"], p["x"], p["y"])
        if p["levels"]:
            ladders.grid.setdefault((int(la * 20), int(lo * 20)), []).append((la, lo, tuple(p["levels"])))
        if p["category"] == 31:
            settlement_names.append(nr)
        elif not shapely.contains_xy(boundary, lo, la):
            kept_outside_names.append(nr)

    # Extract POIs from OSM inside mainland Portugal boundary
    extracted: list[dict] = []
    seen_key: set[tuple[int, str, int, int]] = set()

    def handle_obj(tags, lat: float, lon: float) -> None:
        if not (lat0 <= lat <= lat1 and lon0 <= lon <= lon1):
            return
        cat_sub = classify_pt_poi(tags)
        if cat_sub is None:
            return
        cat, sub = cat_sub
        name = tags.get("name") or (tags.get("brand") if cat in (2, 14, 34, 35, 71, 72) else None)
        if not name:
            return
        # Keep printable Latin/ASCII characters (preserving PT accents like Ã, Ç, É)
        # while dropping non-Latin scripts (Cyrillic/Greek/CJK) that break narrow_key.
        name_latin = "".join(ch for ch in name if ord(ch) <= 0x024F)
        name_u = " ".join(name_latin.upper().split())[:46]
        if not name_u:
            return
        dk = (cat, name_u, int(lat * 2000), int(lon * 2000))
        if dk in seen_key:
            return
        seen_key.add(dk)
        if not shapely.contains_xy(boundary, lon, lat):
            return
        extracted.append({"cat": cat, "sub": sub, "name": name_u, "lat": lat, "lon": lon})

    _POI_TAG_KEYS = ("amenity", "tourism", "shop", "highway", "leisure", "historic", "railway", "aeroway", "healthcare")

    class PoiHandler(osmium.SimpleHandler):
        def node(self, n):
            if n.location.valid() and n.tags and any(k in n.tags for k in _POI_TAG_KEYS):
                t = {k: v for k, v in n.tags}
                handle_obj(t, n.location.lat, n.location.lon)

        def way(self, w):
            if w.tags and any(k in w.tags for k in _POI_TAG_KEYS):
                t = {k: v for k, v in w.tags}
                if classify_pt_poi(t) is None:
                    return
                # Use first valid node as fast centroid proxy
                for nd in w.nodes:
                    if nd.location.valid():
                        handle_obj(t, nd.location.lat, nd.location.lon)
                        break

    PoiHandler().apply_file(str(args.pbf), locations=True)
    print(f"POI extracted from OSM: {len(extracted)} facilities; kept settlements={len(settlement_names)} outside={len(kept_outside_names)}", flush=True)

    # Build facility name records, data records, trie keys, and search frames
    # using osm2clarion's point_io / poi_point conventions.
    import addre_io  # type: ignore
    import clarion_bg  # type: ignore
    from addr_resolve import code_rc  # type: ignore

    tile_recs = poi_point.road_tile_records([str(t) for t in args.tiles]) if args.tiles else None
    adm_lang = args.adm_lang
    hits: dict[bytes, list[tuple[int, int, bytes]]] = {}

    # Re-snap mainland stock settlements (cat=31) to 2026 OSM road links while keeping position.
    new_names: list[bytes] = []
    settlements_resnapped = 0
    settlements_unsnapped = 0
    for nr in settlement_names:
        p_rec = point_io.parse_name_record(nr)
        sla, slo = _parcel_latlon(p_rec["lat"], p_rec["lon"], p_rec["x"], p_rec["y"])
        if tile_recs is not None and shapely.contains_xy(boundary, slo, sla):
            sres = _snap_to_road(
                tile_recs, p_rec["lat"], p_rec["lon"], p_rec["x"], p_rec["y"], sla,
                poi_point, clarion_bg, code_rc, True,
            )
            if sres is not None:
                refs, _fx, _fy, glat, glon = sres
                nr = point_io.name_record(
                    p_rec["name"], p_rec["levels"], pt.nlevel, 31, p_rec["subcategory"],
                    lat=p_rec["lat"], lon=p_rec["lon"], x=p_rec["x"], y=p_rec["y"],
                    glat=glat, glon=glon, address=p_rec["address"], house=p_rec["house"],
                    items=p_rec["items"], refs=refs, tel_idx=p_rec["tel_idx"], flags=p_rec["flags"],
                )
                settlements_resnapped += 1
            else:
                settlements_unsnapped += 1
        new_names.append(nr)

    new_names.extend(kept_outside_names)
    kept_set_count = len(new_names)
    tels: list[bytes] = list(pt.tels)

    def _ascii_word_keys(name: str) -> list[tuple[bytes, bool]]:
        out_k: list[tuple[bytes, bool]] = []
        for u, later in poi_point.word_keys(name, pt.kw, None):
            if u and all(b == 0 for i in range(0, len(u), pt.kw) for b in u[i + 1 : i + pt.kw]):
                out_k.append((u, later))
        return out_k

    # Index kept settlements and outside facilities into trie hits
    for new_i, nr in enumerate(new_names):
        p_rec = point_io.parse_name_record(nr)
        for u, later in _ascii_word_keys(p_rec["name"]):
            fl = 0x4000 if later else 0
            hits.setdefault(u, []).append(
                (
                    fl,
                    new_i,
                    point_io.data_record(
                        p_rec["levels"], pt.nlevel, new_i, p_rec["category"], p_rec["subcategory"],
                        lat=p_rec["lat"], lon=p_rec["lon"], x=p_rec["x"], y=p_rec["y"],
                        lang=point_io.LANG_LOCAL, flags=fl, data_id=new_i + 1,
                    ),
                )
            )
    print(f"POI settlements resnapped={settlements_resnapped} unsnapped={settlements_unsnapped}", flush=True)

    next_id = kept_set_count + 1
    snapped_own = 0
    snapped_nbr = 0
    skipped_no_road = 0
    for item in extracted:
        la, lo, y, x = addre_io.parcel_point(item["lat"], item["lon"])
        glat, glon = la, lo
        if tile_recs is not None:
            sres = _snap_to_road(
                tile_recs, la, lo, x, y, item["lat"],
                poi_point, clarion_bg, code_rc, True,
            )
            if sres is None:
                skipped_no_road += 1
                continue
            refs, fx, fy, glat, glon = sres
            if (glat, glon) == (la, lo):
                x, y = fx, fy
                snapped_own += 1
            else:
                snapped_nbr += 1
        else:
            skipped_no_road += 1
            continue
        item_keys = _ascii_word_keys(item["name"])
        if not item_keys:
            skipped_no_road += 1
            continue
        idx = len(new_names)
        lv = ladders.nearest(item["lat"], item["lon"])
        if len(lv) > pt.nlevel:
            lv = lv[: pt.nlevel]
        new_names.append(
            point_io.name_record(
                item["name"], lv, pt.nlevel, item["cat"], item["sub"],
                lat=la, lon=lo, x=x, y=y, glat=glat, glon=glon, refs=refs,
            )
        )
        for u, later in item_keys:
            fl = 0x4000 if later else 0
            hits.setdefault(u, []).append(
                (
                    fl,
                    idx,
                    point_io.data_record(
                        lv, pt.nlevel, idx, item["cat"], item["sub"],
                        lat=la, lon=lo, x=x, y=y, lang=point_io.LANG_LOCAL, flags=fl, data_id=next_id,
                    ),
                )
            )
        next_id += 1
    print(f"POI snapping done: own={snapped_own} nbr={snapped_nbr} skipped={skipped_no_road} total_names={len(new_names)}", flush=True)

    keys: list[tuple[bytes, int, int]] = []
    recs: list[bytes] = []
    for u in sorted(hits):
        hs = sorted(hits[u], key=lambda h: h[:2])
        keys.append((u, len(recs), len(hs)))
        recs.extend(h[2] for h in hs)

    base_out, _nb, _tb = point_io.assemble(
        pt.prefix, pt.df, keys, recs, new_names, tels, pt.cr, pt.kw, pt.area, pt.nlevel
    )
    out_plain, cats = poi_point.add_frames(base_out, new_names, keys, recs, None, adm_lang)
    pt2 = point_io.Point(out_plain)
    assert len(pt2.names) == len(new_names), (len(pt2.names), len(new_names))
    cmp_b, ind_b = _wrap_cmp(out_plain)
    out_r1 = args.out_dir / "REFER001"
    out_r1.mkdir(parents=True, exist_ok=True)
    (out_r1 / "POINT027.DAT.cmp").write_bytes(cmp_b)
    (out_r1 / "POINT027.DAT.ind").write_bytes(ind_b)
    print(
        f"POI BUILD OK: names={len(new_names)} (kept_settlements+outside={kept_set_count}, "
        f"settlements_resnapped={settlements_resnapped}, settlements_unsnapped={settlements_unsnapped}, "
        f"osm_own={snapped_own}, osm_nbr={snapped_nbr}, skipped_no_road={skipped_no_road}) "
        f"adm_lang={adm_lang} cats={len(cats)} keys={len(keys)} "
        f"plain={len(out_plain)} B cmp={len(cmp_b)} B"
    )
    return 0


def _iter_coords(obj):
    if isinstance(obj, (list, tuple)) and obj:
        if isinstance(obj[0], (int, float)):
            yield float(obj[0]), float(obj[1])
        else:
            for item in obj:
                yield from _iter_coords(item)


def _geojson_bbox(geom: dict) -> tuple[float, float, float, float] | None:
    xs_min = ys_min = float("inf")
    xs_max = ys_max = float("-inf")
    found = False
    for x, y in _iter_coords(geom.get("coordinates") or ()):
        found = True
        if x < xs_min:
            xs_min = x
        if x > xs_max:
            xs_max = x
        if y < ys_min:
            ys_min = y
        if y > ys_max:
            ys_max = y
    return (xs_min, ys_min, xs_max, ys_max) if found else None


def _road_bbox(nodes: list) -> tuple[float, float, float, float] | None:
    xs_min = ys_min = float("inf")
    xs_max = ys_max = float("-inf")
    found = False
    for x, y in nodes:
        found = True
        if x < xs_min:
            xs_min = x
        if x > xs_max:
            xs_max = x
        if y < ys_min:
            ys_min = y
        if y > ys_max:
            ys_max = y
    return (xs_min, ys_min, xs_max, ys_max) if found else None


def _boxes_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])


def _cell_chunk_bbox(cells: list[tuple[int, int, int, int]]) -> tuple[float, float, float, float]:
    cis = [my * 8 + r for my, r, _mx, _c in cells]
    cjs = [mx * 8 + c for _my, _r, mx, c in cells]
    return (min(cjs) / 8.0 - 924.0, min(cis) / 12.0, (max(cjs) + 1) / 8.0 - 924.0, (max(cis) + 1) / 12.0)


def cmd_house_build(args) -> int:
    _init_osm2clarion(args.o2c)
    import house_encode  # type: ignore
    import shapely  # type: ignore
    from shapely import wkb  # type: ignore
    from shapely.geometry import box  # type: ignore

    work = args.work
    work.mkdir(parents=True, exist_ok=True)
    out_h = args.out_dir / "HOUSE001"
    out_h.mkdir(parents=True, exist_ok=True)
    py = sys.executable
    tools = args.o2c / "tools"
    coast = work / "coast.json"
    if not coast.exists():
        subprocess.run([py, str(tools / "extract_coast.py"), str(args.pbf), str(coast)], check=True)
    pop_json = work / "populated.json"
    if not pop_json.exists():
        subprocess.run(
            [
                py, str(tools / "extract_landuse.py"), str(args.pbf), str(pop_json),
                "--bbox", args.bbox, "--populated", "--kinds", "populated_landuse,place",
            ],
            check=True,
        )
    lon0, lat0, lon1, lat1 = (float(x) for x in args.bbox.split(","))
    all_cells = house_encode.box_cells(lon0, lat0, lon1, lat1)
    boundary = wkb.loads(args.boundary.read_bytes())
    shapely.prepare(boundary)
    # Filter to cells inside mainland Portugal boundary
    pt_cells = [
        c for c in all_cells
        if boundary.intersects(box(*house_encode.cell_geo(*c)[:2], house_encode.cell_geo(*c)[0] + house_encode.cell_geo(*c)[2], house_encode.cell_geo(*c)[1] + house_encode.cell_geo(*c)[3]))
    ]
    pop_cells = sorted(house_encode.populated_cells(str(pop_json), pt_cells, 400, 100))
    print(f"HOUSE cells: total_box={len(all_cells)} in_PT={len(pt_cells)} populated={len(pop_cells)}", flush=True)
    cells_json = work / "cells.json"
    cells_json.write_text(json.dumps([list(c) for c in pop_cells]), encoding="utf-8")

    # Assign each populated cell to exactly one extraction band (with padded extraction bbox
    # so no cell is sliced on a band border, while reusing existing landuse_south.json).
    band_defs = [
        ("south", lat0, 38.4, 38.4),
        ("lisbon", 38.3, 39.35, 39.25),
        ("center", 39.15, 40.8, 40.75),
        ("north", 40.65, max(lat1, 42.25), 90.0),
    ]
    remaining = list(pop_cells)
    band_cells: list[tuple[str, float, float, list[tuple[int, int, int, int]]]] = []
    for bname, bla0, bla1, max_top in band_defs:
        owned = [c for c in remaining if (c[0] * 8 + c[1] + 1) / 12.0 <= max_top]
        remaining = [c for c in remaining if (c[0] * 8 + c[1] + 1) / 12.0 > max_top]
        band_cells.append((bname, bla0, bla1, owned))
    assert not remaining and sum(len(x[3]) for x in band_cells) == len(pop_cells)

    # Load roads.json ONCE, keeping only ways with highway classes drawn by house_encode.
    print(f"HOUSE loading roads from {args.roads}...", flush=True)
    width_cls = set(house_encode.WIDTH)
    raw_roads = json.loads(args.roads.read_text(encoding="utf-8"))
    roads_idx: list[tuple[tuple[float, float, float, float], dict]] = []
    for w in raw_roads:
        if w.get("hw") in width_cls and len(w.get("nodes") or ()) >= 2:
            rb = _road_bbox(w["nodes"])
            if rb is not None:
                roads_idx.append((rb, w))
    del raw_roads
    print(f"HOUSE roads indexed: {len(roads_idx)} drawable ways", flush=True)

    pad = 0.01
    max_buildings = 25000

    def split_chunk(
        cid: str,
        ccells: list[tuple[int, int, int, int]],
        bfeats: list[tuple[tuple[float, float, float, float], str, dict]],
        step: int,
    ):
        cbbox = _cell_chunk_bbox(ccells)
        pbbox = (cbbox[0] - pad, cbbox[1] - pad, cbbox[2] + pad, cbbox[3] + pad)
        sub_feats = [f for f in bfeats if _boxes_overlap(f[0], pbbox)]
        bcount = sum(1 for f in sub_feats if f[1] == "building")
        if bcount > max_buildings and step > 1:
            nstep = step // 2
            groups: dict[tuple[int, int], list[tuple[int, int, int, int]]] = collections.defaultdict(list)
            for c in ccells:
                groups[((c[0] * 8 + c[1]) // nstep, (c[2] * 8 + c[3]) // nstep)].append(c)
            for (gi, gj), gcells in sorted(groups.items()):
                yield from split_chunk(f"{cid}_{gi}_{gj}", gcells, sub_feats, nstep)
        else:
            yield cid, cbbox, pbbox, ccells, sub_feats, bcount

    chunk_lu = work / "_chunk_lu.json"
    chunk_roads = work / "_chunk_roads.json"
    chunk_cells = work / "_chunk_cells.json"
    done_chunks = 0

    for bname, bla0, bla1, owned in band_cells:
        if not owned:
            continue
        bb = f"{lon0},{bla0},{lon1},{bla1}"
        lu = work / f"landuse_{bname}.json"
        if not lu.exists():
            print(f"HOUSE extracting {bname} ({bb}) for {len(owned)} cells...", flush=True)
            subprocess.run(
                [py, str(tools / "extract_landuse.py"), str(args.pbf), str(lu), "--bbox", bb, "--buildings"],
                check=True,
            )
        print(f"HOUSE loading {lu.name} ({len(owned)} cells)...", flush=True)
        fc = json.loads(lu.read_text(encoding="utf-8"))
        bfeats: list[tuple[tuple[float, float, float, float], str, dict]] = []
        for feat in fc.get("features", ()):
            fb = _geojson_bbox(feat.get("geometry") or {})
            if fb is not None:
                bfeats.append((fb, (feat.get("properties") or {}).get("kind", ""), feat))
        del fc

        groups4: dict[tuple[int, int], list[tuple[int, int, int, int]]] = collections.defaultdict(list)
        for c in owned:
            groups4[((c[0] * 8 + c[1]) // 4, (c[2] * 8 + c[3]) // 4)].append(c)
        print(f"HOUSE band {bname}: {len(bfeats)} features across {len(groups4)} coarse 4x4 chunks", flush=True)

        for (gi, gj), gcells in sorted(groups4.items()):
            for cid, cbbox, pbbox, ccells, cfeats, bcount in split_chunk(f"{bname}_{gi}_{gj}", gcells, bfeats, 4):
                stats_path = work / f"stats_{cid}.json"
                if stats_path.exists():
                    continue
                if not cfeats:
                    stats_path.write_text("[]", encoding="utf-8")
                    continue
                croads = [w for rb, w in roads_idx if _boxes_overlap(rb, pbbox)]
                chunk_lu.write_text(json.dumps({"type": "FeatureCollection", "features": [f[2] for f in cfeats]}), encoding="utf-8")
                chunk_roads.write_text(json.dumps(croads), encoding="utf-8")
                chunk_cells.write_text(json.dumps([list(c) for c in ccells]), encoding="utf-8")
                cbb = f"{cbbox[0]:.6f},{cbbox[1]:.6f},{cbbox[2]:.6f},{cbbox[3]:.6f}"
                print(
                    f"HOUSE chunk {cid}: cells={len(ccells)} feats={len(cfeats)} buildings={bcount} roads={len(croads)} bbox={cbb}",
                    flush=True,
                )
                subprocess.run(
                    [
                        py, str(tools / "house_encode.py"), str(chunk_lu), str(out_h),
                        "--template", str(args.template), "--bbox", cbb,
                        "--roads", str(chunk_roads), "--coast", str(coast),
                        "--dense", "1000", "--cells", str(chunk_cells),
                        "--jobs", str(args.jobs),
                        "--stats", str(stats_path),
                    ],
                    check=True,
                )
                for tmp in (chunk_lu, chunk_roads, chunk_cells):
                    if tmp.exists():
                        tmp.unlink()
                done_chunks += 1
        del bfeats

    files = sorted(out_h.glob("B*.DAT"))
    total_b = sum(f.stat().st_size for f in files)
    print(f"HOUSE BUILD OK: chunks_run={done_chunks} files={len(files)} total={total_b / 1e6:.2f} MB", flush=True)
    return 0


# ---------------------------------------------------------------------------
# Pure-stdlib selftest
# ---------------------------------------------------------------------------

def run_selftest() -> int:
    passed = 0

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal passed
        if not cond:
            raise AssertionError(f"FAIL {name}: {detail}")
        passed += 1

    # 1. Parcel coordinate round-trip & known Clarion codes (Lisbon + Reykjavik)
    lw, lo_w, xw, y = _parcel_point(38.7223, -9.1393)
    la2, lo2 = _parcel_latlon(lw, lo_w, xw, y)
    check("parcel_rt", abs(la2 - 38.7223) < 1e-4 and abs(lo2 - (-9.1393)) < 1e-4, f"{la2},{lo2}")
    check("parcel_lisbon_exact", (lw, lo_w) == (0x9D0E, 0xC96F), f"{hex(lw)},{hex(lo_w)}")
    rlw, rlo, _, _ = _parcel_point(64.1466, -21.9426)
    check("parcel_reykjavik_exact", (rlw, rlo) == (0xB01F, 0xC30D), f"{hex(rlw)},{hex(rlo)}")

    # 2. EV FACILITY + INFORMATION + assemble round-trip
    pfx = bytearray(0x1000)
    df = bytearray(0x300)
    nb_hdr = bytearray(0x100)
    nb_hdr[0:2] = b"\xff\xff"
    f0 = encode_ev_facility(b"POSTO LISBOA", (26, 10, 6, 35), 0x0215, lw, lo_w, 0x0800 | xw, y, 0, b"10@AV DA LIBERDADE")
    pf0 = parse_ev_facility(f0)
    check("ev_fac_rt", pf0["name"] == b"POSTO LISBOA" and pf0["detail"] == 0x0215 and pf0["address"] == b"10@AV DA LIBERDADE" and bool(pf0["xw"] & 0x0800))
    i0 = encode_ev_info(b"+351210000000", b"1 3;3 3;", b"POSTO LISBOA", b"", b"\x00\x00", encode_ev_plug(1, 2), b"\x00\x00")
    pi0 = parse_ev_info(i0)
    check("ev_inf_rt", pi0["phone"] == b"+351210000000" and pi0["plug"] == encode_ev_plug(1, 2))
    nb_items = [{"fac_idx": 0, "lat_w": lw, "lon_w": lo_w, "xw": 0x0800 | xw, "y": y, "detail": 0x0215, "w9": 0x17F, "w10": 0x24, "w11": 0xC000, "w12": 0x20, "name": b"POSTO LISBOA"}]
    ev_bin = assemble_ev_qy8(bytes(pfx), bytes(df), bytes(nb_hdr), [f0], [i0], nb_items)
    ev_back = read_ev_qy8(ev_bin)
    check("ev_assemble_rt", len(ev_back["facs"]) == 1 and len(ev_back["infs"]) == 1 and len(ev_back["leaves"]) == 1)

    # 3. FRWAY route + ramp + assemble round-trip
    fw_pfx = bytearray(FRWAY_TRIE_AT)
    fw_df = bytearray(0x200)
    rm = {"name": b"SAIDA 1", "levels": (26, 10, 6, 35), "attr": FRWAY_EXIT, "lat_w": lw, "lon_w": lo_w, "xw": xw, "y": y, "refs": ((2, 64, 1), (3, 64, 2))}
    fw_bin = assemble_frway_qy8(bytes(fw_pfx), bytes(fw_df), [(b"A1", [rm]), (b"A2", [rm])])
    fw_back = read_frway_qy8(fw_bin)
    check("frway_assemble_rt", len(fw_back["routes"]) == 2 and fw_back["routes"][0][1][0]["name"] == b"SAIDA 1")

    # 4. ZCODE multi-record trie merge round-trip
    zc_pfx = bytearray(ZCODE_TRIE_AT)
    zc_map = {b"1000": [(26, 10, 6, 35), (26, 10, 6, 36)], b"1000001": [(26, 10, 6, 35)], b"4000": [(26, 13, 12, 1)]}
    zc_bin = assemble_zcode_map(bytes(zc_pfx), zc_map)
    _, zc_back = read_zcode_map(zc_bin)
    check("zcode_rt", zc_back == zc_map, str(zc_back))

    # 5. Portuguese POI classifier + postcode normalization
    check("poi_galp", classify_pt_poi({"amenity": "fuel", "brand": "Galp"}) == (2, 400))
    check("poi_bp", classify_pt_poi({"amenity": "fuel", "brand": "BP Portugal"}) == (2, 403))
    check("poi_pharm", classify_pt_poi({"amenity": "pharmacy"}) == (72, 0xFFFF))
    check("pc_norm", _norm_postcode("1000-001") == ["1000001", "1000"])

    # 6. COORD001 bbox update
    co = bytearray(0x1300)
    struct.pack_into(">H", co, 0x1004, 1)
    co[0x100A:0x1014] = (1 << (79 - 26)).to_bytes(10, "big")
    co2 = update_coord001_bbox(bytes(co), 27, [f0])
    check("coord_update", struct.unpack_from(">4H", co2, 0x100A + 10) == (lw, lo_w, lw, lo_w))

    # 7. House chunk bbox helpers
    gb = _geojson_bbox({"type": "Polygon", "coordinates": [[[-9.2, 38.7], [-9.1, 38.8], [-9.2, 38.7]]]})
    check("geojson_bbox", gb == (-9.2, 38.7, -9.1, 38.8), str(gb))
    rb = _road_bbox([[-9.2, 38.7], [-9.0, 38.9]])
    check("road_bbox", rb == (-9.2, 38.7, -9.0, 38.9), str(rb))
    cb = _cell_chunk_bbox([(58, 0, 914, 7)])
    check("cell_chunk_bbox", abs(cb[0] - (-9.125)) < 1e-6 and abs(cb[2] - (-9.0)) < 1e-6, str(cb))

    print(f"qy8_extras selftest: {passed}/{passed} PASS")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Native QY8 (X08-03-00) extras builder")
    ap.add_argument("--selftest", action="store_true")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("ev-check")
    p.add_argument("stock_ev", type=Path)

    p = sub.add_parser("ev")
    p.add_argument("stock_ev", type=Path)
    p.add_argument("stock_coord", type=Path)
    p.add_argument("ev_json", type=Path)
    p.add_argument("stock_point", type=Path)
    p.add_argument("out_dir", type=Path)
    p.add_argument("--o2c", type=Path, default=Path("/home/tbo/osm2clarion"))
    p.add_argument("--bbox", default=",".join(map(str, PT_BBOX_DEFAULT)))

    p = sub.add_parser("frway-check")
    p.add_argument("stock_cmp", type=Path)
    p.add_argument("stock_ind", type=Path)

    p = sub.add_parser("frway")
    p.add_argument("stock_cmp", type=Path)
    p.add_argument("stock_ind", type=Path)
    p.add_argument("frway_json", type=Path)
    p.add_argument("stock_point", type=Path)
    p.add_argument("out_dir", type=Path)
    p.add_argument("--tiles", type=Path, nargs="*", default=[])
    p.add_argument("--shapes", type=Path, nargs="*", default=[])
    p.add_argument("--bbox", default=",".join(map(str, PT_BBOX_DEFAULT)))
    p.add_argument("--o2c", type=Path, default=Path("/home/tbo/osm2clarion"))

    p = sub.add_parser("zcode")
    p.add_argument("stock_cmp", type=Path)
    p.add_argument("stock_ind", type=Path)
    p.add_argument("pbf", type=Path)
    p.add_argument("stock_point", type=Path)
    p.add_argument("out_dir", type=Path)
    p.add_argument("--o2c", type=Path, default=Path("/home/tbo/osm2clarion"))
    p.add_argument("--bbox", default=",".join(map(str, PT_BBOX_DEFAULT)))

    p = sub.add_parser("poi")
    p.add_argument("stock_cmp", type=Path)
    p.add_argument("stock_ind", type=Path)
    p.add_argument("pbf", type=Path)
    p.add_argument("out_dir", type=Path)
    p.add_argument("--boundary", type=Path, required=True)
    p.add_argument("--tiles", type=Path, nargs="*", default=[])
    p.add_argument("--adm-lang", type=int, default=8)
    p.add_argument("--o2c", type=Path, default=Path("/home/tbo/osm2clarion"))
    p.add_argument("--bbox", default=",".join(map(str, PT_BBOX_DEFAULT)))

    p = sub.add_parser("house")
    p.add_argument("pbf", type=Path)
    p.add_argument("roads", type=Path)
    p.add_argument("template", type=Path)
    p.add_argument("out_dir", type=Path)
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--boundary", type=Path, required=True)
    p.add_argument("--o2c", type=Path, default=Path("/home/tbo/osm2clarion"))
    p.add_argument("--bbox", default=",".join(map(str, PT_BBOX_DEFAULT)))
    p.add_argument("--jobs", type=int, default=4)

    args = ap.parse_args(argv)
    if args.selftest:
        return run_selftest()
    dispatch = {
        "ev-check": cmd_ev_check,
        "ev": cmd_ev_build,
        "frway-check": cmd_frway_check,
        "frway": cmd_frway_build,
        "zcode": cmd_zcode_build,
        "poi": cmd_poi_build,
        "house": cmd_house_build,
    }
    if args.cmd in dispatch:
        return dispatch[args.cmd](args)
    ap.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
