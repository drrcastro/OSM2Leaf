#!/usr/bin/env python3
"""Read and unpack Clarion QY8xxx 64 MiB NOR flash dumps.

Standard library only (reuses sibling ``tools/cerom.py`` for WinCE XIP parsing).
Handles:
- coarse region scanning of the 64 MiB CS0 NOR flash layout
- ``PROD`` / ``PROD2`` model identification (never prints serial numbers)
- Clarion ``MTLD`` multi-segment containers and ``MTCP`` raw LZ4 block tables
- reconstructing NK2 (e.g. ``G218ENNI.120``) into a contiguous ARM WinCE XIP image
- listing NK1 and NK2 modules and files

Usage:
  qy8_nor.py info NOR [--json]
  qy8_nor.py regions NOR [--json]
  qy8_nor.py modules NOR [--image nk1|nk2|all] [--filter SUBSTR] [--json]
  qy8_nor.py extract-nk2 NOR -o OUT
  qy8_nor.py --selftest
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import struct
import sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import cerom  # noqa: E402
import ce_lzx  # noqa: E402
import cehive  # noqa: E402

SECTOR = 512
NOR_SIZE = 64 * 1024 * 1024
WRAPPER_HDR_SIZE = 0x200

OFF_IPL = 0x00000000
OFF_PROD = 0x00040000
OFF_PROD2 = 0x00048000
OFF_LDR2 = 0x00060000
OFF_CONF = 0x000E0000
OFF_VEUP = 0x00100000
OFF_ASLG = 0x00120000
OFF_BE14 = 0x00180000
OFF_NK1 = 0x001C0000
OFF_NK2 = 0x00AC0000
OFF_AD18 = 0x02AE0000
OFF_SMST = 0x03FC0000

_MODEL_RE = re.compile(rb"QY8[0-9A-Z]{3,6}")


def lz4_block_decompress(src: bytes, expected_len: int) -> bytes:
    """Decompress one raw LZ4 block and verify exact output length."""
    if expected_len < 0:
        raise ValueError(f"negative expected_len: {expected_len}")
    out = bytearray()
    i = 0
    n = len(src)
    while i < n:
        tok = src[i]
        i += 1

        lit_len = tok >> 4
        if lit_len == 15:
            while True:
                if i >= n:
                    raise ValueError("truncated LZ4 literal length")
                b = src[i]
                i += 1
                lit_len += b
                if b != 255:
                    break
        if i + lit_len > n:
            raise ValueError("truncated LZ4 literal bytes")
        out.extend(src[i : i + lit_len])
        i += lit_len

        if i >= n:
            break
        if i + 2 > n:
            raise ValueError("truncated LZ4 match offset")
        offset = src[i] | (src[i + 1] << 8)
        i += 2
        if offset == 0 or offset > len(out):
            raise ValueError(f"invalid LZ4 match offset {offset} at out={len(out)}")

        match_len = (tok & 0x0F) + 4
        if (tok & 0x0F) == 15:
            while True:
                if i >= n:
                    raise ValueError("truncated LZ4 match length")
                b = src[i]
                i += 1
                match_len += b
                if b != 255:
                    break
        if len(out) + match_len > expected_len:
            raise ValueError("LZ4 output exceeds expected_len")

        start = len(out) - offset
        for k in range(match_len):
            out.append(out[start + k])

    if len(out) != expected_len:
        raise ValueError(f"LZ4 output length {len(out)} != expected {expected_len}")
    return bytes(out)


def _lz4_literal_encode(data: bytes) -> bytes:
    """Encode bytes as a single literal-only raw LZ4 block (for selftests)."""
    n = len(data)
    if n < 15:
        return bytes([n << 4]) + data
    out = bytearray([0xF0])
    rem = n - 15
    while rem >= 255:
        out.append(255)
        rem -= 255
    out.append(rem)
    out.extend(data)
    return bytes(out)


def _cstr(buf: bytes, start: int, end: int) -> str:
    raw = buf[start:end].split(b"\x00", 1)[0]
    raw = raw.split(b"\xff", 1)[0]
    return raw.decode("ascii", "replace").strip()


def read_model(data: bytes, off: int) -> str | None:
    """Extract only the QY8 model string from a PROD/PROD2 block (no serial)."""
    if off + 0x60 > len(data):
        return None
    m = _MODEL_RE.search(data[off + 0x40 : off + 0x60])
    return m.group(0).decode("ascii") if m else None


def parse_sum4_header(data: bytes, off: int) -> dict | None:
    """Parse a Clarion SUM4 wrapper header (IPL, Ldr2, BE14, NK1)."""
    if off + 0x90 > len(data):
        return None
    if data[off + 0x80 : off + 0x84] != b"SUM4":
        return None
    checksum, length = struct.unpack_from("<II", data, off + 0x84)
    return {
        "offset": off,
        "build": _cstr(data, off + 0x20, off + 0x30),
        "part": _cstr(data, off + 0x50, off + 0x70),
        "map_id": _cstr(data, off + 0x60, off + 0x80) or None,
        "sum4_checksum": checksum,
        "sum4_length": length,
    }


def parse_mtld(data: bytes, wrapper_off: int) -> dict:
    """Parse a Clarion MTLD multi-segment wrapper (NK2, AD18XXNI)."""
    if wrapper_off + WRAPPER_HDR_SIZE > len(data):
        raise ValueError(f"wrapper at 0x{wrapper_off:x} truncated")
    if data[wrapper_off + 0x70 : wrapper_off + 0x74] != b"MTLD":
        raise ValueError(f"missing MTLD signature at 0x{wrapper_off + 0x70:x}")
    if data[wrapper_off + 0x1FC : wrapper_off + 0x200] != b"NKOK":
        raise ValueError(f"missing NKOK signature at 0x{wrapper_off + 0x1FC:x}")

    total_len = struct.unpack_from("<I", data, wrapper_off)[0]
    build = _cstr(data, wrapper_off + 0x16, wrapper_off + 0x30)
    sum4_magic, sum4_checksum = struct.unpack_from("<4sI", data, wrapper_off + 0x30)
    part = _cstr(data, wrapper_off + 0x50, wrapper_off + 0x70)
    count, mtld_checksum = struct.unpack_from("<II", data, wrapper_off + 0x74)
    if count > 10:
        raise ValueError(f"unexpected MTLD segment count {count}")

    entries = []
    for i in range(count):
        eoff = wrapper_off + 0x90 + i * 0x20
        start_sec, num_secs, byte_size, cksum = struct.unpack_from("<4I", data, eoff)
        magic = data[eoff + 0x10 : eoff + 0x14]
        dst_off = struct.unpack_from("<I", data, eoff + 0x14)[0]
        if byte_size != num_secs * SECTOR:
            raise ValueError(
                f"MTLD[{i}] byte_size 0x{byte_size:x} != num_secs*512 (0x{num_secs * SECTOR:x})"
            )
        entries.append(
            {
                "index": i,
                "start_sector": start_sec,
                "num_sectors": num_secs,
                "byte_size": byte_size,
                "checksum": cksum,
                "magic": magic.decode("ascii", "replace") if magic != b"\x00\x00\x00\x00" else "",
                "compressed": magic == b"MTCP",
                "dst_offset": dst_off,
                "src_offset": wrapper_off + WRAPPER_HDR_SIZE + start_sec * SECTOR,
            }
        )

    return {
        "offset": wrapper_off,
        "total_len": total_len,
        "build": build,
        "part": part,
        "sum4_valid": sum4_magic == b"SUM4",
        "sum4_checksum": sum4_checksum,
        "mtld_checksum": mtld_checksum,
        "entries": entries,
    }


def parse_mtcp(data: bytes, mtcp_off: int) -> dict:
    """Parse an MTCP chunked raw-LZ4 container header."""
    if mtcp_off + WRAPPER_HDR_SIZE > len(data):
        raise ValueError(f"MTCP header at 0x{mtcp_off:x} truncated")
    magic, chunk_count, chunk_size = struct.unpack_from("<4sII", data, mtcp_off)
    if magic != b"MTCP":
        raise ValueError(f"missing MTCP signature at 0x{mtcp_off:x}")
    if mtcp_off + 0x20 + chunk_count * 0x20 > mtcp_off + WRAPPER_HDR_SIZE:
        raise ValueError(f"MTCP chunk count {chunk_count} exceeds header space")

    chunks = []
    pos = mtcp_off + WRAPPER_HDR_SIZE
    for i in range(chunk_count):
        sectors, ulen, clen, cksum = struct.unpack_from("<4I", data, mtcp_off + 0x20 + i * 0x20)
        if clen > sectors * SECTOR or pos + sectors * SECTOR > len(data):
            raise ValueError(f"MTCP chunk {i} out of bounds at 0x{pos:x}")
        chunks.append(
            {
                "index": i,
                "src_offset": pos,
                "sectors": sectors,
                "ulen": ulen,
                "clen": clen,
                "checksum": cksum,
            }
        )
        pos += sectors * SECTOR

    return {
        "offset": mtcp_off,
        "chunk_count": chunk_count,
        "chunk_size": chunk_size,
        "total_ulen": sum(c["ulen"] for c in chunks),
        "chunks": chunks,
    }


def decompress_mtcp(data: bytes, mtcp_off: int) -> bytes:
    """Decompress all raw-LZ4 chunks of an MTCP container."""
    meta = parse_mtcp(data, mtcp_off)
    parts = []
    for c in meta["chunks"]:
        comp = data[c["src_offset"] : c["src_offset"] + c["clen"]]
        parts.append(lz4_block_decompress(comp, c["ulen"]))
    return b"".join(parts)


def reconstruct_mtld_image(data: bytes, wrapper_off: int) -> bytes:
    """Reconstruct a full image from an MTLD wrapper (MTCP + raw segments)."""
    meta = parse_mtld(data, wrapper_off)
    segments = []
    max_end = 0
    for e in meta["entries"]:
        src_off = e["src_offset"]
        if src_off + e["byte_size"] > len(data):
            raise ValueError(f"MTLD[{e['index']}] exceeds input image size")
        if e["compressed"] or data[src_off : src_off + 4] == b"MTCP":
            blob = decompress_mtcp(data, src_off)
        else:
            blob = data[src_off : src_off + e["byte_size"]]
        end = e["dst_offset"] + len(blob)
        if end > max_end:
            max_end = end
        segments.append((e["dst_offset"], blob))

    out = bytearray(max_end)
    for dst_off, blob in segments:
        out[dst_off : dst_off + len(blob)] = blob
    return bytes(out)


def _xip_summary(blob: bytes, img_start: int) -> dict | None:
    if img_start + 0x4C > len(blob) or blob[img_start + 0x40 : img_start + 0x44] != b"ECEC":
        return None
    try:
        rom = cerom.CERom(blob, img_start)
    except Exception:
        return None
    h = rom.hdr
    return {
        "physfirst": h["physfirst"],
        "physlast": h["physlast"],
        "nummods": h["nummods"],
        "numfiles": h["numfiles"],
        "ulRAMStart": h["ulRAMStart"],
        "ulRAMEnd": h["ulRAMEnd"],
        "usCPUType": h["usCPUType"],
        "usMiscFlags": h["usMiscFlags"],
    }


def scan_regions(data: bytes) -> list[dict]:
    """Return structured metadata for known regions of a 64 MiB QY8 NOR image."""
    regions: list[dict] = []

    def add(name: str, start: int, end: int, kind: str, detail: str = "") -> None:
        if start < len(data):
            regions.append(
                {
                    "name": name,
                    "start": start,
                    "end": min(end, len(data)),
                    "size": min(end, len(data)) - start,
                    "kind": kind,
                    "detail": detail,
                }
            )

    ipl = parse_sum4_header(data, OFF_IPL)
    ipl_xip = _xip_summary(data, OFF_IPL)
    add(
        "IPL",
        OFF_IPL,
        OFF_PROD,
        "wince-xip" if ipl_xip else "raw",
        f"{ipl['build']} part={ipl['part']} cpu=0x{ipl_xip['usCPUType']:04x}" if (ipl and ipl_xip) else "",
    )

    m1 = read_model(data, OFF_PROD)
    add("PROD", OFF_PROD, OFF_PROD2, "prod", f"model={m1}" if m1 else "")
    m2 = read_model(data, OFF_PROD2)
    add("PROD2", OFF_PROD2, OFF_LDR2, "prod", f"model={m2}" if m2 else "")

    ldr2 = parse_sum4_header(data, OFF_LDR2)
    ldr2_xip = _xip_summary(data, OFF_LDR2)
    add(
        "LDR2",
        OFF_LDR2,
        OFF_CONF,
        "wince-xip" if ldr2_xip else "raw",
        f"{ldr2['build']} part={ldr2['part']} cpu=0x{ldr2_xip['usCPUType']:04x}" if (ldr2 and ldr2_xip) else "",
    )

    cmpl_hits = [m.start() for m in re.finditer(rb"CMPL", data[OFF_CONF:OFF_VEUP])]
    cmpl_addrs = ", ".join(f"0x{OFF_CONF + x:x}" for x in cmpl_hits)
    add("CONF", OFF_CONF, OFF_VEUP, "conf", f"CMPL at {cmpl_addrs}" if cmpl_hits else "")
    add("VEUP", OFF_VEUP, OFF_ASLG, "veup", data[OFF_VEUP : OFF_VEUP + 4].decode("ascii", "replace"))
    add("ASLG", OFF_ASLG, OFF_BE14, "aslg", data[OFF_ASLG : OFF_ASLG + 4].decode("ascii", "replace"))

    be14 = parse_sum4_header(data, OFF_BE14)
    add("BE14", OFF_BE14, OFF_NK1, "sum4", f"{be14['build']} part={be14['part']}" if be14 else "")

    nk1 = parse_sum4_header(data, OFF_NK1)
    nk1_xip = _xip_summary(data, OFF_NK1)
    detail_nk1 = ""
    if nk1 and nk1_xip:
        detail_nk1 = (
            f"{nk1['build']} part={nk1['part']} map={nk1['map_id']} "
            f"mods={nk1_xip['nummods']} files={nk1_xip['numfiles']} cpu=0x{nk1_xip['usCPUType']:04x}"
        )
    add("NK1", OFF_NK1, OFF_NK2, "wince-xip" if nk1_xip else "raw", detail_nk1)

    nk2_end = OFF_AD18
    if data[OFF_NK2 + 0x70 : OFF_NK2 + 0x74] == b"MTLD":
        nk2_meta = parse_mtld(data, OFF_NK2)
        seg_desc = ", ".join(
            f"seg{e['index']}:{'MTCP' if e['compressed'] else 'RAW'}@0x{e['src_offset']:x}(0x{e['byte_size']:x})"
            for e in nk2_meta["entries"]
        )
        add(
            "NK2",
            OFF_NK2,
            nk2_end,
            "mtld-wince-xip",
            f"{nk2_meta['build']} part={nk2_meta['part']} {seg_desc}",
        )
    else:
        add("NK2", OFF_NK2, nk2_end, "unknown", "")

    assets_start = OFF_AD18
    if data[OFF_AD18 + 0x70 : OFF_AD18 + 0x74] == b"MTLD":
        ad_meta = parse_mtld(data, OFF_AD18)
        assets_start = OFF_AD18 + ad_meta["total_len"]
        seg_desc = ", ".join(
            f"seg{e['index']}:{'MTCP' if e['compressed'] else 'RAW'}@0x{e['src_offset']:x}(0x{e['byte_size']:x})"
            for e in ad_meta["entries"]
        )
        add(
            "AD18",
            OFF_AD18,
            assets_start,
            "mtld-sh4a",
            f"{ad_meta['build']} part={ad_meta['part']} {seg_desc}",
        )

    last_non_ff = OFF_SMST
    step = 0x10000
    while last_non_ff > assets_start and all(b == 0xFF for b in data[last_non_ff - step : last_non_ff]):
        last_non_ff -= step
    add("ASSETS", assets_start, last_non_ff, "resources", f"non-0xFF until 0x{last_non_ff:08x}")
    if last_non_ff < OFF_SMST:
        add("FREE", last_non_ff, OFF_SMST, "erased", "0xFF")
    add("SMST", OFF_SMST, NOR_SIZE, "smst", data[OFF_SMST : OFF_SMST + 4].decode("ascii", "replace"))
    return regions


def list_modules(data: bytes, image: str = "all", substr: str = "") -> dict[str, dict]:
    out: dict[str, dict] = {}
    needle = substr.lower()

    if image in ("nk1", "all"):
        rom1 = cerom.CERom(data, OFF_NK1)
        mods1 = [m["name"] for m in rom1.modules() if needle in m["name"].lower()]
        files1 = [f["name"] for f in rom1.files() if needle in f["name"].lower()]
        out["nk1"] = {"modules": mods1, "files": files1}

    if image in ("nk2", "all"):
        nk2 = reconstruct_mtld_image(data, OFF_NK2)
        rom2 = cerom.CERom(nk2, 0)
        mods2 = [m["name"] for m in rom2.modules() if needle in m["name"].lower()]
        files2 = [f["name"] for f in rom2.files() if needle in f["name"].lower()]
        out["nk2"] = {"modules": mods2, "files": files2}

    return out


def gather_info(data: bytes) -> dict:
    nk1_hdr = parse_sum4_header(data, OFF_NK1)
    nk1_xip = _xip_summary(data, OFF_NK1)
    nk2_meta = parse_mtld(data, OFF_NK2)
    nk2 = reconstruct_mtld_image(data, OFF_NK2)
    nk2_xip = _xip_summary(nk2, 0)
    mtcp0 = parse_mtcp(data, nk2_meta["entries"][0]["src_offset"])
    return {
        "nor_size": len(data),
        "nor_sha256": hashlib.sha256(data).hexdigest(),
        "model_prod": read_model(data, OFF_PROD),
        "model_prod2": read_model(data, OFF_PROD2),
        "ipl": parse_sum4_header(data, OFF_IPL),
        "ldr2": parse_sum4_header(data, OFF_LDR2),
        "be14": parse_sum4_header(data, OFF_BE14),
        "nk1": {"header": nk1_hdr, "xip": nk1_xip},
        "nk2": {
            "mtld": nk2_meta,
            "mtcp_seg0_chunks": mtcp0["chunk_count"],
            "mtcp_seg0_ulen": mtcp0["total_ulen"],
            "reconstructed_size": len(nk2),
            "reconstructed_sha256": hashlib.sha256(nk2).hexdigest(),
            "xip": nk2_xip,
        },
        "ad18": parse_mtld(data, OFF_AD18),
    }


def _build_synthetic_nor() -> tuple[bytes, bytes]:
    """Build a small synthetic MTLD+MTCP container wrapping cerom's synthetic ROM."""
    synth_rom, layout = cerom.build_synthetic_rom()
    # Keep only the image starting at image_start so ECEC sits at +0x40.
    synth_rom = synth_rom[layout["image_start"] :]
    half = (len(synth_rom) // 2 + SECTOR - 1) & ~(SECTOR - 1)
    part0 = synth_rom[:half]
    part1 = synth_rom[half:]
    # Pad part1 to sector boundary for raw MTLD storage.
    part1_padded = part1 + bytes((-len(part1)) % SECTOR)

    comp0 = _lz4_literal_encode(part0)
    comp0_secs = (len(comp0) + SECTOR - 1) // SECTOR
    comp0_padded = comp0.ljust(comp0_secs * SECTOR, b"\x00")

    mtcp = bytearray(WRAPPER_HDR_SIZE)
    struct.pack_into("<4sII", mtcp, 0, b"MTCP", 1, 0x200000)
    struct.pack_into("<4I", mtcp, 0x20, comp0_secs, len(part0), len(comp0), 0x12345678)
    seg0 = bytes(mtcp) + comp0_padded
    seg0_secs = len(seg0) // SECTOR
    seg1_secs = len(part1_padded) // SECTOR

    wrapper = bytearray(WRAPPER_HDR_SIZE)
    struct.pack_into("<I", wrapper, 0, len(seg0) + len(part1_padded))
    wrapper[0x16 : 0x16 + 12] = b"G218TEST.001"
    struct.pack_into("<4sI", wrapper, 0x30, b"SUM4", 0)
    wrapper[0x50 : 0x50 + 11] = b"470-0000-00"
    struct.pack_into("<4sII", wrapper, 0x70, b"MTLD", 2, 0)
    struct.pack_into("<4I", wrapper, 0x90, 0, seg0_secs, len(seg0), 0)
    wrapper[0xA0:0xA4] = b"MTCP"
    struct.pack_into("<I", wrapper, 0xA4, 0)
    struct.pack_into("<4I", wrapper, 0xB0, seg0_secs, seg1_secs, len(part1_padded), 0)
    struct.pack_into("<I", wrapper, 0xC4, len(part0))
    wrapper[0x1FC:0x200] = b"NKOK"

    return bytes(wrapper) + seg0 + part1_padded, synth_rom


def selftest() -> int:
    checks = 0
    fails = 0

    def check(name: str, cond: bool) -> None:
        nonlocal checks, fails
        checks += 1
        if not cond:
            fails += 1
            print(f"FAIL: {name}")

    # 1. LZ4 literal + match positive control
    raw_lit = b"CLARION-QY8-TEST-DATA" * 4
    check("lz4 literal round-trip", lz4_block_decompress(_lz4_literal_encode(raw_lit), len(raw_lit)) == raw_lit)

    # Literal "ABCD" (tok=0x40), match offset=4 len=4 (tok=0x40 -> 0x40 is 4 lits + 4 match)
    # Encoded: token(lit=4, match-4=2 -> 0x42), b"ABCD", offset=4 (0x04,0x00) -> "ABCDABCDAB" (10 bytes)
    src_match = bytes([0x42]) + b"ABCD" + bytes([0x04, 0x00])
    check("lz4 overlap match", lz4_block_decompress(src_match, 10) == b"ABCDABCDAB")

    # 2. LZ4 negative controls
    for label, bad, exp in [
        ("truncated literal", bytes([0x50]) + b"AB", 5),
        ("zero match offset", bytes([0x20]) + b"AB" + bytes([0x00, 0x00]), 6),
        ("offset past start", bytes([0x20]) + b"AB" + bytes([0x10, 0x00]), 6),
        ("length mismatch", _lz4_literal_encode(b"ABC"), 10),
    ]:
        try:
            lz4_block_decompress(bad, exp)
            check(f"lz4 rejects {label}", False)
        except ValueError:
            check(f"lz4 rejects {label}", True)

    # 3. Synthetic MTLD + MTCP round-trip preserving embedded WinCE XIP
    container, orig_rom = _build_synthetic_nor()
    meta = parse_mtld(container, 0)
    check("mtld build parsed", meta["build"] == "G218TEST.001")
    check("mtld segment count", len(meta["entries"]) == 2)
    check("mtld seg0 compressed", meta["entries"][0]["compressed"] is True)
    check("mtld seg1 raw", meta["entries"][1]["compressed"] is False)

    rebuilt = reconstruct_mtld_image(container, 0)
    check("mtld reconstructed prefix matches rom", rebuilt[: len(orig_rom)] == orig_rom)
    rom = cerom.CERom(rebuilt, 0)
    mods = [m["name"] for m in rom.modules()]
    check("reconstructed rom exposes modules", len(mods) >= 1)

    # 4. MTLD negative controls
    bad_nkok = bytearray(container)
    bad_nkok[0x1FC:0x200] = b"NOPE"
    try:
        parse_mtld(bytes(bad_nkok), 0)
        check("mtld rejects bad NKOK", False)
    except ValueError:
        check("mtld rejects bad NKOK", True)

    bad_mtcp = bytearray(container)
    bad_mtcp[0x200:0x204] = b"XXXX"
    try:
        parse_mtcp(bytes(bad_mtcp), 0x200)
        check("mtcp rejects bad signature", False)
    except ValueError:
        check("mtcp rejects bad signature", True)

    # 5. Model extraction never leaks serial bytes
    prod = bytearray(0x60)
    prod[0x00:0x04] = b"PROD"
    prod[0x40:0x48] = b"QY8602NC"
    prod[0x50:0x58] = b"99999999"
    check("read_model extracts QY8602NC", read_model(bytes(prod), 0) == "QY8602NC")
    check("read_model excludes serial", "9999" not in (read_model(bytes(prod), 0) or ""))

    print(f"qy8_nor selftest: {'OK' if fails == 0 else 'FAIL'} ({checks} checks, {fails} failed)")
    return 0 if fails == 0 else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Read and unpack Clarion QY8xxx 64 MiB NOR dumps.")
    ap.add_argument("--selftest", action="store_true", help="Run synthetic unit tests")
    sub = ap.add_subparsers(dest="cmd")

    p_info = sub.add_parser("info", help="Show model, firmware builds, and NK1/NK2 summaries")
    p_info.add_argument("nor", type=Path)
    p_info.add_argument("--json", action="store_true")

    p_reg = sub.add_parser("regions", help="Print the 64 MiB NOR region map")
    p_reg.add_argument("nor", type=Path)
    p_reg.add_argument("--json", action="store_true")

    p_mod = sub.add_parser("modules", help="List modules and files from NK1/NK2")
    p_mod.add_argument("nor", type=Path)
    p_mod.add_argument("--image", choices=("nk1", "nk2", "all"), default="all")
    p_mod.add_argument("--filter", default="")
    p_mod.add_argument("--json", action="store_true")

    p_ext = sub.add_parser("extract-nk2", help="Reconstruct NK2 (MTCP + raw tail) to a file")
    p_ext.add_argument("nor", type=Path)
    p_ext.add_argument("-o", "--out", type=Path, required=True)

    p_dec = sub.add_parser("decompress-check", help="Test WinCE LZX decompression on all files/sections")
    p_dec.add_argument("nor", type=Path)
    p_dec.add_argument("--image", choices=("nk1", "nk2", "all"), default="all")
    p_dec.add_argument("--json", action="store_true")

    p_hv = sub.add_parser("hives", help="Extract and parse NK1 registry hives (boot/default/user.hv)")
    p_hv.add_argument("nor", type=Path)
    p_hv.add_argument("--out-dir", type=Path, default=None)
    p_hv.add_argument("--dump-keys", default=None, help="Filter registry paths by prefix (case-insensitive)")
    p_hv.add_argument("--hive", choices=("boot.hv", "default.hv", "user.hv"), default=None)
    p_hv.add_argument("--json", action="store_true")

    p_str = sub.add_parser("strings", help="Decompress a module and search ASCII + UTF-16LE strings")
    p_str.add_argument("nor", type=Path)
    p_str.add_argument("--module", required=True)
    p_str.add_argument("--image", choices=("nk1", "nk2"), default="nk2")
    p_str.add_argument("--pattern", default=".")
    p_str.add_argument("--limit", type=int, default=80)

    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    if not args.cmd:
        ap.print_help()
        return 2

    data = args.nor.read_bytes()

    if args.cmd == "info":
        info = gather_info(data)
        if args.json:
            print(json.dumps(info, indent=2))
        else:
            print(f"NOR size:   {info['nor_size']} bytes ({info['nor_size'] // (1024 * 1024)} MiB)")
            print(f"NOR SHA256: {info['nor_sha256']}")
            print(f"Model:      PROD={info['model_prod']} PROD2={info['model_prod2']}")
            if info["ipl"]:
                print(f"IPL:        {info['ipl']['build']} (part {info['ipl']['part']})")
            if info["ldr2"]:
                print(f"LDR2:       {info['ldr2']['build']} (part {info['ldr2']['part']})")
            if info["be14"]:
                print(f"BE14:       {info['be14']['build']} (part {info['be14']['part']})")
            n1h, n1x = info["nk1"]["header"], info["nk1"]["xip"]
            print(
                f"NK1:        {n1h['build']} (part {n1h['part']}, map {n1h['map_id']}) "
                f"cpu=0x{n1x['usCPUType']:04x} mods={n1x['nummods']} files={n1x['numfiles']} "
                f"phys=0x{n1x['physfirst']:08x}..0x{n1x['physlast']:08x}"
            )
            n2m, n2x = info["nk2"]["mtld"], info["nk2"]["xip"]
            print(
                f"NK2:        {n2m['build']} (part {n2m['part']}) "
                f"mtcp_chunks={info['nk2']['mtcp_seg0_chunks']} "
                f"rebuilt={info['nk2']['reconstructed_size']} B (0x{info['nk2']['reconstructed_size']:x}) "
                f"sha256={info['nk2']['reconstructed_sha256']}"
            )
            print(
                f"NK2 XIP:    cpu=0x{n2x['usCPUType']:04x} mods={n2x['nummods']} files={n2x['numfiles']} "
                f"phys=0x{n2x['physfirst']:08x}..0x{n2x['physlast']:08x} "
                f"RAM=0x{n2x['ulRAMStart']:08x}..0x{n2x['ulRAMEnd']:08x}"
            )
            ad = info["ad18"]
            print(f"AD18:       {ad['build']} (part {ad['part']}, total=0x{ad['total_len']:x})")
        return 0

    if args.cmd == "regions":
        regs = scan_regions(data)
        if args.json:
            print(json.dumps(regs, indent=2))
        else:
            for r in regs:
                print(
                    f"0x{r['start']:08x}..0x{r['end']:08x}  {r['size']:>10} B  "
                    f"{r['name']:<7} {r['kind']:<15} {r['detail']}"
                )
        return 0

    if args.cmd == "modules":
        res = list_modules(data, image=args.image, substr=args.filter)
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            for img, entry in res.items():
                print(f"{img.upper()} modules ({len(entry['modules'])}): {', '.join(entry['modules'])}")
                if entry["files"]:
                    print(f"{img.upper()} files ({len(entry['files'])}): {', '.join(entry['files'])}")
        return 0

    if args.cmd == "extract-nk2":
        nk2 = reconstruct_mtld_image(data, OFF_NK2)
        args.out.write_bytes(nk2)
        print(f"wrote {args.out}: {len(nk2)} bytes (0x{len(nk2):x}), sha256={hashlib.sha256(nk2).hexdigest()}")
        return 0

    if args.cmd == "decompress-check":
        results = {}
        images = []
        if args.image in ("nk1", "all"):
            images.append(("nk1", data, OFF_NK1))
        if args.image in ("nk2", "all"):
            nk2 = reconstruct_mtld_image(data, OFF_NK2)
            images.append(("nk2", nk2, 0))
        for label, blob, start in images:
            rom = cerom.CERom(blob, start)
            s_ok = s_fail = s_raw = 0
            f_ok = f_fail = f_raw = 0
            fails = []
            for m in rom.modules():
                for idx, s in enumerate(rom.o32(m)):
                    if not (s["flags"] & cerom.IMAGE_SCN_COMPRESSED):
                        s_raw += 1
                        continue
                    off = rom.va2file(s["dataptr"])
                    raw = blob[off : off + s["psize"]]
                    try:
                        dec = ce_lzx.ce_decompress_rom(raw, s["vsize"])
                        if len(dec) <= s["vsize"]:
                            s_ok += 1
                        else:
                            s_fail += 1
                            fails.append(f"{m['name']}:s{idx}:len={len(dec)}>{s['vsize']}")
                    except Exception as exc:
                        s_fail += 1
                        fails.append(f"{m['name']}:s{idx}:{exc}")
            for fe in rom.files():
                if fe["csize"] == fe["rsize"]:
                    f_raw += 1
                    continue
                off = rom.va2file(fe["load"])
                raw = blob[off : off + fe["csize"]]
                try:
                    dec = ce_lzx.ce_decompress_rom(raw, fe["rsize"])
                    if len(dec) == fe["rsize"]:
                        f_ok += 1
                    else:
                        f_fail += 1
                        fails.append(f"file:{fe['name']}:len={len(dec)}!={fe['rsize']}")
                except Exception as exc:
                    f_fail += 1
                    fails.append(f"file:{fe['name']}:{exc}")
            results[label] = {
                "sections_raw": s_raw, "sections_ok": s_ok, "sections_fail": s_fail,
                "files_raw": f_raw, "files_ok": f_ok, "files_fail": f_fail,
                "failures": fails[:20],
            }
        if args.json:
            print(json.dumps(results, indent=2))
        else:
            for label, r in results.items():
                print(
                    f"{label.upper()}: sections raw={r['sections_raw']} ok={r['sections_ok']} fail={r['sections_fail']} | "
                    f"files raw={r['files_raw']} ok={r['files_ok']} fail={r['files_fail']}"
                )
                for fl in r["failures"]:
                    print(f"  FAIL: {fl}")
        return 0 if all(r["sections_fail"] == 0 and r["files_fail"] == 0 for r in results.values()) else 1

    if args.cmd == "hives":
        rom1 = cerom.CERom(data, OFF_NK1)
        out = {}
        for fe in rom1.files():
            if not fe["name"].endswith(".hv"):
                continue
            if args.hive and fe["name"].lower() != args.hive.lower():
                continue
            off = rom1.va2file(fe["load"])
            raw = data[off : off + fe["csize"]]
            dec = raw if fe["csize"] == fe["rsize"] else ce_lzx.ce_decompress_rom(raw, fe["rsize"])
            if args.out_dir:
                args.out_dir.mkdir(parents=True, exist_ok=True)
                (args.out_dir / fe["name"]).write_bytes(dec)
            rows, stats = cehive.tree(dec)
            entries = {}
            if args.dump_keys is not None:
                pref = args.dump_keys.lower()
                for kpath, vn, vt, vtxt in rows:
                    if pref in kpath.lower():
                        bucket = entries.setdefault(kpath, {})
                        if vn is not None:
                            bucket[vn] = f"({vt}) {vtxt}"
            out[fe["name"]] = {
                "size": len(dec),
                "sha256": hashlib.sha256(dec).hexdigest(),
                "key_count": stats["keys"],
                "value_count": stats["values"],
                "dangling": stats["dangling"],
                "entries": entries,
            }
        if args.json:
            print(json.dumps(out, indent=2))
        else:
            for name, r in out.items():
                print(f"{name}: {r['size']} B, sha256={r['sha256']}, keys={r['key_count']}, dangling={r['dangling']}")
                for kp, vals in r["entries"].items():
                    print(f"  [{kp}]")
                    for vn, vt in vals.items():
                        print(f"    {vn} = {vt}")
        return 0

    if args.cmd == "strings":
        blob = data if args.image == "nk1" else reconstruct_mtld_image(data, OFF_NK2)
        rom = cerom.CERom(blob, OFF_NK1 if args.image == "nk1" else 0)
        mod = rom.module(args.module)
        pat = re.compile(args.pattern, re.IGNORECASE)
        hits: list[str] = []
        seen: set[str] = set()
        for idx, s in enumerate(rom.o32(mod)):
            off = rom.va2file(s["dataptr"])
            raw = blob[off : off + s["psize"]]
            sec_data = ce_lzx.ce_decompress_rom(raw, s["vsize"]) if (s["flags"] & cerom.IMAGE_SCN_COMPRESSED) else raw
            for m in re.findall(rb"[\x20-\x7e]{5,180}", sec_data):
                t = m.decode("ascii", "ignore")
                if t not in seen and pat.search(t):
                    seen.add(t)
                    hits.append(f"s{idx}:A: {t}")
            for m in re.findall(rb"(?:[\x20-\x7e]\x00){5,180}", sec_data):
                t = m.decode("utf-16-le", "ignore")
                if t not in seen and pat.search(t):
                    seen.add(t)
                    hits.append(f"s{idx}:W: {t}")
        for line in hits[: args.limit]:
            print(line)
        print(f"--- {len(hits)} match(es) (shown {min(len(hits), args.limit)}) ---")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
